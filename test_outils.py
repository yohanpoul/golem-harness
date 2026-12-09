"""Tests des cinq vases : la surface d'outils, un vase par âme.

Chaque vase est pioché dans le dépôt officiel d'Hermès Agent ; les tests
vérifient que la copie tient : mêmes noms, mêmes formes d'arguments, mêmes
garde-fous (délai, troncature, refus bruyant).
"""

import tempfile
import unittest
from pathlib import Path

from outils import (
    DELAI_PAR_DEFAUT,
    LIMITE_RESULTATS,
    TOURS_ENFANT_PAR_DEFAUT,
    construire_vases,
)
from runtime import ModeleSimule


class TestCinqVases(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp(prefix="golem-vases-"))
        (self.dossier / "note.txt").write_text(
            "première ligne\nla lumière divine est coincée dans le fragment\n",
            encoding="utf-8",
        )

    def vases(self, **mots):
        return construire_vases(self.dossier, **mots)

    def test_le_coffre_est_une_source_de_lecture(self):
        """Le coffre de alice : lu par lire et chercher, jamais écrit par le golem.

        Une source, un être, un corps privé : le golem lit la source du monde,
        il écrit dans son propre dossier. Pas de deuxième système de mémoire.
        """
        with tempfile.TemporaryDirectory() as b:
            source = Path(b)
            vases = self.vases(coffre=source)
            (source / "source.md").write_text("la lumière descend", encoding="utf-8")
            lu = vases.appeler("lire", {"chemin": "source.md"})
            self.assertIn("lumière descend", lu)
            trouve = vases.appeler("chercher", {"motif": "lumière"})
            self.assertIn("source.md:1", trouve)
            vases.appeler("ecrire", {"chemin": "note.txt", "contenu": "x"})
            self.assertTrue((self.dossier / "note.txt").is_file())
            self.assertFalse((source / "note.txt").is_file())

    def test_les_cinq_vases_sont_enregistres_dans_l_ordre_des_ames(self):
        vases = self.vases()
        self.assertEqual(
            vases.noms(),
            ["lire", "ecrire", "chercher", "executer", "deleguer"],
        )

    def test_chaque_description_porte_sa_signature_json(self):
        # La règle du 09/12 : sans signature dans la description, le modèle
        # devine les noms d'arguments.
        for nom in self.vases().noms():
            with self.subTest(outil=nom):
                description = self.vases()._outils[nom].description
                self.assertIn("{", description)

    def test_lire_et_ecrire_restent_dans_la_racine(self):
        vases = self.vases()
        contenu = vases.appeler("lire", {"chemin": "note.txt"})
        self.assertIn("lumière divine", contenu)
        vases.appeler("ecrire", {"chemin": "sous/ecrit.txt", "contenu": "ok"})
        self.assertTrue((self.dossier / "sous" / "ecrit.txt").is_file())
        self.assertIn("introuvable", vases.appeler("lire", {"chemin": "rien.txt"}))

    def test_chercher_rend_fichier_ligne_texte(self):
        vases = self.vases()
        resultat = vases.appeler("chercher", {"motif": "fragment"})
        self.assertIn("note.txt:2:", resultat)
        self.assertIn("lumière divine", resultat)

    def test_chercher_anonce_l_absence(self):
        resultat = self.vases().appeler("chercher", {"motif": "zik"})
        self.assertIn("aucune occurrence", resultat)

    def test_chercher_respecte_le_plafond_de_lignes(self):
        for numero in range(LIMITE_RESULTATS + 5):
            (self.dossier / f"f{numero}.txt").write_text(f"motif {numero}\n", encoding="utf-8")
        resultat = self.vases().appeler("chercher", {"motif": "motif"})
        corps = resultat.split("\n… (")[0]
        self.assertLessEqual(len(corps.splitlines()), LIMITE_RESULTATS)
        self.assertIn("premières seulement", resultat)

    def test_le_parametre_noms_limite_les_vases(self):
        # Un enfant délégué ne reçoit que ses deux premiers vases.
        vases = self.vases(noms=["lire", "ecrire"])
        self.assertEqual(vases.noms(), ["lire", "ecrire"])

    def test_executer_rend_la_sortie(self):
        resultat = self.vases().appeler("executer", {"commande": "echo golem"})
        self.assertIn("golem", resultat)

    def test_executer_respecte_le_workdir(self):
        (self.dossier / "sous").mkdir()
        (self.dossier / "sous" / "marqueur.txt").write_text("ici\n", encoding="utf-8")
        resultat = self.vases().appeler(
            "executer", {"commande": "cat marqueur.txt", "workdir": "sous"}
        )
        self.assertIn("ici", resultat)

    def test_executer_rend_le_timeout_comme_une_reponse(self):
        resultat = self.vases(timeout=1).appeler(
            "executer", {"commande": "sleep 5"}
        )
        self.assertIn("timeout après 1 s", resultat)

    def test_deleguer_refuse_sans_modele_au_lieu_de_mentir(self):
        resultat = self.vases().appeler("deleguer", {"tache": "écris un fichier"})
        self.assertIn("aucun modèle", resultat)

    def test_deleguer_donnerait_une_reponse_a_lenfant(self):
        simule = ModeleSimule([
            'OUTIL: ecrire {"chemin": "enfant.txt", "contenu": "fait"}',
            "FIN: l'enfant a écrit son fichier",
        ])
        vases = self.vases(fabrique_modele=lambda: simule)
        resultat = vases.appeler("deleguer", {"tache": "écris enfant.txt"})
        self.assertIn("[délégué", resultat)
        self.assertIn("l'enfant a écrit son fichier", resultat)
        self.assertTrue((self.dossier / "enfant.txt").is_file())

    def test_le_delai_par_defaut_est_celui_du_depot_officiel(self):
        self.assertEqual(DELAI_PAR_DEFAUT, 180)
        self.assertEqual(TOURS_ENFANT_PAR_DEFAUT, 6)


if __name__ == "__main__":
    unittest.main()