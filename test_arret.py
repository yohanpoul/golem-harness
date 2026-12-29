"""Interruption locale aux frontières de la boucle et des connecteurs."""
from __future__ import annotations

import os
import select
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest.mock import Mock, call, patch

from capacite import Fenetre
from noyau import HarnaisKabbalistique, Inscription
from runtime import (ArretTour, BoucleAgent, Capteur, EnvoiIncertain, ModeleAPI, ModeleCLI,
                     ModeleSimule, Outils)


def construire(modele, outils=None, **options):
    outils = outils or Outils()
    h = HarnaisKabbalistique(Inscription(
        portee="test", permissions=outils.noms(), duree="un essai", proprietaire="test"))
    return BoucleAgent(h, modele, outils, **options)


class TestFermetureClient(unittest.TestCase):
    def setUp(self):
        self.modele = ModeleCLI(["agy"], model="test")
        self.proc = Mock()
        self.modele._proc = self.proc
        self.addCleanup(self.modele.fermer)

    def test_fin_normale_ferme_les_deux_sorties_une_fois(self):
        self.modele.fermer()
        self.modele.fermer()
        self.assertEqual(self.proc.mock_calls, [
            call.stdin.close(), call.wait(timeout=1.5),
            call.stdout.close(), call.stderr.close()])

    def test_fin_forcee_attend_le_code_et_ferme_aussi_la_derniere_sortie(self):
        self.proc.wait.side_effect = [subprocess.TimeoutExpired("client", 1.5), -9]
        self.proc.stdout.close.side_effect = OSError("fermeture")
        self.modele.fermer()
        self.assertEqual(self.proc.mock_calls, [
            call.stdin.close(), call.wait(timeout=1.5), call.kill(),
            call.wait(timeout=1.5), call.stdout.close(), call.stderr.close()])

    def test_sans_confirmation_pas_de_remplacement_avant_la_fin_observee(self):
        self.proc.wait.side_effect = subprocess.TimeoutExpired("client", 1.5)
        self.proc.kill.side_effect = OSError("signal refusé")
        self.proc.poll.return_value = None
        nouveau = Mock()
        nouveau.stdin.write.side_effect = len
        nouveau.stdout.readline.return_value = '{"event":"result","result":{"response":"FIN: reçu"}}'
        boucle = construire(self.modele)
        with patch("runtime.subprocess.Popen", return_value=nouveau) as ouvrir, \
                patch("runtime.shutil.rmtree") as liberer, \
                patch("runtime.tempfile.mkdtemp", return_value="autre") as creer:
            self.modele._dossier_neutre = Path("premier")
            self.addCleanup(setattr, self.modele, "_dossier_neutre", None)
            self.modele.fermer()
            self.modele.prechauffer()
            r = boucle.tourner("Question indépendante")
            self.assertFalse(r.termine or r.envoi_incertain or r.appels)
            self.assertIn("client précédent", r.avis or "")
            self.assertEqual(r.tours, 0)
            self.proc.kill.assert_called_once_with()
            self.assertEqual(self.proc.wait.call_count, 2)
            self.proc.stdout.close.assert_called_once_with()
            self.proc.stderr.close.assert_called_once_with()
            ouvrir.assert_not_called()
            creer.assert_not_called()
            liberer.assert_not_called()

            self.proc.poll.return_value = 0
            self.assertEqual(boucle.tourner("Question indépendante").reponse, "reçu")
            liberer.assert_called_once_with(Path("premier"), ignore_errors=True)
            ouvrir.assert_called_once()
            nouveau.stdin.write.assert_called_once()
            self.modele.fermer()

    def test_signal_accepte_sans_code_de_fin_et_verification_indisponible(self):
        self.proc.wait.side_effect = subprocess.TimeoutExpired("client", 1.5)
        self.proc.poll.side_effect = OSError("détail privé")
        self.modele.fermer()
        with patch("runtime.subprocess.Popen") as ouvrir:
            r = construire(self.modele).tourner("Autre question")
            self.assertIn("client précédent", r.avis or "")
            self.assertNotIn("privé", r.avis or "")
            self.assertFalse(r.appels)
            self.proc.kill.assert_called_once_with()
            ouvrir.assert_not_called()


@unittest.skipUnless(os.name == "posix", "tubes du client persistant")
class TestTubes(unittest.TestCase):
    @contextmanager
    def client(self, limite=5):
        modele = ModeleCLI(["agy"], model="test", timeout=limite)
        proc = Mock()
        proc.poll.return_value = None
        with ExitStack() as fichiers:
            def tube():
                lecture, ecriture = os.pipe()
                return (fichiers.enter_context(os.fdopen(lecture, "r", encoding="utf-8")),
                        fichiers.enter_context(os.fdopen(ecriture, "w", encoding="utf-8")))

            entree, proc.stdin = tube()
            proc.stdout, sortie = tube()
            proc.stderr, erreurs = tube()
            modele._proc = proc
            with ThreadPoolExecutor(1) as travail:
                try:
                    yield modele, travail, entree, sortie, erreurs
                finally:
                    # Même une régression qui attend indéfiniment doit libérer le test.
                    entree.close()
                    sortie.close()
                    erreurs.close()
            modele.fermer()

    def test_stop_sans_ligne_complete_et_sans_reponse(self):
        for debut in (b"", b'{"event":"result","rep":"\xc3'):
            with self.subTest(debut=debut), self.client() as (m, travail, entree, sortie, _):
                b = construire(m)
                signal = ArretTour()
                futur = travail.submit(b.tourner, "Relevé", arret=signal)
                self.assertTrue(select.select([entree], [], [], 1)[0])
                self.assertIn("Relevé", entree.readline())
                if debut:
                    os.write(sortie.fileno(), debut)
                signal.demander()
                r = futur.result(1)
                self.assertTrue(r.interrompu and r.envoi_incertain)
                self.assertFalse(r.termine)
                self.assertIsNone(m._proc)
                self.assertEqual(0, b.tourner("Relevé").tours)

    def test_delai_meme_si_la_sortie_reste_incomplete(self):
        with self.client(limite=1) as (m, travail, entree, sortie, _):
            b = construire(m)
            futur = travail.submit(b.tourner, "Relevé")
            self.assertTrue(select.select([entree], [], [], 1)[0])
            os.write(sortie.fileno(), b'{"event":"result"')
            r = futur.result(3)
            self.assertTrue(r.envoi_incertain and not r.termine and not r.interrompu)
            self.assertIn("délai", (r.avis or "").lower())
            self.assertIn("doublon", r.avis or "")
            self.assertIsNone(m._proc)
            self.assertEqual(0, b.tourner("Relevé").tours)

    def test_delai_sur_une_entree_que_le_client_ne_lit_plus(self):
        with self.client(limite=1) as (m, travail, entree, _, _diag):
            futur = travail.submit(m.prier, [{"role": "user", "content": "ab" * 1000000}])
            self.assertTrue(select.select([entree], [], [], 1)[0])
            with self.assertRaisesRegex(EnvoiIncertain, "Délai"):
                futur.result(3)
            self.assertIsNone(m._proc)

    def test_resultat_sur_un_envoi_encore_incomplet(self):
        with self.client() as (m, travail, entree, sortie, _):
            futur = travail.submit(m.prier, [{"role": "user", "content": "ab" * 1000000}])
            self.assertTrue(select.select([entree], [], [], 1)[0])
            os.write(sortie.fileno(), b'{"event":"result","result":{"response":"FIN: oui"}}\n')
            with self.assertRaises(EnvoiIncertain):
                futur.result(1)
            self.assertIsNone(m._proc)

    def test_sortie_complete_apres_diagnostic_volumineux(self):
        with self.client() as (m, travail, entree, sortie, erreurs):
            futur = travail.submit(m.prier, [{"role": "user", "content": "Début"}])
            self.assertTrue(select.select([entree], [], [], 1)[0])
            self.assertIn("Début", entree.readline())
            os.set_blocking(erreurs.fileno(), False)
            for _i in range(96):
                self.assertTrue(select.select([], [erreurs], [], 1)[1])
                os.write(erreurs.fileno(), b"d" * 4096)
            os.write(sortie.fileno(), b'{"event":"result","result":{"response":"FIN: oui"}}\n')
            self.assertEqual("FIN: oui", futur.result(1))
            self.assertEqual(1, m._tours_session)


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
