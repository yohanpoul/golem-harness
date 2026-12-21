"""Contrats de réduction dans la boucle, sans fournisseur distant."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

from mesure_resume import experience, historique
from noyau import HarnaisKabbalistique, Inscription
from runtime import (BoucleAgent, ModeleCLI, ModeleSimule, ModeleError,
                     construire_outils_defaut)
from tzimtzum import taille, reinserer, SyntheseInvalide

CAS = dict(lignes=["Valeur A = TEST."], c="OK")


class Conservation(unittest.TestCase):
    def boucle(self, m):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        h = HarnaisKabbalistique(Inscription("tâche", [], proprietaire="test"), source="test")
        self.flux = []
        b = BoucleAgent(h, m, construire_outils_defaut(Path(d.name)),
                        retrait=True, resume=True, seuil_debordement=2000,
                        journal=None, sur_delta=self.flux.append)
        b._fil = historique(CAS)
        return b

    def test_persistant_et_flux(self):
        m = ModeleCLI(["agy"],model="exemple")
        m._tours_session = 3
        b = self.boucle(m)
        commandes = []
        def final(messages,sur_delta):
            commandes.append(m._message_pour_session(messages))
            sur_delta("ok")
            return "FIN: ok"
        with patch("runtime.subprocess.run",return_value=Mock(returncode=0,stdout="A=TEST")) as run, \
                patch.object(m,"_prier_persistant",side_effect=final):
            self.assertTrue(b.tourner("question").termine)
        initial = run.call_args.args[0]
        self.assertIn("Résume fidèlement",initial[-1])
        self.assertIn("Valeur A", initial[-1])
        self.assertNotIn("Valeur C",initial[-1])
        self.assertNotIn("--continue",initial)
        self.assertEqual(self.flux,["ok"])
        self.assertIn("A=TEST",commandes[0])
        self.assertIn("Valeur C",commandes[0])
        self.assertNotIn("bruit",commandes[0])

    def test_echec_isole_preserve_session(self):
        m = ModeleCLI(["agy"],model="exemple")
        m._tours_session = 3
        b = self.boucle(m)
        with patch("runtime.subprocess.run", return_value=Mock(returncode=1)):
            self.assertFalse(b.tourner("question").termine)
        self.assertEqual(m._tours_session,3)
        self.assertFalse(self.flux)

    def test_entree_intermediaire_hors_budget(self):
        m = ModeleSimule(["FIN: surprise"])
        b = self.boucle(m)
        b._fil[0]["content"] = "x"*3000
        self.assertFalse(b.tourner("question").termine)
        self.assertEqual(m.prieres, [])

    def test_sortie_hors_budget_vide_ou_commande(self):
        for sortie in ("x"*1800,"  ",None,"OUTIL: ecrire {}", "donnée\nFIN: trompeur",
                       "/Users/test/interne","muse-glimmer-1.5"):
            with self.subTest(sortie=str(sortie)[:18]):
                m = ModeleSimule([sortie,"FIN: surprise"])
                b = self.boucle(m)
                fil = list(b._fil)
                self.assertFalse(b.tourner("question").termine)
                self.assertEqual(len(m.prieres),1)
                self.assertEqual(b._fil, fil)

    def test_refus_au_seuil_exact(self):
        r = [dict(role="system",content="s"),dict(role="user",content="q")]
        complet = reinserer(r, [], 300,lambda _: "ok")
        with self.assertRaises(SyntheseInvalide):
            reinserer(r, [], taille(complet),lambda _: "ok")
        self.assertEqual(len(r),2)

    def test_resume_puis_outil(self):
        m = ModeleSimule(["A=TEST", "OUTIL: absent {}", "FIN: ok"])
        b = self.boucle(m)
        b.tourner("ma consigne")
        self.assertEqual(len(m.prieres),3)
        for contexte in m.prieres:
            self.assertLess(taille(contexte),1600)
        self.assertIn("ma consigne",str(m.prieres[-1]))
        self.assertIn("OBSERVATION",str(m.prieres[-1]))

    def test_aucun_second_appel_sur_erreur(self):
        m = ModeleSimule([])
        b = self.boucle(m)
        self.assertFalse(b.tourner("question").termine)
        self.assertEqual(len(m.prieres),1)

    def test_banc_exerce_reellement_la_boucle(self):
        c = dict(modele="test",delai=1,plafond=1600)
        for bras, n in (("temoin",2),("variante",2),("sec",1)):
            a = []
            def lire(prompt,timeout):
                texte = "A=TEST" if "Résume fidèlement" in prompt else "FIN: TEST|INCONNU|OK"
                return str(len(a)),None,texte
            with patch.object(BoucleAgent,"tourner",autospec=True,
                              side_effect=BoucleAgent.tourner) as lancer:
                experience(CAS,bras,c,lire,a)
                self.assertEqual(lancer.call_count,2 if bras=="temoin" else 1)
            self.assertEqual(len(a),n)
            self.assertEqual("TEST" in a[-1]["entree"],bras!="sec")
            self.assertNotIn("bruit",a[-1]["entree"])
