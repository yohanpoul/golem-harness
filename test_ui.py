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
    PALETTES,
    TEXTUAL,
    analyser_journal,
    calculer_pourcentage_contexte,
    construire_carte_outils,
    construire_jauge_contexte,
    est_commande_update,
    etiquette_outil,
    formater_ligne_action,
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
        carte = analyser_journal("[tour 1] demande au modèle")
        self.assertEqual(carte["type"], "reflexion")
        self.assertEqual(carte["tour"], 1)

    def test_un_appel_do_utilise_le_langage_courant(self):
        carte = analyser_journal("[tour 2] outil ecrire : écrit 107 octets")
        self.assertEqual(carte["type"], "outil")
        self.assertEqual(carte["vase"], "écriture")
        self.assertIn("écrit 107 octets", carte["resultat"])

    def test_le_debordement_absorbe_devient_une_note_discrete(self):
        carte = analyser_journal("[tour 3] contexte étendu : place trouvée")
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


class TestInterfaceVersion4(unittest.TestCase):
    """Vérifie la jauge de contexte, la carte d'outils groupée et l'absence de régression."""

    def test_jauge_contexte_bornee(self):
        fausse_boucle = type("B", (), {
            "seuil_debordement": 1000,
            "_observations": ["x" * 300],
            "prompt_constitution": lambda self: "y" * 200,
        })()
        self.assertEqual(calculer_pourcentage_contexte(fausse_boucle), 50)
        jauge = construire_jauge_contexte(50, PALETTES["sombre"], largeur=10)
        self.assertIn("contexte 50%", jauge)
        self.assertIn("█", jauge)
        self.assertIn("░", jauge)

    def test_carte_outils_groupee_et_diff(self):
        palette = PALETTES["sombre"]
        ligne = formater_ligne_action("écriture", "ui.py\n- ancien\n+ nouveau", palette)
        self.assertIn("écriture", ligne)
        self.assertIn(palette["ok"], ligne)
        self.assertIn(palette["err"], ligne)
        panneau = construire_carte_outils(
            [
                {"vase": "lecture", "resultat": "ui.py (338 lignes)"},
                {"vase": "écriture", "resultat": "ui.py\n- ancien\n+ nouveau"},
            ],
            1.4,
            palette,
        )
        self.assertIn("2 actions exécutées", str(panneau.title))
        self.assertIn("1.4s", str(panneau.title))

    def test_worker_parametre_exclusive_sans_coquille(self):
        source = (Path(__file__).parent / "ui.py").read_text(encoding="utf-8")
        self.assertNotIn("exclusivee", source)
        self.assertNotIn("run_worker(self._tourner(", source)
        self.assertIn("functools.partial(self._tourner,", source)
        self.assertIn("exclusive=True", source)


class TestMiseAJourPlugAndPlay(unittest.TestCase):
    """Teste la détection de `golem update` et la mise à jour par archive sans `.git`."""

    def test_detection_commande_update(self):
        for ok in ("golem update", "Golem   Update", "/update", "  /UPDATE ", "golem --update"):
            self.assertTrue(est_commande_update(ok), ok)
        for non in ("bonjour", "explique golem update", "update moi ça", ""):
            self.assertFalse(est_commande_update(non), non)

    def test_mise_a_jour_sans_git_par_archive_preserve_data(self):
        import io
        import tarfile
        from golem import Inscription, executer_mise_a_jour

        racine = Path(tempfile.mkdtemp(prefix="golem-client-"))
        data = racine / "data"
        (data / "memoire").mkdir(parents=True)
        (racine / "ui.py").write_text('VERSION = "ANCIEN"\n', encoding="utf-8")
        (racine / "golem.py").write_text('# ancien\n', encoding="utf-8")
        (data / "etat.json").write_text('{"ame": "NEFESH"}', encoding="utf-8")
        (data / "memoire" / "MEMORY.md").write_text("souvenir privé précieux\n", encoding="utf-8")

        archive = Path(tempfile.mkdtemp(prefix="golem-arch-")) / "main.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            for nom, contenu in [
                ("golem-harness-main/ui.py", b'VERSION = "NOUVEAU"\n'),
                ("golem-harness-main/golem.py", b"# nouveau\n"),
            ]:
                info = tarfile.TarInfo(nom)
                info.size = len(contenu)
                tar.addfile(info, io.BytesIO(contenu))

        ok, msg = executer_mise_a_jour(
            data,
            Inscription(portee="test", permissions=["lire"], duree="test", proprietaire="client"),
            racine=racine,
            archive_url=str(archive),
        )
        self.assertTrue(ok, msg)
        self.assertIn("NOUVEAU", (racine / "ui.py").read_text(encoding="utf-8"))
        self.assertEqual((data / "etat.json").read_text(encoding="utf-8"), '{"ame": "NEFESH"}')
        self.assertEqual(
            (data / "memoire" / "MEMORY.md").read_text(encoding="utf-8"),
            "souvenir privé précieux\n",
        )

    def test_archive_traversee_de_chemin_refusee(self):
        import io
        import tarfile
        from golem import Inscription, executer_mise_a_jour

        racine = Path(tempfile.mkdtemp(prefix="golem-sec-"))
        data = racine / "data"
        data.mkdir()
        archive = Path(tempfile.mkdtemp(prefix="golem-bad-")) / "bad.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            info = tarfile.TarInfo("../echappe.py")
            info.size = 4
            tar.addfile(info, io.BytesIO(b"nope"))

        ok, msg = executer_mise_a_jour(
            data,
            Inscription(portee="test", permissions=["lire"], duree="test", proprietaire="client"),
            racine=racine,
            archive_url=str(archive),
        )
        self.assertFalse(ok)
        self.assertIn("interdit", msg)


@unittest.skipUnless(TEXTUAL, "Textual absent : l'écran n'est pas testé")
class TestConversationPilot(unittest.IsolatedAsyncioTestCase):
    """La conversation réelle, pilotée : envoyer, voir la carte d'outils, la réponse et le thème."""

    async def test_discuter_affiche_la_reponse_puis_persiste(self):
        from golem import HarnaisKabbalistique, Inscription  # via golem.py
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
            construire_vases(dossier, lambda: simule),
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
            for _ in range(20):
                await pilot.pause()
                if "bonjour, je suis" in self._salon(app):
                    break
            salon = self._salon(app)
            self.assertIn("❯ Bonjour ?", salon)
            self.assertIn("● bonjour, je suis", salon)
            self.assertTrue((dossier / "etat.json").exists())

    async def test_outils_groupes_et_bascule_theme(self):
        from golem import HarnaisKabbalistique, Inscription
        from outils import construire_vases
        from ui import GolemConversation

        dossier = Path(tempfile.mkdtemp(prefix="golem-ui-v4-"))
        harnais = HarnaisKabbalistique(
            Inscription(portee="test", permissions=["lire", "ecrire"],
                        duree="le test", proprietaire="test"),
        )
        simule = ModeleSimule([
            'OUTIL: ecrire {"chemin": "note.txt", "contenu": "bonjour"}',
            "FIN: Le fichier note.txt est créé.",
        ])
        boucle = BoucleAgent(
            harnais,
            simule,
            construire_vases(dossier, lambda: simule),
            journal=lambda ligne: None,
        )
        app = GolemConversation(boucle, harnais,
                                dossier / "etat.json", "gemini-4-neon-high")
        boucle._journal = app._journal
        async with app.run_test(size=(120, 36)) as pilot:
            app.query_one("#saisie").load_text("Crée note.txt")
            await pilot.pause()
            app.action_envoyer()
            await pilot.pause()
            for _ in range(20):
                await pilot.pause()
                if "Le fichier note.txt est créé." in self._salon(app):
                    break
            salon = self._salon(app)
            self.assertIn("❯ Crée note.txt", salon)
            self.assertIn("1 action exécutée", salon)
            self.assertIn("écriture", salon)
            self.assertIn("● Le fichier note.txt est créé.", salon)
            # Bascule thème clair puis sombre
            app.action_theme()
            await pilot.pause()
            self.assertTrue(app.screen.has_class("theme-clair"))
            app.action_theme()
            await pilot.pause()
            self.assertFalse(app.screen.has_class("theme-clair"))

    async def test_vrai_thread_worker_ne_plante_pas(self):
        import functools
        from golem import HarnaisKabbalistique, Inscription
        from outils import construire_vases
        from ui import GolemConversation

        dossier = Path(tempfile.mkdtemp(prefix="golem-ui-thr-"))
        harnais = HarnaisKabbalistique(
            Inscription(portee="test", permissions=["lire"],
                        duree="le test", proprietaire="test"),
        )
        simule = ModeleSimule(["FIN: réponse depuis le thread."])
        boucle = BoucleAgent(
            harnais, simule, construire_vases(dossier, lambda: simule),
            journal=lambda ligne: None,
        )
        app = GolemConversation(boucle, harnais, dossier / "etat.json", "simulé")
        async with app.run_test(size=(100, 30)) as pilot:
            app._occupe = True
            worker = app.run_worker(
                functools.partial(app._tourner, "Test thread"),
                thread=True,
                exclusive=True,
            )
            await worker.wait()
            await pilot.pause(0.1)
            self.assertIn("● réponse depuis le thread.", self._salon(app))
            self.assertFalse(app._occupe)

    async def test_golem_update_dans_la_conversation_sans_appeler_ia(self):
        from golem import HarnaisKabbalistique, Inscription
        from outils import construire_vases
        from ui import GolemConversation

        dossier = Path(tempfile.mkdtemp(prefix="golem-ui-upd-"))
        harnais = HarnaisKabbalistique(
            Inscription(portee="test", permissions=["lire"],
                        duree="le test", proprietaire="test"),
        )
        # ModeleSimule vide : s'il était appelé, il planterait !
        simule = ModeleSimule([])
        boucle = BoucleAgent(
            harnais, simule, construire_vases(dossier, lambda: simule),
            journal=lambda ligne: None,
        )
        appels = []

        def fausse_maj():
            appels.append(True)
            return True, "2 fichiers de code mis à jour ; données gardées à 100 %"

        app = GolemConversation(
            boucle, harnais, dossier / "etat.json", "simulé", sur_update=fausse_maj
        )
        async with app.run_test(size=(110, 32)) as pilot:
            app.query_one("#saisie").load_text("golem update")
            await pilot.pause()
            app.action_envoyer()
            await pilot.pause(0.1)
            salon = self._salon(app)
            self.assertEqual(len(appels), 1)
            self.assertIn("Mise à jour réussie", salon)
            self.assertTrue(app._relancer_apres_sortie)
            self.assertTrue((dossier / "etat.json").exists())

    async def test_streaming_direct_masque_outil_et_affiche_fin(self):
        from golem import HarnaisKabbalistique, Inscription
        from outils import construire_vases
        from ui import GolemConversation

        dossier = Path(tempfile.mkdtemp(prefix="golem-ui-stream-"))
        harnais = HarnaisKabbalistique(
            Inscription(portee="test", permissions=["lire"],
                        duree="le test", proprietaire="test"),
        )
        simule = ModeleSimule(["FIN: ok"])
        boucle = BoucleAgent(
            harnais, simule, construire_vases(dossier, lambda: simule),
            journal=lambda ligne: None,
        )
        app = GolemConversation(boucle, harnais, dossier / "etat.json", "simulé")
        async with app.run_test(size=(100, 30)) as pilot:
            # Un appel OUTIL: ne doit pas s'afficher en flux brut
            app._afficher_delta('OUTIL: lire {"chemin": "a.txt"}')
            await pilot.pause()
            self.assertEqual(app.query_one("#flux-direct").styles.display, "none")

            # Un flux FIN: s'affiche sans le préfixe FIN:
            app._tampon_flux = ""
            app._afficher_delta("FIN: Bonjour ")
            app._afficher_delta("Yohan")
            await pilot.pause()
            flux = app.query_one("#flux-direct")
            self.assertEqual(flux.styles.display, "block")
            self.assertIn("Bonjour Yohan", str(flux.render()))
            self.assertNotIn("FIN:", str(flux.render()))

            app._masquer_flux()
            await pilot.pause()
            self.assertEqual(flux.styles.display, "none")

    async def test_une_selection_est_copiable(self):
        """11/12/2026 : la souris peut sélectionner ; le relâchement et
        Ctrl+C copient. C'était le défaut qui obligeait à redemander la
        phrase de chaque course par écrit."""
        from golem import HarnaisKabbalistique, Inscription
        from outils import construire_vases
        from ui import GolemConversation

        dossier = Path(tempfile.mkdtemp(prefix="golem-ui-selection-"))
        harnais = HarnaisKabbalistique(
            Inscription(portee="test", permissions=["lire"],
                        duree="le test", proprietaire="test"),
        )
        simule = ModeleSimule(["FIN: phrase à recopier"])
        boucle = BoucleAgent(
            harnais, simule, construire_vases(dossier, lambda: simule),
            journal=lambda ligne: None,
        )
        app = GolemConversation(boucle, harnais, dossier / "etat.json", "simulé")
        self.assertTrue(app.ALLOW_SELECT)
        self.assertIn("copier", [b.action for b in app.BINDINGS])
        self.assertTrue(callable(app.on_mouse_up))
        async with app.run_test(size=(100, 30)) as pilot:
            # Sans sélection, rien n’est annoncé.
            self.assertIsNone(app._copier_la_selection())
            # Ctrl+C sans sélection copie la dernière réponse.
            app._derniere_reponse = "une phrase à conserver"
            app.action_copier()
            await pilot.pause()
            notes = "\n".join(str(e.get("texte", ""))
                                for e in app._historique_salon)
            self.assertIn("copiée", notes)

        self.assertTrue(hasattr(GolemConversation, "_copier_la_selection"))

    async def test_commandes_slash_hermes_dans_conversation(self):
        from golem import HarnaisKabbalistique, Inscription
        from outils import construire_vases
        from ui import GolemConversation

        dossier = Path(tempfile.mkdtemp(prefix="golem-ui-slash-"))
        harnais = HarnaisKabbalistique(
            Inscription(portee="test", permissions=["lire", "ecrire"],
                        duree="le test", proprietaire="test"),
        )
        simule = ModeleSimule(["FIN: Première réponse.", "FIN: Réponse relancée."])
        boucle = BoucleAgent(
            harnais, simule, construire_vases(dossier, lambda: simule),
            journal=lambda ligne: None,
        )
        boucle._observations = ["o1", "o2", "o3", "o4", "o5"]
        app = GolemConversation(
            boucle, harnais, dossier / "etat.json", "gemini-4-neon-high",
            fournisseur_id="antigravity-cli",
        )
        async with app.run_test(size=(110, 34)) as pilot:
            # 1. /help, /status, /tools, /memory, /context, /compress
            for cmd in ("/help", "/status", "/tools", "/memory", "/context", "/compress", "/timestamps"):
                app.query_one("#saisie").load_text(cmd)
                await pilot.pause()
                app.action_envoyer()
                await pilot.pause()

            salon = self._salon(app)
            self.assertIn("Commandes disponibles", salon)
            self.assertIn("État de Golem", salon)
            self.assertIn("Outils actifs de Golem", salon)
            self.assertIn("Mémoire enregistrée", salon)
            self.assertEqual(len(boucle._observations), 3)
            self.assertTrue(app._horodatage)

            # 2. Message réel + /history + /save + /retry + /undo
            app.query_one("#saisie").load_text("Salut !")
            await pilot.pause()
            app.action_envoyer()
            await pilot.pause(0.1)
            self.assertIn("Première réponse.", self._salon(app))

            app.query_one("#saisie").load_text("/save conv.md")
            await pilot.pause()
            app.action_envoyer()
            await pilot.pause()
            self.assertTrue((dossier / "conv.md").is_file())
            self.assertIn("Première réponse.", (dossier / "conv.md").read_text(encoding="utf-8"))

            app.query_one("#saisie").load_text("/retry")
            await pilot.pause()
            app.action_envoyer()
            await pilot.pause(0.1)
            self.assertIn("Réponse relancée.", self._salon(app))

            app.query_one("#saisie").load_text("/undo")
            await pilot.pause()
            app.action_envoyer()
            await pilot.pause()
            self.assertEqual(app.query_one("#saisie").text, "Salut !")

            # 3. /modele bascule à chaud sur simulé + /theme clair + commande inconnue
            app.query_one("#saisie").load_text("/modele simule")
            await pilot.pause()
            app.action_envoyer()
            await pilot.pause()
            self.assertEqual(app.fournisseur_id, "simule")
            self.assertEqual(app.modele_nom, "simulé")

            app.query_one("#saisie").load_text("/theme clair")
            await pilot.pause()
            app.action_envoyer()
            await pilot.pause()
            self.assertTrue(app.screen.has_class("theme-clair"))

            app.query_one("#saisie").load_text("/modle")
            await pilot.pause()
            app.action_envoyer()
            await pilot.pause()
            self.assertIn("commande inconnue", self._salon(app))
            self.assertIn("/modele", self._salon(app))

    async def test_selecteur_modele_interactif_et_persistance_config_env(self):
        import json
        import os
        from unittest import mock
        from golem import HarnaisKabbalistique, Inscription
        from outils import construire_vases
        from ui import GolemConversation, SelecteurModele

        dossier = Path(tempfile.mkdtemp(prefix="golem-ui-picker-"))
        harnais = HarnaisKabbalistique(
            Inscription(portee="test", permissions=["lire"],
                        duree="le test", proprietaire="test"),
        )
        simule = ModeleSimule(["FIN: ok"])
        boucle = BoucleAgent(
            harnais, simule, construire_vases(dossier, lambda: simule),
            journal=lambda ligne: None,
        )
        app = GolemConversation(
            boucle, harnais, dossier / "etat.json", "gemini-4-neon-high",
            fournisseur_id="antigravity-cli",
        )
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ANTHROPIC_API_KEY", None)
            os.environ.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
            async with app.run_test(size=(116, 38)) as pilot:
                # 1. `/modele` sans argument ouvre la modale interactive
                app.query_one("#saisie").load_text("/modele")
                await pilot.pause()
                app.action_envoyer()
                await pilot.pause()
                self.assertIsInstance(app.screen, SelecteurModele)
                modale = app.screen

                # Étape 1 -> choisir Anthropic
                modale._valider_etape_1("anthropic")
                await pilot.pause()
                self.assertEqual(modale._etape, 2)

                # Étape 2 -> sans clé, erreur affichée
                modale._valider_etape_2()
                await pilot.pause()
                self.assertEqual(modale._etape, 2)
                self.assertEqual(modale.query_one("#erreur-modele").styles.display, "block")

                # Étape 2 -> saisir la clé API et continuer
                modale.query_one("#champ-cle").value = "sk-ant-test-123"
                modale._valider_etape_2()
                await pilot.pause()
                self.assertEqual(modale._etape, 3)

                # Étape 3 -> filtrer et choisir un modèle personnalisé
                modale.query_one("#filtre-modele").value = "claude-sonnet-4-20250514"
                await pilot.pause()
                modale._valider_etape_3()
                await pilot.pause()
                self.assertEqual(modale._etape, 4)

                # Étape 4 -> choisir l'effort medium et valider
                modale._valider_etape_4("medium")
                await pilot.pause()

                # Vérifier la fermeture, la bascule à chaud, data/.env (0600) et data/config.json
                self.assertNotIsInstance(app.screen, SelecteurModele)
                self.assertEqual(app.fournisseur_id, "anthropic")
                self.assertEqual(app.modele_nom, "claude-sonnet-4-20250514")
                self.assertEqual(app.effort, "medium")
                self.assertEqual(getattr(app.boucle.modele, "protocole", ""), "anthropic")

                env_path = dossier / ".env"
                self.assertTrue(env_path.is_file())
                self.assertEqual(env_path.stat().st_mode & 0o777, 0o600)
                self.assertIn('ANTHROPIC_API_KEY="sk-ant-test-123"', env_path.read_text(encoding="utf-8"))

                cfg = json.loads((dossier / "config.json").read_text(encoding="utf-8"))
                self.assertEqual(cfg["fournisseur"], "anthropic")
                self.assertEqual(cfg["modele"], "claude-sonnet-4-20250514")
                self.assertEqual(cfg["effort"], "medium")

                # 2. `/effort low` change l'effort à chaud et met à jour config.json
                app.query_one("#saisie").load_text("/effort low")
                await pilot.pause()
                app.action_envoyer()
                await pilot.pause()
                self.assertEqual(app.effort, "low")
                cfg2 = json.loads((dossier / "config.json").read_text(encoding="utf-8"))
                self.assertEqual(cfg2["effort"], "low")

                # 3. `/config` ouvre la modale, Entrée avance au clavier (pas interceptée par le salon), puis Échap annule
                app.query_one("#saisie").load_text("/config")
                await pilot.pause()
                app.action_envoyer()
                await pilot.pause()
                self.assertIsInstance(app.screen, SelecteurModele)
                await pilot.press("enter")
                await pilot.pause()
                self.assertEqual(app.screen._etape, 2)
                await pilot.press("escape")
                await pilot.pause()
                self.assertNotIsInstance(app.screen, SelecteurModele)
                self.assertEqual(app.fournisseur_id, "anthropic")

    async def test_registre_complet_hermes_palette_effort_sessions_backups(self):
        from golem import HarnaisKabbalistique, Inscription
        from outils import construire_vases
        from ui import GolemConversation, PaletteCommandes, SelecteurEffort

        dossier = Path(tempfile.mkdtemp(prefix="golem-ui-hermes-"))
        harnais = HarnaisKabbalistique(
            Inscription(portee="test", permissions=["lire", "ecrire"],
                        duree="le test", proprietaire="client"),
        )
        simule = ModeleSimule(["FIN: Réponse 1.", "FIN: Réponse 2."])
        boucle = BoucleAgent(
            harnais, simule, construire_vases(dossier, lambda: simule),
            journal=lambda ligne: None,
        )
        app = GolemConversation(
            boucle, harnais, dossier / "etat.json", "simulé",
            fournisseur_id="simule",
        )
        async with app.run_test(size=(120, 38)) as pilot:
            # 1. /effort (ou /reasoning) sans argument ouvre le sélecteur interactif d'effort
            app.query_one("#saisie").load_text("/effort")
            await pilot.pause()
            app.action_envoyer()
            await pilot.pause()
            self.assertIsInstance(app.screen, SelecteurEffort)
            app.screen._valider("high")
            await pilot.pause()
            self.assertEqual(app.effort, "high")

            # 2. /reasoning low marche en ligne directe
            app.query_one("#saisie").load_text("/reasoning low")
            await pilot.pause()
            app.action_envoyer()
            await pilot.pause()
            self.assertEqual(app.effort, "low")

            # 3. Palette de commandes (Ctrl+P / /palette) filtre et lance une commande
            app.action_palette()
            await pilot.pause()
            self.assertIsInstance(app.screen, PaletteCommandes)
            app.screen.query_one("#filtre-palette").value = "debug"
            await pilot.pause()
            app.screen._valider("debug")
            await pilot.pause()
            self.assertNotIsInstance(app.screen, PaletteCommandes)
            self.assertIn("Diagnostic Golem", self._salon(app))

            # 4. Configuration complète : personality, fast, verbose, statusbar, approvals, yolo, goal, reload
            for cmd in (
                "/personality concis",
                "/fast on",
                "/verbose off",
                "/statusbar off",
                "/statusbar on",
                "/approvals manual",
                "/yolo",
                "/goal Livrer la V1",
                "/reload",
                "/config show",
            ):
                app.query_one("#saisie").load_text(cmd)
                await pilot.pause()
                app.action_envoyer()
                await pilot.pause()

            self.assertEqual(app._personality, "concis")
            self.assertTrue(app._fast)
            self.assertEqual(app._verbose, "off")
            self.assertEqual(app._approvals, "off")
            self.assertEqual(app._goal, "Livrer la V1")

            # 5. Outils enable/disable, memory add, learn, skills, mcp, usage, insights, profile
            for cmd in (
                "/tools disable ecrire",
                "/tools enable ecrire",
                "/memory add Ne jamais casser data",
                "/learn mon-skill Procédure testée",
                "/skills list",
                "/skills show mon-skill",
                "/mcp",
                "/usage",
                "/insights",
                "/profile",
                "/help effort",
            ):
                app.query_one("#saisie").load_text(cmd)
                await pilot.pause()
                app.action_envoyer()
                await pilot.pause()

            salon = self._salon(app)
            self.assertIn("mon-skill", salon)
            self.assertIn("Utilisation de la session", salon)
            self.assertIn("Profil actif", salon)
            self.assertTrue((dossier / "skills" / "mon-skill" / "SKILL.md").is_file())

            # 6. Sessions (/title, /branch, /new, /resume), exports (/save json & html), /backup
            app.query_one("#saisie").load_text("Bonjour test")
            await pilot.pause()
            app.action_envoyer()
            await pilot.pause(0.1)

            for cmd in (
                "/title Session Alpha",
                "/save json export.json",
                "/save html export.html",
                "/backup create avant-modif",
                "/backup list",
                "/branch Piste B",
                "/new Session Neuve",
                "/resume",
                "/resume 1",
                "/redraw",
            ):
                app.query_one("#saisie").load_text(cmd)
                await pilot.pause()
                app.action_envoyer()
                await pilot.pause()

            self.assertTrue((dossier / "export.json").is_file())
            self.assertTrue((dossier / "export.html").is_file())
            self.assertTrue(list((dossier / "backups").iterdir()))
            self.assertTrue(list((dossier / "sessions").glob("*.json")))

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
