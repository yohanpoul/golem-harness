"""Tests des cinq vases : la surface d'outils, un vase par âme.

Chaque vase est pioché dans le dépôt officiel d'Hermès Agent ; les tests
vérifient que la copie tient : mêmes noms, mêmes formes d'arguments, mêmes
garde-fous (délai, troncature, refus bruyant).
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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
        """Le coffre : lu par lire et chercher, jamais écrit par le golem.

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

    def test_recherche_garde_le_voisinage_de_la_premiere_occurrence(self):
        lignes = ["  court abc [1]  ", "x" * 160 + "abc [2]", "[3] abc" + "y" * 400,
                  "é🧭" * 160 + "[4] abc" + "à" * 175 + "abc [5]"]
        (self.dossier / "note.txt").write_text("\n".join(lignes))
        r = self.vases().appeler("chercher", {"motif": "abc"})
        self.assertEqual(len(lignes), len(r.splitlines()))
        for i, (source, ligne) in enumerate(zip(lignes, r.splitlines()), 1):
            with self.subTest(numero=i):
                adresse = f"note.txt:{i}: "
                self.assertTrue(ligne.startswith(adresse))
                extrait = ligne[len(adresse):]
                self.assertLessEqual(len(extrait), 160)
                self.assertIn(extrait.strip("…"), source)
                self.assertIn(f"[{i}]", extrait)
                self.assertIn("abc", extrait)
                self.assertEqual(extrait.startswith("…"), i in (2, 4))
                self.assertEqual(extrait.endswith("…"), i in (3, 4))
        self.assertEqual("note.txt:1: court abc [1]", r.splitlines()[0])

    def test_espaces_du_motif_et_recherche_vide(self):
        lignes = ["   blanc", "  ", "blanc  ", "simple"]
        (self.dossier / "note.txt").write_text("\n".join(lignes))
        v = self.vases()
        for motif in ("  ", "  blanc", "blanc  ", ""):
            with self.subTest(motif=motif):
                r = v.appeler("chercher", {"motif": motif})
                trouves = [ligne.split(": ", 1)[1] for ligne in r.splitlines()]
                self.assertEqual(sum(motif in l for l in lignes), len(trouves))
                self.assertTrue(all(motif in extrait for extrait in trouves))
                if not motif:
                    self.assertEqual([ligne.strip() for ligne in lignes], trouves)

    def test_motif_juste_a_la_limite_ou_trop_long(self):
        for largeur in (158, 159, 160, 161, 600):
            with self.subTest(largeur=largeur):
                motif = "É" + "ê" * (largeur - 2) + "è"
                (self.dossier / "note.txt").write_text("a" * 220 + motif + "b" * 220)
                r = self.vases().appeler("chercher", {"motif": motif})
                extrait = r.split(": ", 1)[1]
                self.assertLessEqual(len(extrait), 160)
                if largeur <= 160:
                    self.assertIn(motif, extrait)
                else:
                    self.assertIn(motif[:150], extrait)
                    self.assertTrue(extrait.endswith("…"))

    def test_le_cadrage_tient_dans_le_volume_json_initial_si_le_motif_y_tient(self):
        for ligne in ("a" * 149 + "clé [utile]" + "z" * 10,
                      "a" * 220 + "clé [utile]" + "漢" * 210,
                      "🧭" * 163 + "clé [utile]"):
            with self.subTest(fin=ligne[-15:]):
                (self.dossier / "note.txt").write_text(ligne)
                r = self.vases().appeler("chercher", {"motif": "clé"})
                extrait = r.split(": ", 1)[1]
                self.assertIn("clé [utile]", extrait)
                self.assertLessEqual(len(json.dumps(extrait)), len(json.dumps(ligne[:160])))

    def test_une_recherche_ne_conclut_pas_a_l_absence_apres_une_panne(self):
        with patch.object(Path, "read_text", side_effect=PermissionError("privé-77")):
            r = self.vases().appeler("chercher", {"motif": "fragment"})
        self.assertTrue(r.echec)
        self.assertIn("Recherche incomplète.", r)
        self.assertNotIn("aucune occurrence", r)
        self.assertNotIn("privé-77", r)

    def test_les_lignes_accessibles_restent_dans_l_ordre_meme_apres_une_panne(self):
        source = Path(tempfile.mkdtemp(prefix="golem-autre-source-"))
        (source / "source.txt").write_text("ok trois")
        (self.dossier / "a").mkdir()
        (self.dossier / "a/debut.txt").write_text("ok un")
        (self.dossier / "z.txt").write_text("ok deux")
        lire = Path.read_text

        def partiel(f, **kw):
            if f.name == "note.txt":
                raise OSError("privé-77")
            return lire(f, **kw)

        with patch.object(Path, "read_text", partiel):
            r = self.vases(coffre=source).appeler("chercher", {"motif": "ok"})
        self.assertTrue(r.echec)
        self.assertEqual(["a/debut.txt:1: ok un", "z.txt:1: ok deux", "source.txt:1: ok trois"],
                         r.splitlines()[-3:])
        self.assertNotIn("privé-77", r)

    def test_un_dossier_illisible_est_signale_sauf_si_exclu(self):
        import os
        scanner = os.scandir

        def sans_acces(dossier):
            if Path(dossier).name in (".cache", "illisible"):
                raise PermissionError("privé-77")
            return scanner(dossier)

        (self.dossier / ".cache").mkdir()
        with patch("os.scandir", sans_acces):
            self.assertFalse(self.vases().appeler("chercher", {"motif": "fragment"}).echec)
            (self.dossier / "illisible").mkdir()
            r = self.vases().appeler("chercher", {"motif": "fragment"})
        self.assertTrue(r.echec)
        self.assertIn("note.txt:2:", r)
        self.assertNotIn("privé-77", r)

    def test_chercher_respecte_le_plafond_de_lignes(self):
        for numero in range(LIMITE_RESULTATS + 5):
            (self.dossier / f"f{numero}.txt").write_text(f"motif {numero}\n", encoding="utf-8")
        resultat = self.vases().appeler("chercher", {"motif": "motif"})
        corps = resultat.split("\n… (")[0]
        self.assertLessEqual(len(corps.splitlines()), LIMITE_RESULTATS)
        self.assertIn("premières seulement", resultat)

    def test_le_plafond_de_recherche_vaut_pour_toutes_les_sources_ensemble(self):
        autre = Path(tempfile.mkdtemp(prefix="golem-autre-source-"))
        (autre / "suite.txt").write_text("orme")
        self.dossier.joinpath("notes.txt").write_text("orme\n" * LIMITE_RESULTATS)
        r = self.vases(coffre=autre).appeler("chercher", {"motif": "orme"})
        self.assertNotIn("suite.txt", r)
        self.assertEqual(LIMITE_RESULTATS, r.count(": orme"))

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

    def test_le_bac_a_sable_refuse_un_dossier_qui_en_sort(self):
        # La racine du golem est la seule aire de jeu : un `..` rend une
        # phrase, il ne s'exécute pas en silence.
        vases = self.vases()
        sortie = vases.appeler("executer", {"commande": "echo golem", "workdir": "../"})
        self.assertIn("hors du bac à sable", sortie)
        self.assertIn("n'est pas dans le projet", sortie)

    def test_le_bac_a_sable_refuse_un_chem_in_absolu(self):
        vases = self.vases()
        sortie = vases.appeler("executer", {"commande": "echo golem", "workdir": "/tmp"})
        self.assertIn("hors du bac à sable", sortie)

    def test_la_trace_dit_ce_que_le_dossier_a_vu_ecrir(self):
        # Une commande exécute dans un sous-dossier déclaré laisse sa trace
        # dans l'observation : le modèle sait ce qu'il a touché.
        (self.dossier / "sous").mkdir()
        vases = self.vases()
        premier = vases.appeler("executer", {"commande": "echo golem", "workdir": "sous"})
        deuxieme = vases.appeler(
            "executer", {"commande": "echo golem > note.txt", "workdir": "sous"}
        )
        self.assertIn("[dans le dossier de travail]", deuxieme)
        self.assertIn("note.txt", deuxieme)

    def test_sans_workdir_la_trace_ne_saffiche_pas(self):
        # Sans `workdir` déclaré, aucune trace : elle suit le geste.
        vases = self.vases()
        vases.appeler("ecrire", {"chemin": "a.txt", "contenu": "ok"})
        reponse = vases.appeler("executer", {"commande": "ls"})
        self.assertNotIn("dans le dossier de travail", reponse)


    def test_executer_rend_le_timeout_comme_un_reponse(self):
        resultat = self.vases(timeout=1).appeler(
            "executer", {"commande": "sleep 5"}
        )
        self.assertIn("timeout après 1 s", resultat)

    def test_le_delai_et_les_tours_prennent_les_valeurs_du_depot_officiel(self):
        self.assertEqual(DELAI_PAR_DEFAUT, 180)
        self.assertEqual(TOURS_ENFANT_PAR_DEFAUT, 6)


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
