#!/usr/bin/env python3
"""Tests du geste d'installation de Golem : le plug and play.

Quand un client installe Golem, l'installation pose son dossier dédié
(`data/`) avec toute la configuration par défaut, dictée par le système
kabbalistique : la constitution (le Nom sur le front), la mémoire à cinq
étages (son dossier et son index), le livre de remembrance. Plug and play,
prêt à vivre, et jamais écrasé par une seconde installation.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from golem import (
    CONSTITUTION_PAR_DEFAUT,
    INDEX_MEMOIRE,
    LIVRE_ENTETE,
    _discuter,
    _ouvrir_conversation,
    _inventaire,
    installer,
)
from noyau import HarnaisKabbalistique, Inscription
from runtime import BoucleAgent, ModeleSimule, construire_outils_defaut


def _lire(chemin: Path) -> str:
    return chemin.read_text(encoding="utf-8")


class TestChat(unittest.TestCase):
    """L'expérience d'usage (le sixième point de la barre V1) : discuter avec
    le golem. Un message par tour de la boucle, l'état persisté entre les
    messages, `quit` pour sortir."""

    def test_sans_textual_le_dialogue_simple_reste_disponible(self):
        import ui

        with mock.patch.object(ui, "TEXTUAL", False), mock.patch(
            "golem._discuter", return_value=0
        ) as discuter:
            boucle, harnais, chemin = object(), object(), Path("etat.json")
            self.assertEqual(_ouvrir_conversation(boucle, harnais, chemin, "m"), 0)
            discuter.assert_called_once_with(boucle, harnais, chemin, sur_update=None)

    def test_le_chat_discute_puis_persiste_l_etat(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin_etat = Path(dossier) / "etat.json"
            harnais = HarnaisKabbalistique(
                Inscription(portee="un test", permissions=["lire", "ecrire"]),
                source="la Torah",
            )
            harnais.demarrer()
            boucle = BoucleAgent(
                harnais,
                ModeleSimule(["FIN: bonjour, je suis le golem."]),
                construire_outils_defaut(Path(dossier)),
            )
            with mock.patch("builtins.input", side_effect=["Dis bonjour.", "quit"]), \
                    mock.patch("ui.TEXTUAL", False):
                code = _ouvrir_conversation(boucle, harnais, chemin_etat, "simulé")
            self.assertEqual(code, 0)
            self.assertTrue(chemin_etat.exists())
            etat = json.loads(chemin_etat.read_text(encoding="utf-8"))
            self.assertIn("ame", etat)

    def test_le_chat_sort_sur_un_fin_de_flux(self):
        """Un EOFError (Ctrl-D) sort proprement au lieu de tuer le programme."""
        with tempfile.TemporaryDirectory() as dossier:
            harnais = HarnaisKabbalistique(
                Inscription(portee="un test", permissions=["lire", "ecrire"]),
            )
            boucle = BoucleAgent(harnais, ModeleSimule(["FIN: clos."]),
                                 construire_outils_defaut(Path(dossier)))
            with mock.patch("builtins.input", side_effect=EOFError):
                self.assertEqual(_discuter(boucle, harnais,
                                           Path(dossier) / "etat.json"), 0)


class TestInstallation(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp(prefix="golem-install-"))

    # --- Le dossier dédié est complet et prêt à vivre -------------------

    def teste_pose_le_dossier_complet(self):
        installer(self.dossier)
        self.assertTrue((self.dossier / "constitution.json").is_file(),
                        "la constitution (Nom sur le front) manque")
        self.assertTrue((self.dossier / "memoire").is_dir(),
                        "le dossier mémoire manque")
        self.assertTrue((self.dossier / "memoire" / "MEMORY.md").is_file(),
                        "l'index de la mémoire manque")
        self.assertTrue((self.dossier / "livre.md").is_file(),
                        "le livre de remembrance manque")

    def teste_constitution_par_defaut_est_valide(self):
        installer(self.dossier)
        constitution = json.loads(
            _lire(self.dossier / "constitution.json"))
        self.assertEqual(constitution, CONSTITUTION_PAR_DEFAUT)
        self.assertEqual(constitution["permissions"], ["lire", "ecrire"])
        self.assertTrue(constitution["proprietaire"])

    def teste_respecte_une_constitution_fournie(self):
        inscription = Inscription(
            portee="ma portée à moi",
            permissions=["lire"],
            duree="cet essai",
            proprietaire="Clara",
        )
        installer(self.dossier, inscription)
        constitution = json.loads(
            _lire(self.dossier / "constitution.json"))
        self.assertEqual(constitution["portee"], "ma portée à moi")
        self.assertEqual(constitution["permissions"], ["lire"])
        self.assertEqual(constitution["duree"], "cet essai")
        self.assertEqual(constitution["proprietaire"], "Clara")

    # --- La mémoire et le livre portent la Kabbale ----------------------

    def teste_index_memoire_cite_les_cinq_etages(self):
        installer(self.dossier)
        index = _lire(self.dossier / "memoire" / "MEMORY.md")
        for etage in ("faits", "caractère", "compréhension", "identité", "essentiel"):
            self.assertIn(etage, index, f"l'étage {etage} manque dans l'index")
        self.assertEqual(index, INDEX_MEMOIRE)

    def teste_livre_de_remembrance_semence(self):
        installer(self.dossier)
        livre = _lire(self.dossier / "livre.md")
        self.assertEqual(livre, LIVRE_ENTETE)
        self.assertIn("Journal de mémoire", livre)

    # --- Idempotence : on n'écrase jamais une donnée existante ----------

    def teste_seconde_installation_n_ecrase_pas(self):
        installer(self.dossier)
        (self.dossier / "livre.md").write_text("# mon livre à moi\n",
                                               encoding="utf-8")
        (self.dossier / "memoire" / "MEMORY.md").write_text("# mon index\n",
                                                            encoding="utf-8")
        installer(self.dossier)  # seconde installation
        self.assertEqual(_lire(self.dossier / "livre.md"), "# mon livre à moi\n")
        self.assertEqual(_lire(self.dossier / "memoire" / "MEMORY.md"),
                         "# mon index\n")

    def teste_installation_sur_dossier_existant_sans_erreur(self):
        installer(self.dossier)
        installer(self.dossier)  # rejoue sur le dossier déjà posé
        self.assertTrue((self.dossier / "constitution.json").is_file())

    # --- Le dossier est privé : hors du dépôt public ---------------------

    def teste_le_dossier_est_reconnaissable_comme_espace_de_donnees(self):
        # Le geste d'installation crée bien le dossier et le rend lisible ;
        # c'est à .gitignore de l'écarter du dépôt public (voir README).
        dossier = installer(self.dossier)
        self.assertEqual(dossier, self.dossier)
        self.assertTrue(dossier.is_dir())


class TestMiseAJour(unittest.TestCase):
    """La mise à jour d'une installation : le code se met à jour, les données restent.

    Même posture qu'Hermès Agent : le code vient du dépôt, les données vivent à
    côté et ne sont jamais dans le dépôt. La mise à jour fait l'inventaire des
    données avant et après : si un fichier a disparu, elle le dit et rend 1.
    """

    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp(prefix="golem-maj-"))
        self.code = self.dossier / "golem"
        shutil.copytree(Path(__file__).resolve().parent, self.code,
                        ignore=shutil.ignore_patterns(".git", "data", "__pycache__"))
        self.donnees = self.code / "data"
        self.donnees.mkdir()
        (self.donnees / "etat.json").write_text('{"etre": "NEFESH"}', encoding="utf-8")
        (self.donnees / "livre.md").write_text("# livre\nun souvenir\n", encoding="utf-8")

    def test_la_mise_a_jour_garde_les_donnees(self):
        import io
        import os
        import tarfile

        archive = self.dossier / "source-public.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            for nom in ("golem.py", "ui.py"):
                contenu = (self.code / nom).read_bytes()
                info = tarfile.TarInfo(f"golem-harness-main/{nom}")
                info.size = len(contenu)
                tar.addfile(info, io.BytesIO(contenu))

        env = dict(os.environ, GOLEM_ARCHIVE_URL=str(archive))
        resultat = subprocess.run(
            ["python3", "golem.py", "--update", "--dossier", str(self.donnees)],
            cwd=self.code, capture_output=True, text=True, timeout=90, env=env)
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertIn("données gardées à 100 %", resultat.stdout)
        self.assertIn("fichiers de code mis à jour depuis le dépôt public", resultat.stdout)
        self.assertTrue((self.donnees / "etat.json").is_file())
        self.assertIn("un souvenir",
                      (self.donnees / "livre.md").read_text(encoding="utf-8"))

    def test_l_inventaire_des_donnees_compte_chaque_fichier(self):
        inventaire = _inventaire(self.donnees)
        self.assertEqual(sorted(inventaire), ["etat.json", "livre.md"])
        self.assertGreater(inventaire["etat.json"], 0)


if __name__ == "__main__":
    unittest.main()
