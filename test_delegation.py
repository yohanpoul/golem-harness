"""Vérifier le client et les réglages réellement employés par une délégation."""
from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import golem
from capacite import Fenetre
from noyau import HarnaisKabbalistique, Inscription
from outils import construire_vases
from runtime import BoucleAgent, EnvoiIncertain, ModeleAPI, ModeleSimule
from ui import TEXTUAL, GolemConversation


CONFIER = 'OUTIL: deleguer {"tache":"Vérifie le nombre de fiches."}'


class Client:
    _persistant = True

    def __init__(self, principal: list[str], isole: list[str]):
        self.principal = principal
        self.isole = isole
        self.envois: list[list[dict]] = []
        self.separes: list[list[dict]] = []

    def prier(self, messages: list[dict]) -> str:
        self.envois.append(list(messages))
        return self.principal.pop(0)

    def prier_isole(self, messages: list[dict]) -> str:
        self.separes.append(list(messages))
        return self.isole.pop(0)


class TestDelegation(unittest.TestCase):
    def setUp(self):
        self.racine = Path(tempfile.mkdtemp(prefix="golem-delegation-"))
        self.h = HarnaisKabbalistique(Inscription(
            portee="essai", permissions=["lire", "ecrire", "deleguer"],
            duree="un essai", proprietaire="test"))

    def test_delegation_apres_changement_le_modele_initial_ne_recoit_plus_rien(self):
        ancien = ModeleSimule(["FIN: Ancien."])
        actuel = ModeleSimule([CONFIER, "FIN: Nouveau.", "FIN: Réponse."])

        def ouvrir(boucle, *_a, **_kw):
            boucle.modele = actuel
            r = boucle.tourner("Fais vérifier les fiches.", conserver_demande=True)
            self.assertTrue(r.termine)
            return 0

        with patch.object(golem, "construire_modele", return_value=ancien), patch.object(
            golem, "_ouvrir_conversation", ouvrir), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(golem.principal(
                ["--chat", "--modele", "simule", "--dossier", str(self.racine)]), 0)
        self.assertEqual(ancien.prieres, [])
        self.assertEqual(len(actuel.prieres), 3)
        self.assertIn("Nouveau.", actuel.prieres[-1][-1]["content"])

    def test_delegation_persistante_isolee_avec_son_propre_retour(self):
        client = Client([CONFIER, "FIN: D’accord.", "FIN: Autre."],
                        ['OUTIL: lire {"chemin":"nombre.txt"}', "FIN: Trois."])
        (self.racine / "nombre.txt").write_text("trois", encoding="utf-8")
        outils = construire_vases(self.racine, lambda: client)
        b = BoucleAgent(self.h, client, outils)
        self.assertTrue(b.tourner("Confie le contrôle. Repère parent 591.").termine)
        self.assertEqual(len(client.separes), 2)
        self.assertNotIn("591", str(client.separes))
        self.assertEqual(client.separes[0][-1]["content"], "Vérifie le nombre de fiches.")
        self.assertIn("trois", client.separes[1][-1]["content"])
        self.assertIn("Trois.", client.envois[1][-1]["content"])
        self.assertTrue(b.tourner("Autre question.").termine)
        self.assertEqual(len(client.envois), 3)

    def test_delegation_une_fabrique_separee_garde_son_modele(self):
        parent = ModeleSimule([CONFIER, "FIN: vu"])
        enfant = ModeleSimule(["FIN: lu"])
        b = BoucleAgent(self.h, parent, construire_vases(self.racine, lambda: enfant))
        self.assertTrue(b.tourner("Fais vérifier les fiches.").termine)
        self.assertEqual(len(parent.prieres), 2)
        self.assertEqual(len(enfant.prieres), 1)
        self.assertIn("lu", str(parent.prieres[-1][-1]))

    def test_delegation_retour_inconnu_suspend_aussi_la_demande_initiale(self):
        parent = ModeleSimule([CONFIER, CONFIER, "FIN: Compris."])
        enfant = ModeleSimule([])
        b = BoucleAgent(self.h, parent, construire_vases(self.racine, lambda: enfant))
        with patch.object(enfant, "prier", side_effect=EnvoiIncertain("lecture coupée")) as appel:
            r = b.tourner("Vérifie mes fiches.", conserver_demande=True)
            self.assertTrue(r.envoi_incertain)
            self.assertFalse(r.termine)
            self.assertIn("doublon", r.avis or "")
            self.assertEqual(len(parent.prieres), 1)
            self.assertTrue(b.tourner("Vérifie mes fiches.").envoi_incertain)
            self.assertEqual(appel.call_count, 1)
        self.assertEqual(1, len(parent.prieres))

    def test_delegation_garde_seulement_les_outils_actifs_et_permis(self):
        for cas in ("outil absent", "lecture seule", "outil désactivé", "client refuse", "accord"):
            with self.subTest(cas=cas):
                nom = f"{cas}.txt"
                parent = ModeleSimule([CONFIER, "FIN: terminé"])
                enfant = ModeleSimule([
                    'OUTIL: ecrire {"chemin":"' + nom + '","contenu":"texte"}', "FIN: terminé"])
                droits = ["lire", "deleguer"] + ([] if cas == "lecture seule" else ["ecrire"])
                h = HarnaisKabbalistique(Inscription(portee="essai", permissions=droits,
                                                   duree="un essai", proprietaire="test"))
                noms = ["lire", "deleguer"] if cas == "outil absent" else None
                vases = construire_vases(self.racine, lambda: enfant, noms=noms)
                if cas == "outil désactivé":
                    vases._outils.pop("ecrire")
                demandes = []

                def confirmer(n, args):
                    demandes.append(n)
                    return "refuse" if n == "ecrire" and cas == "client refuse" else "allow"

                b = BoucleAgent(h, parent, vases, sur_permission=confirmer)
                self.assertTrue(b.tourner("Confie le travail.").termine)
                cible = self.racine / nom
                self.assertEqual(cible.exists(), cas == "accord")
                possible = cas in ("client refuse", "accord")
                self.assertEqual(demandes, ["deleguer"] + (["ecrire"] if possible else []))
                self.assertEqual("  - ecrire" in enfant.prieres[0][0]["content"], possible)
                self.assertIsNone(vases.appelant)

    def test_delegation_limite_avant_premier_appel_et_apres_lecture(self):
        (self.racine / "long.txt").write_text("z" * 2900, encoding="utf-8")
        for avant in (True, False):
            with self.subTest(avant=avant):
                appel = ('OUTIL: deleguer {"tache":"Lis la fiche.", "contexte":"'
                         + ("a" * 2700 if avant else "") + '"}')
                parent = ModeleSimule([appel, "FIN: noté"])
                enfant = ModeleSimule(['OUTIL: lire {"chemin":"long.txt"}', "FIN: Ah."])
                b = BoucleAgent(self.h, parent, construire_vases(self.racine, lambda: enfant),
                                seuil_debordement=2000)
                rapport = b.tourner("Fais lire la fiche.", conserver_demande=True)
                self.assertFalse(rapport.termine)
                self.assertEqual(len(parent.prieres), 1)
                self.assertIn("Délégation suspendue", rapport.avis or "")
                self.assertEqual(len(enfant.prieres), 0 if avant else 1)
                self.assertEqual(b.seuil_debordement, 2000)
                self.assertIn("limite", str(b._observations))


@unittest.skipUnless(TEXTUAL, "Textual requis pour le choix du modèle")
class TestLimitesChoisies(unittest.IsolatedAsyncioTestCase):
    async def test_delegation_changement_de_modele_conserve_la_limite_de_sortie(self):
        with tempfile.TemporaryDirectory() as dossier:
            racine = Path(dossier)
            h = HarnaisKabbalistique(Inscription(
                portee="test", permissions=[], duree="test", proprietaire="test"))
            m = ModeleAPI("https://modele.invalid/v1", "m", max_tokens=277)
            b = BoucleAgent(h, m, construire_vases(racine))
            a = GolemConversation(b, h, racine / "etat.json", "m", fournisseur_id="custom")
            async with a.run_test(size=(112, 38)):
                a._appliquer_selection_modele({"spec": "simule"})
                a._appliquer_selection_modele({"spec": "custom:r", "base_url": "https://autre.invalid/v1"})
                self.assertIsInstance(b.modele, ModeleAPI)
                assert isinstance(b.modele, ModeleAPI)
                self.assertEqual(b.modele.max_tokens, 277)
                modele = b.modele
                modele.fenetre = Fenetre(4096, lambda c: 1)
                a._appliquer_selection_modele({"spec": "simule"})
                self.assertIs(b.modele, modele)
                self.assertIn("compteur", a._historique_salon[-1]["texte"])


if __name__ == "__main__":
    unittest.main()
