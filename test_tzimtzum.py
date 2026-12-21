"""Tests du niveau 1 : la place réservée avant la rupture."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from noyau import HarnaisKabbalistique, Inscription
from runtime import BoucleAgent, ModeleSimule, construire_outils_defaut
from tzimtzum import Retrait, taille


def _msg(role: str, contenu: str) -> dict:
    return {"role": role, "content": contenu}


class TestRetrait(unittest.TestCase):
    def test_la_reserve_est_structurelle(self):
        r = Retrait(seuil=1000, reserve_ratio=0.2)
        self.assertEqual(r.limite_utilisable, 800)
        self.assertFalse(r.doit_retirer([_msg("user", "x" * 799)]))
        self.assertTrue(r.doit_retirer([_msg("user", "x" * 800)]))

    def test_sous_la_limite_rien_ne_change(self):
        r = Retrait(seuil=1000)
        messages = [_msg("user", "petit")]
        resultat = r.retirer(messages)
        self.assertEqual(resultat.jetes, 0)
        self.assertEqual(resultat.messages, messages)

    def test_au_dessus_il_jette_les_plus_anciens(self):
        r = Retrait(seuil=100, reserve_ratio=0.2, garder=2)
        messages = [_msg("system", "S" * 10)] + [
            _msg("user", f"ancien-{i}-" + "x" * 20) for i in range(6)
        ]
        resultat = r.retirer(messages)
        self.assertGreater(resultat.jetes, 0)
        self.assertEqual(resultat.messages[0]["role"], "system")
        self.assertEqual(resultat.messages[-1]["content"], messages[-1]["content"])
        self.assertLess(resultat.pression_apres, resultat.pression_avant)
        self.assertLess(taille(resultat.messages), 80 + 10)

    def test_un_seul_message_trop_gros_reste_seul(self):
        r = Retrait(seuil=100)
        resultat = r.retirer([_msg("user", "x" * 500)])
        self.assertEqual(len(resultat.messages), 1)

    def test_parametres_invalides(self):
        with self.assertRaises(ValueError):
            Retrait(seuil=0)
        with self.assertRaises(ValueError):
            Retrait(reserve_ratio=1)
        with self.assertRaises(ValueError):
            Retrait(garder=0)


class TestRetraitDansLaBoucle(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())
        self.outils = construire_outils_defaut(self.dossier)

    def _harnais(self) -> HarnaisKabbalistique:
        return HarnaisKabbalistique(
            Inscription("exécuter la tâche", ["lire"], proprietaire="alice"),
            source="la Torah",
        )

    def test_le_retrait_jette_avant_la_rupture(self):
        modele = ModeleSimule(["FIN: ok"])
        boucle = BoucleAgent(
            self._harnais(), modele, self.outils, seuil_debordement=100,
            journal=None, retrait=True,
        )
        boucle._fil = [_msg("user", "ancien-" + "x" * 50) for _ in range(4)]
        rapport = boucle.tourner("FIN")
        self.assertTrue(rapport.termine)
        envoyes = modele.prieres[-1]
        self.assertEqual(envoyes[0]["role"], "system")
        self.assertEqual(envoyes[-1]["content"], "FIN")
        self.assertEqual(len(envoyes), 2)  # système + 1 récent : le système seul dépasse la limite

    def test_le_temoins_sans_retrait_garde_tout(self):
        modele = ModeleSimule(["FIN: ok"])
        boucle = BoucleAgent(
            self._harnais(), modele, self.outils, seuil_debordement=100,
            journal=None, retrait=False,
        )
        boucle._fil = [_msg("user", "ancien-" + "x" * 50) for _ in range(4)]
        boucle.tourner("FIN")
        self.assertEqual(len(modele.prieres[-1]), 6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
