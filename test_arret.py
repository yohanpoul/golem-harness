"""Interruption locale aux frontières de la boucle et des connecteurs."""
from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

from capacite import Fenetre
from noyau import HarnaisKabbalistique, Inscription
from runtime import ArretTour, BoucleAgent, Capteur, ModeleAPI, ModeleCLI, ModeleSimule, Outils


def construire(modele, outils=None, **options):
    outils = outils or Outils()
    h = HarnaisKabbalistique(Inscription(
        portee="test", permissions=outils.noms(), duree="un essai", proprietaire="test"))
    return BoucleAgent(h, modele, outils, **options)


class TestArret(unittest.TestCase):
    def test_interruption_pendant_la_mesure_reste_sans_depart(self):
        for voie in ("api", "cli"):
            with self.subTest(voie=voie):
                arret = ArretTour()

                def compter(contenu):
                    arret.demander()
                    return 1

                limite = Fenetre(50, compter)
                transport = Mock(return_value={"choices": [{"message": {"content": "FIN: OK"}}]})
                runner = Mock(return_value=(0, "FIN: OK", ""))
                modele = (ModeleAPI(model="m", transport=transport, max_tokens=8, fenetre=limite)
                          if voie == "api" else
                          ModeleCLI(["local"], "m", max_tokens=8, runner=runner, fenetre=limite))
                b = construire(modele)
                r = b.tourner("Même texte", arret=arret)
                transport.assert_not_called()
                runner.assert_not_called()
                self.assertTrue(r.interrompu)
                self.assertFalse(r.envoi_incertain or r.outil_appele or r.termine)
                self.assertFalse(b.envois_incertains())
                self.assertTrue(b.tourner("Même texte", arret=ArretTour()).termine)

    def test_arret_avant_traitement_ne_consomme_pas_la_demande(self):
        arret = ArretTour()
        arret.demander()
        m = ModeleSimule(["FIN: OK"])
        b = construire(m)
        self.assertTrue(b.tourner("A", arret=arret).interrompu)
        self.assertFalse(m.prieres)
        self.assertTrue(b.tourner("A").termine)
        self.assertEqual(len(m.prieres), 1)

    def test_accord_recu_apres_interruption_ne_permet_pas_le_geste(self):
        arret = ArretTour()
        effet = Mock(return_value="OK")
        outils = Outils()
        outils.enregistrer("ecrire", "noter", effet)

        def confirmer(nom, args):
            self.assertTrue(arret.demander())
            return "allow"

        b = construire(ModeleSimule(['OUTIL: ecrire {}']), outils, sur_permission=confirmer)
        r = b.tourner("Dépose", arret=arret)
        self.assertTrue(r.interrompu and r.envoi_incertain)
        self.assertFalse(r.outil_appele)
        effet.assert_not_called()
        self.assertFalse(b._fil)

    def test_retrait_apres_question_pendant_le_vote(self):
        effet = Mock(return_value="OK")
        outils = Outils()
        outils.enregistrer("ecrire", "noter", effet)

        def confirmer(nom, args):
            outils.basculer(nom, activer=False)
            return "allow"

        b = construire(ModeleSimule(['OUTIL: ecrire {}']), outils, sur_permission=confirmer)
        r = b.tourner("Dépose", arret=ArretTour())
        self.assertFalse(r.termine or r.outil_appele or r.envoi_incertain)
        self.assertIn("désactivé", r.avis or "")
        effet.assert_not_called()

    def test_trop_tard_pour_remplacer_un_resultat_valide(self):
        arret = ArretTour()
        b = construire(ModeleSimule(["FIN: Bonjour"]))
        self.assertTrue(b.tourner("A", arret=arret).termine)
        self.assertFalse(arret.demander())
        self.assertEqual(b._fil[-1]["content"], "Bonjour")

    def test_arret_a_la_validation_et_aucune_fuite_vers_le_tour_suivant(self):
        arret = ArretTour()
        capteur = Capteur()
        initial = capteur.verifier

        def suspendre(texte, observations):
            arret.demander()
            return initial(texte, observations)

        b = construire(ModeleSimule(["FIN: Ancienne", "FIN: Nouvelle"]), capteur=capteur)
        with patch.object(capteur, "verifier", suspendre):
            r = b.tourner("A", arret=arret)
        self.assertTrue(r.interrompu)
        self.assertFalse(b._fil)
        self.assertTrue(b.tourner("B").termine)
        self.assertNotIn("Ancienne", str(b._fil))

    def test_aucun_second_appel_apres_geste_engage(self):
        arret = ArretTour()
        outils = Outils()
        effets = []

        def noter():
            arret.demander()
            effets.append("une fois")
            return "OK"

        outils.enregistrer("ecrire", "noter", noter)
        m = ModeleSimule(['OUTIL: ecrire {}', "FIN: Autre"])
        b = construire(m, outils)
        r = b.tourner("Note", arret=arret)
        self.assertTrue(r.interrompu and r.envoi_incertain and r.outil_appele)
        self.assertFalse(b.tourner("Note").termine)
        self.assertEqual(effets, ["une fois"])
        self.assertEqual(len(m.prieres), 1)
        self.assertTrue(b.tourner("Autre").termine)
