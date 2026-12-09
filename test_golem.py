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
import tempfile
import unittest
from pathlib import Path

from golem import (
    CONSTITUTION_PAR_DEFAUT,
    INDEX_MEMOIRE,
    LIVRE_ENTETE,
    installer,
)
from noyau import Inscription


def _lire(chemin: Path) -> str:
    return chemin.read_text(encoding="utf-8")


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
        self.assertEqual(constitution["proprietaire"], "alice")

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
        for etage in ("nefesh", "ruach", "neshamah", "chayah", "yechidah"):
            self.assertIn(etage, index, f"l'étage {etage} manque dans l'index")
        self.assertEqual(index, INDEX_MEMOIRE)

    def teste_livre_de_remembrance_semence(self):
        installer(self.dossier)
        livre = _lire(self.dossier / "livre.md")
        self.assertEqual(livre, LIVRE_ENTETE)
        self.assertIn("sefer zekhirah", livre)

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


if __name__ == "__main__":
    unittest.main()
