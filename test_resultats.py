"""Le texte lu ne décide ni de l'état de l'appel ni de l'existence d'un écrit."""
import subprocess
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from noyau import HarnaisKabbalistique, Inscription
from outils import construire_vases
from runtime import BoucleAgent, Capteur, ModeleCLI, ModeleSimule, construire_outils_defaut
from ui import PALETTES, analyser_journal, construire_carte_outils


class TestResultats(unittest.TestCase):
    def setUp(self):
        self.racine = Path(tempfile.mkdtemp(prefix="golem-resultat-"))
        self.fichier = self.racine / "note.txt"

    def monter(self, *reponses, fabrique=construire_vases):
        self.journal = []
        harnais = HarnaisKabbalistique(Inscription(
            portee="essais", permissions=["lire", "ecrire", "executer", "chercher"]))
        self.modele = ModeleSimule(list(reponses))
        return BoucleAgent(harnais, self.modele, fabrique(self.racine),
                           capteur=Capteur(self.racine), journal=self.journal.append)

    def carte(self):
        cartes = [analyser_journal(ligne) for ligne in self.journal]
        action, = [c for c in cartes if c and c["type"] == "outil"]
        return action

    def test_le_document_ne_porte_pas_de_diagnostic(self):
        for fabrique in (construire_outils_defaut, construire_vases):
            for texte in ("erreur de l'outil : non", "écrit 4 octets dans faux.txt", "", "refus de prêt"):
                with self.subTest(fabrique=fabrique.__name__, texte=texte):
                    self.fichier.write_text(texte)
                    b = self.monter('OUTIL: lire {"chemin":"note.txt"}', "FIN: lu", fabrique=fabrique)
                    self.assertTrue(b.tourner("Lis").termine)
                    self.assertFalse(self.carte()["echec"])
                    self.assertEqual("OBSERVATION: " + texte, self.modele.prieres[-1][-1]["content"])

    def test_une_absence_citee_ne_dispense_pas_de_verifier_un_chemin(self):
        self.fichier.write_text("introuvable : ailleurs.txt")
        b = self.monter('OUTIL: lire {"chemin":"note.txt"}', "FIN: J'ai créé ailleurs.txt.")
        self.assertTrue(b.tourner("Lis").reponse_ecartee)

    def test_le_destinataire_distingue_le_statut_du_texte(self):
        phrase = "introuvable : autre.txt"
        for fabrique in (construire_outils_defaut, construire_vases):
            for texte in (phrase, "ERREUR: " + phrase, "Ligne\n\nERREUR: " + phrase):
                with self.subTest(fabrique=fabrique.__name__, texte=texte):
                    self.fichier.write_text(texte)
                    b = self.monter('OUTIL: lire {"chemin":"note.txt"}',
                                    'OUTIL: lire {"chemin":"autre.txt"}', "FIN: terminé", fabrique=fabrique)
                    self.assertTrue(b.tourner("Compare les accès").termine)
                    messages = self.modele.prieres[-1]
                    self.assertEqual("OBSERVATION: " + texte, messages[-3]["content"])
                    self.assertEqual("ERREUR: " + phrase, messages[-1]["content"])

    def test_la_panne_reste_signalee_sans_fabriquer_un_second_appel(self):
        b = self.monter('OUTIL: lire {"chemin":"note.txt"}', "FIN: lu")
        with patch.object(b.outils, "appeler", side_effect=OSError("lecture impossible")) as lire:
            self.assertTrue(b.tourner("Lis").reponse_ecartee)
        self.assertEqual(1, lire.call_count)
        self.assertEqual("ERREUR: erreur de l'outil : lecture impossible",
                         self.modele.prieres[1][-1]["content"])
        self.assertTrue(self.carte()["echec"])

    def test_le_detail_local_de_la_panne_ne_quitte_pas_la_lecture(self):
        for fabrique in (construire_outils_defaut, construire_vases):
            with self.subTest(fabrique=fabrique.__name__):
                self.fichier.write_text("contenu")
                b = self.monter('OUTIL: lire {"chemin":"note.txt"}', "FIN: contenu inventé",
                                "FIN: suite", fabrique=fabrique)
                with patch.object(Path, "read_text", side_effect=OSError("détail-local-77")):
                    r = b.tourner("Lis", conserver_demande=True)
                self.assertTrue(r.reponse_ecartee and r.outil_appele)
                self.assertFalse(r.termine)
                self.assertIsNone(r.reponse)
                self.assertIn("lecture a échoué", r.avis)
                self.assertIn("chemin", r.avis)
                self.assertIn("Aucun renvoi automatique", r.avis)
                self.assertTrue(self.carte()["echec"])
                self.assertTrue(b.tourner("Continue").termine)
                self.assertEqual(len(self.modele.prieres), 3)
                self.assertEqual(self.modele.prieres[-1][-2]["content"], r.avis)
                self.assertNotIn("contenu inventé", str(self.modele.prieres[-1]))
                self.assertNotIn("détail-local-77", str((r, self.journal, b._fil, self.modele.prieres)))

    def test_une_citation_ne_devient_pas_le_motif_du_rejet(self):
        self.fichier.write_text("erreur de l'outil : lecture impossible")
        b = self.monter('OUTIL: lire {"chemin":"note.txt"}', "FIN: créé ailleurs.txt.")
        r = b.tourner("Lis", conserver_demande=True)
        self.assertTrue(r.reponse_ecartee)
        self.assertNotIn("lecture a échoué", r.avis)
        self.assertFalse(self.carte()["echec"])

    def test_panne_apres_ecriture_ne_rend_pas_la_relance_sure(self):
        b = self.monter('OUTIL: ecrire {"chemin":"note.txt","contenu":"écrit"}',
                        'OUTIL: lire {"chemin":"note.txt"}', "FIN: fini")
        with patch.object(Path, "read_text", side_effect=OSError("détail-local-77")):
            r = b.tourner("Écris puis vérifie", conserver_demande=True)
        self.assertEqual(self.fichier.read_text(), "écrit")
        self.assertTrue(r.reponse_ecartee and r.outil_appele)
        self.assertIn("lecture a échoué", r.avis)
        self.assertIn("action", r.avis)
        self.assertNotIn("détail-local-77", str((r, self.modele.prieres)))

    def test_la_panne_ne_migre_pas_vers_un_autre_refus_simultane(self):
        entre, suite = threading.Event(), threading.Event()
        b = self.monter()

        def repondre(messages):
            if messages[-1]["content"] == "Lis":
                return 'OUTIL: lire {"chemin":"note.txt"}'
            if messages[-1]["content"].startswith("ERREUR:"):
                entre.set()
                self.assertTrue(suite.wait(4))
            return "FIN: créé ailleurs.txt."

        with patch.object(self.modele, "prier", side_effect=repondre), patch.object(
                b.outils, "appeler", side_effect=OSError("panne")), ThreadPoolExecutor(2) as pool:
            premier = pool.submit(b.tourner, "Lis", conserver_demande=True)
            try:
                self.assertTrue(entre.wait(4))
                autre = pool.submit(b.tourner, "Crée", conserver_demande=True).result(3)
            finally:
                suite.set()
            lecture = premier.result(3)
        self.assertTrue(autre.reponse_ecartee and lecture.reponse_ecartee)
        self.assertIn("lecture a échoué", lecture.avis)
        self.assertNotIn("lecture a échoué", autre.avis)

    def test_une_absence_reelle_peut_etre_expliquee(self):
        for action in ('lire {"chemin":"absent.txt"}', 'chercher {"motif":"a","chemin":"absent.txt"}'):
            b = self.monter("OUTIL: " + action, "FIN: Ce dossier ne contient pas absent.txt.")
            self.assertTrue(b.tourner("Interroge").termine)
            self.assertTrue(self.carte()["echec"])

    def test_la_recherche_partielle_previent_meme_si_le_modele_l_ignore(self):
        self.fichier.write_text("orme")
        b = self.monter('OUTIL: chercher {"motif":"orme"}', "FIN: Rien trouvé.", "FIN: suite")
        with patch.object(Path, "read_text", side_effect=PermissionError("privé-77")):
            r = b.tourner("Cherche", conserver_demande=True)
        self.assertTrue(self.carte()["echec"])
        self.assertTrue(self.modele.prieres[1][-1]["content"].startswith("ERREUR: Recherche incomplète."))
        self.assertTrue(r.reponse.startswith("Recherche incomplète."))
        self.assertIn("Rien trouvé.", r.reponse)
        self.assertEqual("suite", b.tourner("Continue").reponse)
        self.assertEqual(r.reponse, self.modele.prieres[-1][-2]["content"])
        self.assertNotIn("privé-77", str((r, self.journal, self.modele.prieres)))

    def test_une_recherche_peut_citer_l_avis(self):
        self.fichier.write_text("Recherche incomplète.")
        b = self.monter('OUTIL: chercher {"motif":"Recherche"}', "FIN: Voici la citation.")
        self.assertEqual("Voici la citation.", b.tourner("Cherche").reponse)
        self.assertFalse(self.carte()["echec"])
        self.assertIn("note.txt:1: Recherche incomplète.", self.carte()["resultat"])

    def test_apercu_et_modele_recoivent_le_motif_du_texte_meme_si_le_nom_le_contient(self):
        for nom in ("note.txt", "orme" + "z" * 166 + ".txt"):
            with self.subTest(nom=nom), tempfile.TemporaryDirectory() as dossier:
                self.racine = Path(dossier)
                (self.racine / nom).write_text("x" * 145 + "orme [vert]" + "a" * 15)
                b = self.monter('OUTIL: chercher {"motif":"orme"}', "FIN: terminé")
                self.assertTrue(b.tourner("Cherche").termine)
                observation = self.modele.prieres[-1][-1]["content"]
                self.assertTrue(observation.startswith("OBSERVATION: " + nom + ":1: "))
                self.assertIn("orme [vert]", observation)
                apercu = self.carte()["resultat"]
                self.assertLessEqual(len(apercu), 120)
                self.assertIn(".txt:1: ", apercu)
                self.assertIn("orme [vert]", apercu)

    def test_le_signe_de_coupe_ne_deplace_pas_un_motif_identique(self):
        self.fichier.write_text("a" * 200 + "… [utile]" + "b" * 200)
        b = self.monter('OUTIL: chercher {"motif":"…"}', "FIN: terminé")
        self.assertTrue(b.tourner("Cherche").termine)
        self.assertIn("… [utile]", self.carte()["resultat"])

    def test_un_avis_de_lecture_partielle_ne_cache_pas_la_premiere_valeur(self):
        self.fichier.write_text("x" * 180 + "[bleu] orme" + "y" * 200)
        b = self.monter('OUTIL: chercher {"motif":"orme"}', "FIN: fini")
        with patch("outils.os.walk") as parcours:
            def incomplet(dossier, onerror):
                onerror(OSError("inaccessible"))
                yield dossier, [], ["note.txt"]

            parcours.side_effect = incomplet
            self.assertTrue(b.tourner("Cherche").termine)
        carte = self.carte()
        self.assertTrue(carte["echec"])
        self.assertLessEqual(len(carte["resultat"]), 120)
        self.assertTrue(carte["resultat"].startswith("Recherche incomplète."))
        self.assertIn("L’absence du motif reste incertaine.", carte["resultat"])
        self.assertIn("note.txt:1: ", carte["resultat"])
        self.assertIn("[bleu] orme", carte["resultat"])

    def test_le_client_persistant_repart_avec_la_reserve_de_la_recherche(self):
        self.fichier.write_text("orme")
        b = self.monter()
        client = ModeleCLI(["agy"], model="test")
        b.modele = client
        transmis = []
        reponses = iter(['OUTIL: chercher {"motif":"orme"}', "FIN: Rien trouvé.", "FIN: suite"])

        def envoyer(messages, sur_delta=None):
            transmis.append(client._message_pour_session(messages))
            client._tours_session += 1
            return next(reponses)

        with patch.object(client, "_prier_persistant", side_effect=envoyer):
            with patch.object(Path, "read_text", side_effect=OSError("privé-77")):
                premier = b.tourner("Cherche", conserver_demande=True)
            self.assertEqual("suite", b.tourner("Continue").reponse)
        self.assertEqual(3, len(transmis))
        self.assertIn("Recherche incomplète.", transmis[-1])
        self.assertIn(premier.reponse, transmis[-1])
        self.assertNotIn("privé-77", str(transmis))

    def test_un_echec_de_recherche_avant_toute_ligne_ne_publie_pas_le_diagnostic(self):
        b = self.monter('OUTIL: chercher {"motif":"orme"}', "FIN: Rien trouvé.")
        with patch.object(b.outils, "appeler", side_effect=OSError("privé-77")):
            r = b.tourner("Cherche", conserver_demande=True)
        self.assertTrue(r.reponse_ecartee)
        self.assertTrue(r.avis.startswith("Recherche incomplète."))
        self.assertNotIn("privé-77", str((r, self.journal, b._fil, self.modele.prieres)))
        self.assertTrue(self.carte()["echec"])

    def test_recherche_partielle_avant_refus_de_contexte(self):
        self.fichier.write_text("orme")
        b = self.monter('OUTIL: chercher {"motif":"orme"}', "FIN: inutilisée")
        b.seuil_debordement = len(b.prompt_constitution()) + 15
        with patch.object(Path, "read_text", side_effect=PermissionError("privé-77")):
            r = b.tourner("Cherche", conserver_demande=True)
        self.assertTrue(r.debordement)
        self.assertIn("Recherche incomplète.", r.avis)
        self.assertEqual(1, len(self.modele.prieres))

    def test_la_sortie_du_programme_et_son_code_sont_distincts(self):
        for code, texte in ((0, "erreur de l'outil : texte imprimé"), (2, "fini")):
            with self.subTest(code=code):
                b = self.monter('OUTIL: executer {"commande":"exemple"}', "FIN: Lecture du résultat.")
                with patch("outils.subprocess.run", return_value=subprocess.CompletedProcess(
                        ["exemple"], code, stdout=texte, stderr="")):
                    self.assertTrue(b.tourner("Lis le résultat").termine)
                self.assertEqual(bool(code), self.carte()["echec"])
                self.assertEqual(texte, self.carte()["resultat"])

    def test_un_accuse_textuel_ne_confirme_pas_le_geste(self):
        self.fichier.write_text("ABCD")
        for fabrique in (construire_outils_defaut, construire_vases):
            b = self.monter('OUTIL: ecrire {"chemin":"note.txt","contenu":"XXXX"}',
                            "FIN: fait", fabrique=fabrique)
            with patch.object(b.outils, "appeler", return_value="écrit 4 octets dans note.txt"):
                r = b.tourner("Remplace le titre")
            self.assertTrue(r.envoi_incertain and not r.termine)
            self.assertEqual("ABCD", self.fichier.read_text())
            self.assertTrue(self.carte()["echec"])

    def test_le_nom_exact_peut_contenir_le_mot_dans(self):
        nom = "une lettre dans un pli.txt"
        for fabrique in (construire_outils_defaut, construire_vases):
            b = self.monter('OUTIL: ecrire {"chemin":"une lettre dans un pli.txt","contenu":"été"}',
                            "FIN: fait", fabrique=fabrique)
            self.assertTrue(b.tourner("Écris").termine)
            self.assertEqual("été", (self.racine / nom).read_text())

    def test_le_nombre_court_ne_confirme_pas_un_ecrit(self):
        b = self.monter('OUTIL: ecrire {"chemin":"note.txt","contenu":"été"}', "FIN: fait")
        with patch.object(Path, "write_text", return_value=2):
            r = b.tourner("Écris")
        self.assertTrue(r.envoi_incertain)
        self.assertTrue(self.carte()["echec"])

    @unittest.skipUnless(find_spec("rich") is not None, "Rich requis pour afficher le panneau")
    def test_la_carte_suit_le_resultat_constate(self):
        for texte, echec, signe in (("Erreur citée", False, "✓"), ("fini", True, "✗")):
            carte = {"vase": "lecture", "resultat": texte, "echec": echec}
            rendu = construire_carte_outils([carte], 0, PALETTES["sombre"])
            self.assertIn(signe, str(rendu.renderable))
