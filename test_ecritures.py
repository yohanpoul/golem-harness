"""Un effet natif par proposition dans une tâche et ses délégations."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from noyau import HarnaisKabbalistique, Inscription
from outils import construire_vases
from runtime import BoucleAgent, ModeleSimule, construire_outils_defaut


def action(nom, **args):
    return "OUTIL: " + nom + " " + json.dumps(args, ensure_ascii=False)


A = action("ecrire", chemin="x.txt", contenu="Été \n")
B = action("ecrire", chemin="x.txt", contenu="Été")
AUTRE = action("ecrire", chemin="y.txt", contenu="Été \n")
COPIE = action("ecrire", contenu="Été \n", chemin="./x.txt")
LIRE = action("lire", chemin="repere.txt")
CONFIER = action("deleguer", tache="Inscris le titre")
FIN = "FIN: terminé"


class TestEcritures(unittest.TestCase):
    def setUp(self):
        self.racine = Path(tempfile.mkdtemp(prefix="golem-ecritures-"))
        (self.racine / "repere.txt").write_text("Repère 73")
        self.fichier = self.racine / "x.txt"
        self.votes = []

    def boucle(self, reponses, *, enfant=(), voter=None, registre=None):
        def confirmer(nom, args):
            self.votes.append(nom)
            return voter(nom, args) if voter else "allow"

        h = HarnaisKabbalistique(Inscription(portee="essai", permissions=["lire", "ecrire", "deleguer"]))
        outils = registre or construire_vases(self.racine, lambda: ModeleSimule(list(enfant)))
        self.modele = ModeleSimule(reponses)
        return BoucleAgent(h, self.modele, outils, sur_permission=confirmer)

    def test_le_dernier_texte_est_propre_au_fichier_et_a_la_demande(self):
        for fabrique in (construire_outils_defaut, construire_vases):
            with self.subTest(fabrique=fabrique):
                self.votes = []
                registre = fabrique(self.racine)
                b = self.boucle([A, LIRE, AUTRE, COPIE, B, A, FIN, A, FIN], registre=registre)
                with patch.object(registre, "appeler", wraps=registre.appeler) as agir:
                    self.assertTrue(b.tourner("Titre").termine)
                    self.assertEqual(["ecrire", "lire", "ecrire", "ecrire", "ecrire"], self.votes)
                    self.assertEqual(5, agir.call_count)
                    self.assertIn("non répétée", self.modele.prieres[4][-1]["content"])
                    self.assertIn("Repère 73", self.modele.prieres[2][-1]["content"])
                    self.assertTrue(b.tourner("Titre").termine)
                    self.assertEqual(6, agir.call_count)
                self.assertEqual("Été \n", self.fichier.read_text())
                self.assertEqual("Été \n", (self.racine / "y.txt").read_text())

    def test_le_refus_tient_jusqu_a_la_prochaine_demande(self):
        def voter(nom, args):
            return "refuse" if len(self.votes) == 1 else "allow"

        b = self.boucle([A, LIRE, COPIE, AUTRE, FIN, A, FIN], voter=voter)
        self.assertTrue(b.tourner("Inscrire les titres").termine)
        self.assertFalse(self.fichier.exists())
        self.assertEqual(["ecrire", "lire", "ecrire"], self.votes)
        self.assertIn("refusée", self.modele.prieres[3][-1]["content"])
        self.assertTrue(b.tourner("Inscrire les titres").termine)
        self.assertEqual("Été \n", self.fichier.read_text())

    def test_une_demande_intercalee_ne_recupere_pas_le_registre_du_parent(self):
        def voter(nom, args):
            if nom == "lire":
                self.assertTrue(b.tourner("Autre demande").termine)
            return "allow"

        b = self.boucle([A, LIRE, A, FIN, COPIE, FIN], voter=voter)
        self.assertTrue(b.tourner("Première demande").termine)
        self.assertEqual(["ecrire", "lire", "ecrire"], self.votes)

    def test_remplacer_l_outil_ne_transmet_pas_sa_semantique(self):
        appels = []
        registre = construire_vases(self.racine)

        def ajouter(chemin, contenu):
            appels.append(contenu)
            return "Ajout enregistré"

        registre.enregistrer("ecrire", "ajouter une ligne", ajouter)
        b = self.boucle([A, A, FIN], registre=registre)
        self.assertTrue(b.tourner("Deux lignes identiques").termine)
        self.assertEqual(["Été \n", "Été \n"], appels)
        self.assertEqual(["ecrire", "ecrire"], self.votes)

    def test_changement_pendant_la_question(self):
        def remplacer(nom, args):
            args["chemin"] = "ailleurs.txt"
            return "allow"

        b = self.boucle([A, FIN], voter=remplacer)
        r = b.tourner("Titre")
        self.assertFalse(r.termine)
        self.assertIn("changé", r.avis or "")
        self.assertFalse(self.fichier.exists())
        self.assertFalse((self.racine / "ailleurs.txt").exists())

    def test_parent_et_enfant_partagent_les_ecritures_de_la_meme_demande(self):
        for proposition in ([A, CONFIER, FIN], [CONFIER, A, FIN]):
            with self.subTest(ordre=proposition):
                self.votes = []
                b = self.boucle(proposition, enfant=[A, COPIE, FIN])
                self.assertTrue(b.tourner("Titre").termine)
                self.assertEqual(1, self.votes.count("ecrire"))
                self.assertEqual(1, self.votes.count("deleguer"))

    def test_un_retour_perdu_interrompt_avant_toute_nouvelle_proposition(self):
        for cause in ("vide", "exception"):
            with self.subTest(cause=cause):
                b = self.boucle([A, LIRE, "FIN: repère"])
                agir = b.outils.appeler

                def interrompre(nom, args):
                    suite = agir(nom, args)
                    if nom != "ecrire":
                        return suite
                    if cause == "exception":
                        raise OSError("après le geste")
                    return ""

                with patch.object(b.outils, "appeler", interrompre):
                    r = b.tourner("Fais une copie")
                    self.assertTrue(r.envoi_incertain and r.outil_appele and not r.termine)
                    self.assertIn("doublon", r.avis or "")
                    self.assertEqual(0, b.tourner("Fais une copie").tours)
                    self.assertEqual(1, len(self.modele.prieres))
                    self.assertEqual("Été \n", self.fichier.read_text())
                    self.assertTrue(b.tourner("Lis le repère").termine)
                    self.assertEqual(3, len(self.modele.prieres))

    def test_un_retour_perdu_chez_l_enfant_ne_redonne_pas_la_main_au_modele_parent(self):
        b = self.boucle([CONFIER, A, FIN], enfant=[A, FIN])
        ecrire = Path.write_text

        def panne(fichier, *args, **kw):
            ecrire(fichier, *args, **kw)
            raise OSError("après écriture")

        with patch.object(Path, "write_text", panne):
            r = b.tourner("Confie le titre")
        self.assertTrue(r.envoi_incertain and not r.termine)
        self.assertEqual(["deleguer", "ecrire"], self.votes)
        self.assertEqual(1, len(self.modele.prieres))
        self.assertEqual("Été \n", self.fichier.read_text())
        self.assertEqual(0, b.tourner("Confie le titre").tours)
