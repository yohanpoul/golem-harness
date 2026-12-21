"""Tests du niveau 1 : la place réservée avant la rupture."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from noyau import HarnaisKabbalistique, Inscription
from runtime import BoucleAgent, ModeleSimule, construire_outils_defaut
from tzimtzum import Retrait, resumer, taille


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

    def test_les_jetes_sont_identifies(self):
        r = Retrait(seuil=100, garder=2).retirer(
            [_msg("user", "ancien-" + "x" * 90), _msg("assistant", "ok"),
             _msg("user", "récent"), _msg("assistant", "ok")])
        self.assertEqual([m["content"][:6] for m in r.jetes_messages], ["ancien", "ok"])

    def test_resumer_demande_fidelite(self):
        vus = []
        texte = resumer([_msg("user", "Valeur A = X1.")],
                        lambda ms: vus.append(ms) or "Valeur A = X1.")
        self.assertEqual(texte, "Valeur A = X1.")
        self.assertIn("fidèlement", vus[0][0]["content"])
        self.assertIn("Valeur A = X1.", vus[0][1]["content"])


class TestRetraitDansLaBoucle(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())
        self.outils = construire_outils_defaut(self.dossier)

    def _harnais(self) -> HarnaisKabbalistique:
        return HarnaisKabbalistique(
            Inscription("exécuter la tâche", ["lire"], proprietaire="alice"),
            source="la Torah",
        )

    def test_refus_si_la_constitution_seule_depasse_le_budget(self):
        modele = ModeleSimule(["FIN: ok"])
        boucle = BoucleAgent(
            self._harnais(), modele, self.outils, seuil_debordement=100,
            journal=None, retrait=True,
        )
        boucle._fil = [_msg("user", "ancien-" + "x" * 50) for _ in range(4)]
        rapport = boucle.tourner("FIN")
        self.assertFalse(rapport.termine)
        self.assertIn("budget", rapport.echec)
        self.assertEqual(modele.prieres, [])

    def test_reconstruction_et_tache_protegee(self):
        from unittest.mock import Mock
        modele = ModeleSimule(['OUTIL: lire {"chemin": "absent"}', "FIN: ok"])
        modele.reconstruire_contexte = Mock()
        b = BoucleAgent(self._harnais(), modele, self.outils, seuil_debordement=2000,
                        journal=None, retrait=True)
        b._fil = [_msg("user", "X"*2000), _msg("assistant", "obsolète"),
                  _msg("user", "utile"), _msg("assistant", "ok")]
        b.tourner("consigne")
        modele.reconstruire_contexte.assert_called_once()
        self.assertEqual(len(modele.prieres), 2)
        for messages in modele.prieres:
            self.assertIn("consigne", str(messages))
            self.assertIn("utile", str(messages))
            self.assertNotIn("obsolète", str(messages))

    def test_session_cli_repart_sur_le_contexte_retenu(self):
        from runtime import ModeleCLI
        from unittest.mock import Mock
        cli = ModeleCLI(["agy"], model="test")
        cli._proc = Mock()
        ancien = cli._proc
        cli._tours_session = 2
        messages = [_msg("system", "instructions"), _msg("user", "récent"),
                    _msg("user", "question")]
        self.assertEqual(cli._message_pour_session(messages), "question")
        cli.reconstruire_contexte()
        ancien.stdin.close.assert_called_once()
        self.assertIsNone(cli._proc)
        self.assertIn("récent", cli._message_pour_session(messages))

    def test_par_defaut_aucune_perte_et_reference_personnalisee(self):
        h = HarnaisKabbalistique(Inscription("tâche", ["lire"]), source="manuel interne")
        modele = ModeleSimule(["FIN: ok"])
        b = BoucleAgent(h, modele, self.outils, seuil_debordement=100, journal=None)
        b._fil = [_msg("user", "à garder")]
        b.tourner("question")
        self.assertIn("manuel interne", modele.prieres[0][0]["content"])
        self.assertEqual(modele.prieres[0][1]["content"], "à garder")

    def test_le_temoin_sans_retrait_garde_tout(self):
        modele = ModeleSimule(["FIN: ok"])
        boucle = BoucleAgent(
            self._harnais(), modele, self.outils, seuil_debordement=100,
            journal=None, retrait=False,
        )
        boucle._fil = [_msg("user", "ancien-" + "x" * 50) for _ in range(4)]
        boucle.tourner("FIN")
        self.assertEqual(len(modele.prieres[-1]), 6)

    def test_resume_insere_apres_jet(self):
        modele = ModeleSimule(["Valeur A = X1.", "FIN: ok"])
        b = BoucleAgent(self._harnais(), modele, self.outils,
                        seuil_debordement=2000, journal=None,
                        retrait=True, resume=True)
        b._fil = [_msg("user", "Valeur A = X1.\n" + "bruit " * 330),
                  _msg("assistant", "Noté."), _msg("user", "utile"),
                  _msg("assistant", "ok")]
        b.tourner("consigne")
        self.assertEqual(len(modele.prieres), 2)
        self.assertIn("Résumé des échanges précédents : Valeur A = X1.",
                      str(modele.prieres[1]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
