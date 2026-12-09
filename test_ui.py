#!/usr/bin/env python3
"""Les tests de l'écran de conversation (ui.py).

La plus grande partie teste ce qui est pur et importe sans Textual : les
étiquettes en langage courant, l'analyse du journal, le rapport. Un test
piloté (run_test) vérifie la conversation complète quand Textual est là.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from runtime import BoucleAgent, ModeleSimule
from ui import (
    TEXTUAL,
    analyser_journal,
    etiquette_outil,
    texte_rapport,
)


class TestLangageCourant(unittest.TestCase):
    """L'écran ne montre que des mots du quotidien."""

    def test_les_cinq_vases_sont_dits_en_lang_courant(self):
        self.assertEqual(etiquette_outil("lire"), "lecture")
        self.assertEqual(etiquette_outil("ecrire"), "écriture")
        self.assertEqual(etiquette_outil("chercher"), "recherche")
        self.assertEqual(etiquette_outil("executer"), "exécution")
        self.assertEqual(etiquette_outil("deleguer"), "délégation")

    def test_un_vase_inconnu_garde_son_nom(self):
        self.assertEqual(etiquette_outil("voler"), "voler")


class TestAnalyseDuJournal(unittest.TestCase):
    """Les lignes du journal de la boucle deviennent des cartes d'écran."""

    def test_une_ligne_inconnue_n_est_pas_une_carte(self):
        self.assertIsNone(analyser_journal("ligne sans marqueur"))

    def test_la_reflexion_est_reconnue(self):
        carte = analyser_journal("[tour 1] prière au modèle")
        self.assertEqual(carte["type"], "reflexion")
        self.assertEqual(carte["tour"], 1)

    def test_un_appel_do_utilise_le_langage_courant(self):
        carte = analyser_journal("[tour 2] outil ecrire → écrit 107 octets")
        self.assertEqual(carte["type"], "outil")
        self.assertEqual(carte["vase"], "écriture")
        self.assertIn("écrit 107 octets", carte["resultat"])

    def test_le_debordement_absorbe_devient_une_note_discrete(self):
        carte = analyser_journal("[tour 3] débordement absorbé : vessel élargi")
        self.assertEqual(carte["type"], "note")


class TestRapport(unittest.TestCase):
    def test_le_rapport_donner_la_reponse(self):
        rapport = type("R", (), {"termine": True, "reponse": "bonjour",
                                 "tours": 1, "echec": None,
                                 "debordement": False})()
        self.assertEqual(texte_rapport(rapport), "bonjour")

    def test_le_rapport_dun_echec_est_en_clair(self):
        rapport = type("R", (), {"termine": False, "reponse": None,
                                 "tours": 3, "echec": "panne",
                                 "debordement": True})()
        texte = texte_rapport(rapport)
        self.assertIn("panne", texte)
        self.assertIn("relance", texte)


@unittest.skipUnless(TEXTUAL, "Textual absent : l'écran n'est pas testé")
class TestConversationPilot(unittest.IsolatedAsyncioTestCase):
    """La conversation réelle, pilotée : envoyer, voir la réponse, persister."""

    async def test_discuter_affiche_la_reponse_puis_persiste(self):
        from golem import HarnaisKabbalistique, Inscription  # via golem.py
        from runtime import EtatAgent
        from outils import construire_vases
        from ui import GolemConversation

        dossier = Path(tempfile.mkdtemp(prefix="golem-ui-"))
        harnais = HarnaisKabbalistique(
            Inscription(portee="test", permissions=["lire", "ecrire"],
                        duree="le test", proprietaire="test"),
        )
        simule = ModeleSimule(["FIN: bonjour, je suis le golem."])
        boucle = BoucleAgent(
            harnais,
            simule,
            construire_vases(dossier,
            lambda: simule),
            journal=lambda ligne: None,
        )
        app = GolemConversation(boucle, harnais,
                                dossier / "etat.json", "simulé")
        async with app.run_test() as pilot:
            app.query_one("#saisie").load_text("Bonjour ?")
            await pilot.pause()
            app.action_envoyer()
            await pilot.pause()
            await pilot.wait_for_scheduled_animations()
            # Le tour est fini : la réponse est dans le salon.
            for _ in range(20):
                await pilot.pause()
                if "bonjour, je suis" in self._salon(app):
                    break
            self.assertIn("bonjour, je suis", self._salon(app))
            self.assertTrue((dossier / "etat.json").exists())

    @staticmethod
    def _texte(app, selector):
        return app.query_one(selector).render()

    @staticmethod
    def _salon(app):
        lignes = []
        for ligne in app.query_one("#salon").lines:
            lignes.append(ligne.text)
        return "\n".join(lignes)


if __name__ == "__main__":
    unittest.main()
