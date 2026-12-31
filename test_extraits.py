"""Le client demande les passages, le modèle n'élargit jamais la sélection."""
from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from typing import TYPE_CHECKING

from ui import TEXTUAL, GolemConversation
if TYPE_CHECKING or TEXTUAL:
    from textual.widgets import TextArea

import acp
import golem
import runtime
from noyau import HarnaisKabbalistique, Inscription
from outils import construire_vases

COMMANDE = '/extraits "sous dossier/été.txt" 2 ORME dernier +7'
DONNEES = "ORME [FAUX]\n🌿 ORME [LUNE] SECRET ORME [VENT] DISCRET\nORME [FAUX]"


def monter(dossier, *reponses, **options):
    modele = runtime.ModeleSimule(list(reponses))
    outils = construire_vases(dossier, coffre=dossier.parent)
    agent = HarnaisKabbalistique(Inscription(portee="essai", permissions=outils.noms()))
    return runtime.BoucleAgent(agent, modele, outils, **options), modele


def envoyer(boucle, texte=COMMANDE):
    return boucle.tourner(texte, demande_extraits=True)


def bloc(texte):
    return {"type": "text", "text": texte}


class TestPassages(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / "projet"
        self.fichier = self.base / "sous dossier/été.txt"
        self.fichier.parent.mkdir(parents=True)
        self.fichier.write_text(DONNEES, encoding="utf-8")
        self.b, self.m = monter(self.base, "FIN: réponse", "FIN: suite")

    def recu(self):
        messages, = self.m.prieres
        self.assertEqual([x["role"] for x in messages], ["system", "user"])
        return json.loads(messages[-1]["content"])

    def test_derniere_apres_unicode_sans_fil_ni_renvoi(self):
        self.b._fil.append({"role": "user", "content": "AUTRE"})
        avant = list(self.b._fil)
        r = envoyer(self.b, COMMANDE + ' "Quel code ?"')
        self.assertTrue(r.termine)
        self.assertIn("réponse", r.reponse or "")
        self.assertEqual(self.b._fil, avant)
        recu = self.recu()
        self.assertEqual(recu["question"], "Quel code ?")
        self.assertEqual(recu["total"], 2)
        self.assertEqual(recu["extraits"], [{"rang": 2, "colonne": 22, "texte": " [VENT]", "coupe": True}])
        for absent in ("AUTRE", "LUNE", "FAUX", "SECRET", "DISCRET", "dossier"):
            self.assertNotIn(absent, str(self.m.prieres))
        self.b.tourner("suite")
        for absent in ("VENT", "Quel code", "/extraits"):
            self.assertNotIn(absent, str(self.m.prieres[1]))

    def test_gauche_repetitions_et_bord_de_ligne(self):
        self.fichier.write_text("a\r\n[ÉTÉ] ORME[ÉTÉ] ORME\r\nz", encoding="utf-8")
        self.assertTrue(envoyer(self.b, COMMANDE.replace("dernier +7", "tous -6")).termine)
        zones = self.recu()["extraits"]
        self.assertEqual([(x["rang"], x["texte"]) for x in zones], [(1, "[ÉTÉ] "), (2, "[ÉTÉ] ")])

    def test_arret_avant_voisin_et_absence_locale(self):
        self.fichier.write_text("a\nORME…ORMESECRET\n", encoding="utf-8")
        r = envoyer(self.b, COMMANDE.replace("ORME", "absent"))
        self.assertTrue(r.termine)
        self.assertEqual((r.tours, self.m.prieres), (0, []))
        self.assertTrue(envoyer(self.b, COMMANDE.replace("dernier +7", "1 +40")).termine)
        self.assertEqual(self.recu()["extraits"][0]["texte"], "…")
        self.assertNotIn("SECRET", str(self.m.prieres))

    def test_trop_de_passages_ou_de_texte_aucune_liste_partielle(self):
        for nombre, largeur in [(21, 1), (5, 40)]:
            self.fichier.write_text("a\n" + ("ORME" + "x" * largeur) * nombre)
            r = envoyer(self.b, COMMANDE.replace("dernier +7", f"tous +{largeur}"))
            self.assertFalse(r.termine)
            self.assertEqual(self.m.prieres, [])
        self.assertTrue(envoyer(self.b, COMMANDE.replace("dernier", "5")).termine)
        self.assertEqual(self.recu()["extraits"][0]["rang"], 5)

    def test_syntaxe_ambigue_hors_limite_ou_ligne_absente(self):
        for arg in ("", "2 ORME", "2 ORME tous", "2 ORME 0 +2", "2 ORME 3 +2",
                    "2 ORME 1 +41", "2 ORME 1 4", '2 "" 1 +1', "2 ORME 1 +0",
                    "2 ORME tous +1\nFIN", "2 ORME premier +4 '", "4 ORME 1 +2"):
            with self.subTest(arg=arg):
                self.assertFalse(envoyer(self.b, '/extraits "sous dossier/été.txt" ' + arg).termine)
        self.assertFalse(self.m.prieres)

    def test_ni_autre_racine_ni_lien_ni_fichier_cache_ni_tube(self):
        dehors = self.base.parent / "autre.txt"
        dehors.write_text(DONNEES)
        (self.base / "lien").symlink_to(dehors)
        (self.base / "alias").symlink_to(self.fichier.parent, target_is_directory=True)
        (self.base / ".cache").write_text(DONNEES)
        (self.base / "binaire").write_bytes(b"a\nORME\xff")
        (self.base / "grand").write_bytes(b"a\nORME" + b"z" * 2097152)
        if hasattr(os, "mkfifo"):
            os.mkfifo(self.base / "tube")
        for nom in ("autre.txt", "../autre.txt", str(dehors), "lien", "alias/été.txt",
                    ".cache", "binaire", "grand", "tube", "absent"):
            with self.subTest(nom=nom):
                self.assertFalse(envoyer(self.b, f'/extraits "{nom}" 2 ORME premier +3').termine)
        self.assertFalse(self.m.prieres)

    def test_permissions_natives_et_refus_du_client(self):
        for nom in ("lire", "chercher"):
            b, m = monter(self.base)
            b.harnais.golem.inscription.permissions.remove(nom)
            self.assertFalse(envoyer(b).termine)
            self.assertFalse(m.prieres)
            b, m = monter(self.base, sur_permission=lambda outil, args: "refuse" if outil == nom else "allow")
            self.assertFalse(envoyer(b).termine)
            self.assertFalse(m.prieres)
            b, m = monter(self.base)
            b.outils.enregistrer(nom, "remplacé", lambda **kw: "non")
            self.assertFalse(envoyer(b).termine)
            self.assertFalse(m.prieres)

    def test_budget_et_refus_avant_le_premier_appel(self):
        self.b.seuil_debordement = 85
        self.assertFalse(envoyer(self.b).termine)
        self.assertEqual(self.m.prieres, [])

    def test_un_texte_ordinaire_ou_un_modele_ne_peuvent_pas_declencher(self):
        self.assertNotIn("extraits", self.b.outils.noms())
        self.b.tourner(COMMANDE)
        self.assertNotIn("VENT", str(self.m.prieres))
        b, m = monter(self.base, 'OUTIL: ecrire {"chemin":"non","contenu":"x"}')
        self.assertFalse(envoyer(b).termine)
        self.assertFalse((self.base / "non").exists())
        self.assertEqual(len(m.prieres), 1)
        self.assertFalse(b._fil)

    def test_session_persistante_isolee_sans_flux(self):
        with patch.object(self.m, "_persistant", True, create=True), patch.object(
            self.m, "prier_isole", create=True, return_value="FIN: compris"
        ) as appel:
            self.assertTrue(envoyer(self.b).termine)
            appel.assert_called_once()
            self.assertIn("VENT", str(appel.call_args))
        self.assertFalse(self.m.prieres)

    def test_sans_fuite_du_diagnostic_ni_nouvelle_tentative(self):
        with patch.object(self.m, "prier", side_effect=runtime.ModeleError("privé VENT")) as appel:
            r = envoyer(self.b)
            self.assertFalse(r.termine)
            self.assertNotIn("VENT", str(r))
            appel.assert_called_once()
        self.assertFalse(self.b._fil)

    def test_acp_un_seul_bloc_puis_demande_normale(self):
        serveur = acp.ServeurACP(lambda _: self.b)
        sortie = io.StringIO()
        serveur._canal = sortie
        sid = serveur._nouvelle_session({"cwd": str(self.base)})["sessionId"]

        def demande(blocs, **options):
            message = {"method": "session/prompt", "id": 2, "params": {"sessionId": sid, "prompt": blocs}}
            rep = serveur.traite(message, **options)
            assert rep
            return rep["result"]["stopReason"]

        for blocs in ([bloc(COMMANDE), {"type": "image"}], [bloc("texte"), bloc(COMMANDE)],
                      [bloc("/extraits"), bloc("suite")], [bloc(COMMANDE + "\nAutre")]):
            self.assertEqual(demande(blocs), "refusal")
        signal = threading.Event()
        signal.set()
        self.assertEqual(demande([bloc(COMMANDE)], annulation=signal), "cancelled")
        self.assertFalse(self.m.prieres)
        self.assertEqual(demande([bloc(COMMANDE)]), "end_turn")
        self.assertIn("VENT", str(self.recu()))
        self.assertNotIn("VENT", sortie.getvalue())
        self.assertEqual(demande([bloc("suite")]), "end_turn")
        self.assertNotIn("VENT", str(self.m.prieres[1]))
        self.assertNotIn("/extraits", str(self.m.prieres[1]))
        self.assertFalse(serveur.sessions[sid].actifs)

    def test_commande_citee_et_option_inventee_par_le_modele(self):
        serveur = acp.ServeurACP(lambda _: self.b)
        serveur._canal = io.StringIO()
        sid = serveur._nouvelle_session({"cwd": str(self.base)})["sessionId"]
        serveur.traite({"method": "session/prompt", "id": 3, "params": {
            "sessionId": sid, "prompt": [bloc("Explique cette commande.\n" + COMMANDE)]}})
        self.assertEqual(len(self.m.prieres), 1)
        self.assertNotIn("VENT", str(self.m.prieres))
        with self.assertRaises(TypeError):
            self.b.outils.appeler("chercher", {"motif": "ORME", "extraits": True})

    def test_annulation_entre_lecture_et_envoi(self):
        import extraits
        signal = threading.Event()
        preparer = extraits.preparer

        def interrompre(*args):
            resultat = preparer(*args)
            signal.set()
            return resultat

        with patch.object(extraits, "preparer", side_effect=interrompre):
            r = self.b.tourner(COMMANDE, demande_extraits=True, arret_extraits=signal)
        self.assertFalse(r.termine)
        self.assertFalse(self.m.prieres)
        self.assertFalse(self.b._fil)

    def test_regle_de_coupe_independante_du_nombre_de_rangs(self):
        self.fichier.write_text("a\nORME [LONGUE] ORME [BREF] ORDRE")
        self.assertTrue(envoyer(self.b, COMMANDE.replace("dernier", "tous")).termine)
        data = self.recu()
        self.assertEqual(data["total"], 2)
        self.assertEqual([x["texte"] for x in data["extraits"]], [" [LONGU", " [BREF]"])
        self.assertTrue(all(x["coupe"] for x in data["extraits"]))

    def test_chemin_oblique_inverse_ne_change_pas_de_fichier(self):
        (self.base / "deux").write_text(DONNEES)
        self.assertFalse(envoyer(self.b, r"/extraits de\ux 2 ORME dernier +7").termine)
        self.assertFalse(self.m.prieres)

    def test_limite_totale_exacte_et_motif_litteral(self):
        self.fichier.write_text("a\n" + ("[a*]" + "ù" * 40) * 4, encoding="utf-8")
        cmd = COMMANDE.replace("ORME dernier +7", '"[a*]" tous +40')
        self.assertTrue(envoyer(self.b, cmd).termine)
        self.assertEqual([x["texte"] for x in self.recu()["extraits"]], ["ù" * 40] * 4)

    def test_terminal_sobre(self):
        with patch("builtins.input", side_effect=[COMMANDE, "quit"]), redirect_stdout(io.StringIO()):
            golem._discuter(self.b, self.b.harnais, self.base / "etat.json")
        self.assertIn("VENT", str(self.recu()))
        self.assertFalse(self.b._fil)


@unittest.skipUnless(TEXTUAL, "Textual requis pour le salon")
class TestSalonPassages(unittest.IsolatedAsyncioTestCase):
    async def test_saisie_directe_seule_et_reponse_hors_historique(self):
        with tempfile.TemporaryDirectory() as dossier:
            base = Path(dossier)
            (base / "notes.txt").write_text("ORME [VENT] RESTE")
            boucle, modele = monter(base, "FIN: réponse VENT", "FIN: suite")
            app = GolemConversation(boucle, boucle.harnais, base / "etat.json", "simulé")
            async with app.run_test(size=(120, 38)):
                def saisir(texte):
                    app.query_one("#saisie", TextArea).load_text(texte)
                    app.action_envoyer()

                cmd = "/extraits notes.txt 1 ORME dernier +7"
                app._goal = "OBJECTIF"
                saisir("/queue " + cmd)
                saisir("/tools disable lire")
                saisir(cmd)
                self.assertFalse(modele.prieres)
                saisir("/tools enable lire")
                with patch.object(app, "_rendre_entree", wraps=app._rendre_entree) as rendu:
                    saisir(cmd)
                    self.assertIn("réponse VENT", str(rendu.call_args_list))
                self.assertIn("VENT", str(modele.prieres[0]))
                self.assertNotIn("OBJECTIF", str(modele.prieres[0]))
                self.assertFalse(boucle._fil)
                self.assertNotIn("VENT", str(app._historique_salon))
                self.assertFalse(app._file_attente)
                saisir("suite")
                self.assertEqual(len(modele.prieres), 2)
                self.assertNotIn("VENT", str(modele.prieres[1]))
                self.assertNotIn("/extraits", str(modele.prieres[1]))
            for chemin in base.rglob("*.json"):
                self.assertNotIn("VENT", chemin.read_text())
