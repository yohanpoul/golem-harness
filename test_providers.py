"""
Tests du registre des fournisseurs et de la voie d'abonnement.

Depuis le 09/12/2026, Golem a **deux** façons de prier un modèle, comme Hermès
Agent : une clé d'API (`openrouter`, `google-ai-studio`) ou un abonnement
(`google-abonnement`, un jeton lu dans le fichier d'`agy`). Le registre dit
pour chaque fournisseur son `auth`, son point d'entrée et son protocole ; ces
tests vérifient que le registre dit vrai et que le protocole d'abonnement
envoie et lit ce que Google attend vraiment.

Tout est testé hors ligne : un faux transport remplace le réseau.

Lancer :  python3 -m unittest test_providers -v
     ou : python3 test_providers.py
"""

from __future__ import annotations

import argparse
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import config as _config
import providers
from golem import construire_modele, principal
from runtime import ModeleAPI, ModeleError

# La réponse réelle de `v1internal:generateContent` sur l'abonnement (mesurée
# le 09/12/2026) : une partie de réflexion vide AVANT le texte rendu.
REPONSE_ABONNEMENT = {
    "response": {
        "candidates": [{
            "content": {
                "role": "model",
                "parts": [
                    {"thought": True, "text": ""},
                    {"text": "prêt"},
                ],
            }
        }]
    }
}

# La réponse d'une API compatible OpenAI, pour comparer les deux protocoles.
REPONSE_OPENAI = {"choices": [{"message": {"content": "prêt"}}]}


class Enregistreur:
    """Un faux transport qui retient la requête et rend une réponse donnée."""

    def __init__(self, reponse):
        self.reponse = reponse
        self.url = ""
        self.en_tetes: dict = {}
        self.corps: dict = {}

    def __call__(self, url, en_tetes, corps):
        self.url, self.en_tetes, self.corps = url, dict(en_tetes), dict(corps)
        return self.reponse


class TestRegistre(unittest.TestCase):
    def test_les_voies_principales_sont_declarees(self):
        connus = set(providers.noms())
        for attendu in (
            "antigravity-cli",
            "openai-codex",
            "google-abonnement",
            "openrouter",
            "google-ai-studio",
            "anthropic",
            "openai",
            "deepseek",
            "xai",
            "mistral",
            "kimi",
            "ollama",
            "lmstudio",
            "custom",
            "simule",
        ):
            self.assertIn(attendu, connus)

    def test_l_abonnement_est_oauth_et_les_clus_sont_api_key(self):
        """La distinction d'Hermès : `auth_type` oauth contre un tuple de clé."""
        self.assertEqual(providers.REGISTRE["google-abonnement"].auth, "oauth")
        self.assertEqual(providers.REGISTRE["antigravity-cli"].auth, "oauth")
        self.assertEqual(providers.REGISTRE["openai-codex"].auth, "oauth")
        self.assertEqual(providers.REGISTRE["openrouter"].auth, "api-key")
        self.assertEqual(providers.REGISTRE["google-ai-studio"].auth, "api-key")
        self.assertEqual(providers.REGISTRE["anthropic"].protocole, "anthropic")
        self.assertEqual(providers.REGISTRE["ollama"].auth, "local")
        self.assertTrue(providers.REGISTRE["ollama"].cle_optionnelle)
        self.assertEqual(providers.REGISTRE["simule"].auth, "simule")

    def test_seule_la_voie_client_porte_un_commande(self):
        """`agy` porte la route de Néon ; les autres voies parlent HTTP."""
        self.assertEqual(providers.REGISTRE["antigravity-cli"].commande, "agy")
        self.assertEqual(providers.REGISTRE["antigravity-cli"].protocole, "cli")
        for identifiant, f in providers.REGISTRE.items():
            if identifiant != "antigravity-cli":
                self.assertEqual(f.commande, "")

    def test_seule_la_voie_abonnement_parle_le_protocole_de_code_assist(self):
        self.assertEqual(providers.REGISTRE["google-abonnement"].protocole, "code-assist")
        for identifiant in ("openrouter", "google-ai-studio", "openai", "deepseek", "mistral"):
            self.assertEqual(providers.REGISTRE[identifiant].protocole, "openai")

    def test_l_abonnement_porte_un_user_agent_antigravity(self):
        """Sans « Antigravity » dans l'en-tête, Google répond 403 « no license »."""
        agent = providers.REGISTRE["google-abonnement"].agent
        self.assertIn("Antigravity", agent)

    def test_resoudre_refuse_un_identifiant_inconnu(self):
        with self.assertRaises(KeyError):
            providers.resoudre("fournisseur-inexistant")


class TestSecrets(unittest.TestCase):
    def test_la_cle_vient_de_la_premiere_variable_declaree(self):
        f = providers.Fournisseur("x", "X", "api-key", envs=("A", "B"))
        with mock.patch.dict(os.environ, {"A": "depuis-a", "B": "depuis-b"}, clear=True):
            self.assertEqual(providers.cle(f), "depuis-a")
        with mock.patch.dict(os.environ, {"B": "seule-b"}, clear=True):
            self.assertEqual(providers.cle(f), "seule-b")

    def test_la_cle_est_vide_si_aucune_variable_n_existe(self):
        f = providers.Fournisseur("x", "X", "api-key", envs=("A",))
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(providers.cle(f), "")

    def _jeton(self, contenu, nom="jeton.json"):
        dossier = Path(tempfile.mkdtemp())
        chemin = dossier / nom
        if contenu is not None:
            chemin.write_text(contenu if isinstance(contenu, str) else json.dumps(contenu),
                              encoding="utf-8")
        f = providers.Fournisseur("x", "X", "oauth", jeton=str(chemin))
        return f, dossier

    def test_le_jeton_lit_la_forme_agy(self):
        f, _ = self._jeton({"token": {"access_token": "ya29.agy", "refresh_token": "r"}})
        self.assertEqual(providers.jeton(f), "ya29.agy")

    def test_le_jeton_lit_la_forme_du_gemini_cli(self):
        f, _ = self._jeton({"access_token": "ya29.cli", "scope": "cloud-platform"})
        self.assertEqual(providers.jeton(f), "ya29.cli")

    def test_le_jeton_est_vide_si_le_fichier_manque(self):
        f, _ = self._jeton(None)
        self.assertEqual(providers.jeton(f), "")

    def test_le_jeton_est_vide_si_le_fichier_est_casse(self):
        f, _ = self._jeton("{ pas du JSON")
        self.assertEqual(providers.jeton(f), "")

    def test_le_jeton_est_vide_quand_aucun_fichier_n_est_declare(self):
        f = providers.Fournisseur("x", "X", "oauth")
        self.assertEqual(providers.jeton(f), "")


class TestProtocoleAbonnement(unittest.TestCase):
    def _prier(self, reponse=REPONSE_ABONNEMENT, **mots):
        transport = Enregistreur(reponse)
        kwargs = dict(base_url="https://ex/v1internal", model="gemini-3-flash",
                      api_key="ya29.test", transport=transport,
                      protocole="code-assist", agent="Antigravity/1.0 (golem)")
        kwargs.update(mots)
        texte = ModeleAPI(**kwargs).prier([
            {"role": "system", "content": "constitution"},
            {"role": "user", "content": "tâche"},
            {"role": "assistant", "content": "OUTIL: lire {}"},
        ])
        return texte, transport

    def test_le_corps_est_l_enveloppe_model_request(self):
        _, transport = self._prier()
        self.assertEqual(transport.corps["model"], "gemini-3-flash")
        self.assertIn("request", transport.corps)
        self.assertNotIn("messages", transport.corps)

    def test_l_url_est_la_methode_generate_content(self):
        _, transport = self._prier()
        self.assertTrue(transport.url.endswith(":generateContent"))
        self.assertIn("v1internal", transport.url)

    def test_l_en_tete_porte_le_jeton_et_la_licence(self):
        _, transport = self._prier()
        self.assertEqual(transport.en_tetes["Authorization"], "Bearer ya29.test")
        self.assertIn("Antigravity", transport.en_tetes["User-Agent"])

    def test_le_systeme_devient_une_instruction_systeme(self):
        _, transport = self._prier()
        contenu = transport.corps["request"]["contents"]
        self.assertTrue(all(m["role"] != "system" for m in contenu))
        instruction = transport.corps["request"]["systemInstruction"]
        self.assertEqual(instruction["parts"][0]["text"], "constitution")

    def test_un_assistant_devient_le_role_model(self):
        _, transport = self._prier()
        roles = [m["role"] for m in transport.corps["request"]["contents"]]
        self.assertEqual(roles, ["user", "model"])

    def test_la_borne_devient_max_output_tokens(self):
        _, transport = self._prier(max_tokens=1500)
        generation = transport.corps["request"]["generationConfig"]
        self.assertEqual(generation["maxOutputTokens"], 1500)

    def test_sans_borne_rien_n_est_envoye(self):
        _, transport = self._prier()
        self.assertNotIn("generationConfig", transport.corps["request"])

    def test_la_reponse_nichee_est_depliee(self):
        texte, _ = self._prier()
        self.assertEqual(texte, "prêt")

    def test_une_partie_de_reflexion_n_est_pas_le_texte_rendu(self):
        """La première partie porte `thought: true` et un texte vide."""
        reponse = {"response": {"candidates": [{"content": {"parts": [
            {"thought": True, "text": ""},
            {"thought": False, "text": "réflexion "},
            {"text": "rendu"},
        ]}}]}}
        texte, _ = self._prier(reponse)
        self.assertEqual(texte, "réflexion rendu")

    def test_une_reponse_sans_texte_leve_une_erreur(self):
        reponse = {"response": {"candidates": [{"content": {"parts": [
            {"thought": True, "text": ""},
        ]}}]}}
        with self.assertRaises(ModeleError):
            self._prier(reponse)

    def test_une_reponse_illisible_leve_une_erreur(self):
        with self.assertRaises(ModeleError):
            self._prier({"erreur": {"code": 403, "message": "no license"}})

    def test_la_voie_openai_ne_change_pas(self):
        """Le même modèle, en protocole openai : l'ancienne voie reste intacte."""
        transport = Enregistreur(REPONSE_OPENAI)
        texte = ModeleAPI(base_url="https://ex/api", model="m", api_key="k",
                          transport=transport).prier([{"role": "user", "content": "t"}])
        self.assertEqual(texte, "prêt")
        self.assertTrue(transport.url.endswith("/chat/completions"))
        self.assertNotIn("User-Agent", transport.en_tetes)


class TestCLI(unittest.TestCase):
    def test_un_fournisseur_inconnu_dit_les_connus(self):
        """Argparse écrit son erreur sur stderr ; le test la lit plutôt que le code."""
        erreur = io.StringIO()
        with redirect_stderr(erreur):
            with self.assertRaises(SystemExit):
                principal(["--fournisseur", "fournisseur-inexistant", "--modele-nom", "m", "tâche"])
        texte = erreur.getvalue()
        self.assertIn("fournisseur-inexistant", texte)
        self.assertIn("google-abonnement", texte)

    def test_construire_modele_refuse_un_fournisseur_inconnu(self):
        """Le registre est la seule source : hors registre, pas de modèle."""
        args = argparse.Namespace(fournisseur="fournisseur-inexistant", modele="api", cle=None,
                                  modele_nom=None, max_tokens=100, base_url=None, effort="")
        with self.assertRaises(SystemExit) as exc:
            construire_modele(args)
        self.assertIn("fournisseur-inexistant", str(exc.exception))
        self.assertIn("google-abonnement", str(exc.exception))

    def test_fournisseurs_affiche_le_registre(self):
        sortie = io.StringIO()
        with redirect_stdout(sortie):
            code = principal(["--fournisseurs"])
        self.assertEqual(code, 0)
        texte = sortie.getvalue()
        for identifiant in providers.noms():
            self.assertIn(identifiant, texte)
        self.assertIn("oauth", texte)

    def test_un_abonnement_sans_jeton_dit_quoi_creer(self):
        with mock.patch.object(providers, "jeton", lambda f: ""):
            with mock.patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(SystemExit) as exc:
                    principal(["--fournisseur", "google-abonnement",
                               "--modele-nom", "gemini-3-flash", "tâche"])
        self.assertIn("agy", str(exc.exception))

    def test_un_fournisseur_sans_modele_nomme_dit_ou_le_trouver(self):
        with mock.patch.object(providers, "jeton", lambda f: "ya29.test"):
            with mock.patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(SystemExit) as exc:
                    principal(["--fournisseur", "google-abonnement", "tâche"])
        self.assertIn("--modele-nom", str(exc.exception))


class TestConfigEtPersistance(unittest.TestCase):
    def test_enregistrer_secret_env_pose_droits_0600_et_met_a_jour(self):
        dossier = Path(tempfile.mkdtemp(prefix="golem-cfg-"))
        with mock.patch.dict(os.environ, {}, clear=True):
            chemin = _config.enregistrer_secret_env(dossier, "DEEPSEEK_API_KEY", "sk-1")
            self.assertEqual(chemin.stat().st_mode & 0o777, 0o600)
            self.assertEqual(os.environ["DEEPSEEK_API_KEY"], "sk-1")
            _config.enregistrer_secret_env(dossier, "DEEPSEEK_API_KEY", "sk-2")
            contenu = chemin.read_text(encoding="utf-8")
            self.assertEqual(contenu.count("DEEPSEEK_API_KEY="), 1)
            self.assertIn('DEEPSEEK_API_KEY="sk-2"', contenu)

        with mock.patch.dict(os.environ, {}, clear=True):
            charge = _config.charger_env(dossier)
            self.assertEqual(charge["DEEPSEEK_API_KEY"], "sk-2")
            self.assertEqual(os.environ["DEEPSEEK_API_KEY"], "sk-2")

    def test_enregistrer_et_charger_config_json(self):
        dossier = Path(tempfile.mkdtemp(prefix="golem-cfg-json-"))
        _config.enregistrer_config(
            dossier,
            fournisseur="ollama",
            modele="qwen3:32b",
            effort="low",
            base_url="http://127.0.0.1:11434/v1",
        )
        lu = _config.charger_config(dossier)
        self.assertEqual(lu["fournisseur"], "ollama")
        self.assertEqual(lu["modele"], "qwen3:32b")
        self.assertEqual(lu["effort"], "low")
        self.assertEqual(lu["base_url"], "http://127.0.0.1:11434/v1")

    def test_est_pret_distingue_local_cle_et_manquant(self):
        ok_local, _ = providers.est_pret(providers.OLLAMA)
        self.assertTrue(ok_local)
        with mock.patch.dict(os.environ, {}, clear=True):
            ok_abs, detail = providers.est_pret(providers.DEEPSEEK)
            self.assertFalse(ok_abs)
            self.assertIn("DEEPSEEK_API_KEY", detail)
        with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "sk-ok"}, clear=True):
            ok_pres, _ = providers.est_pret(providers.DEEPSEEK)
            self.assertTrue(ok_pres)

    def test_lister_modeles_code_assist_charge_fetch_available_models(self):
        class _FauxRep:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps({
                    "models": {
                        "claude-opus-5-5-high": {"displayName": "Claude Opus 5.5"},
                        "gemini-4-hydrogen-sonar": {},
                        "tab_flash_lite_preview": {},
                    }
                }).encode("utf-8")

        with mock.patch("urllib.request.urlopen", return_value=_FauxRep()):
            liste = providers.lister_modeles_disponibles(
                providers.ABONNEMENT_GOOGLE, cle_api="ya29.test"
            )
        self.assertIn("claude-opus-5-5-high", liste)
        self.assertIn("gemini-4-hydrogen-sonar", liste)
        self.assertNotIn("tab_flash_lite_preview", liste)


if __name__ == "__main__":
    unittest.main(verbosity=2)