"""Registre des fournisseurs : abonnements, clés d'API et modèles locaux.

Inspiré directement du registre officiel d'Hermès Agent (`hermes_cli/auth.py`
`PROVIDER_REGISTRY`) :
- **Abonnements & OAuth** : Google AI Ultra via `agy`, OpenAI ChatGPT Plus/Pro
  (`openai-codex`), Anthropic Claude Pro/Max (`CLAUDE_CODE_OAUTH_TOKEN`),
  Google Code Assist ;
- **Clés d'API directes** (HTTP SSE streaming natif) : OpenRouter, Google AI
  Studio, OpenAI, Anthropic, DeepSeek, Mistral, Kimi/Moonshot, xAI ;
- **Local & Personnalisé** : Ollama, LM Studio, endpoint personnalisé (vLLM,
  Cloud Run GPU, serveur privé), et mode simulé hors ligne.

Le contrat du modèle reste unique et interchangeable : `Modele.prier`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

__all__ = [
    "Fournisseur",
    "REGISTRE",
    "resoudre",
    "cle",
    "jeton",
    "noms",
    "est_pret",
    "lister_modeles_disponibles",
    "ABONNEMENT_GOOGLE",
    "OPENROUTER",
    "GOOGLE_AI_STUDIO",
    "ANTIGRAVITY_CLI",
    "OPENAI_CODEX",
    "OPENAI",
    "ANTHROPIC",
    "DEEPSEEK",
    "MISTRAL",
    "KIMI",
    "XAI",
    "OLLAMA",
    "LMSTUDIO",
    "CUSTOM",
    "SIMULE",
]


@dataclass(frozen=True)
class Fournisseur:
    """Un point d'entrée vers un modèle, avec sa façon de s'authentifier."""

    id: str
    etiquette: str
    auth: str  # "oauth" | "api-key" | "local" | "simule"
    base_url: str = ""
    envs: tuple = ()
    jeton: str = ""
    protocole: str = "openai"  # "openai" | "anthropic" | "code-assist" | "cli"
    agent: str = ""
    commande: str = ""
    note: str = ""
    categorie: str = "Clé API"  # "Abonnement" | "Clé API" | "Local" | "Hors ligne"
    modeles_defaut: tuple = ()
    url_modifiable: bool = False
    cle_optionnelle: bool = False


# ── Abonnements & OAuth ──────────────────────────────────────────

ANTIGRAVITY_CLI = Fournisseur(
    id="antigravity-cli",
    etiquette="Google AI Ultra (via agy)",
    auth="oauth",
    commande="agy",
    protocole="cli",
    categorie="Abonnement",
    modeles_defaut=(
        "gemini-4-neon-high",
        "gemini-4-neon-medium",
        "gemini-4-neon-low",
        "gemini-4-carbon-high",
        "gemini-4-hydrogen-high",
        "claude-opus-5-5-high",
        "claude-sonnet-5-5-high",
    ),
    note="Utilise ton abonnement Google AI Ultra via le client officiel agy.",
)

OPENAI_CODEX = Fournisseur(
    id="openai-codex",
    etiquette="OpenAI Codex (ChatGPT Plus/Pro)",
    auth="oauth",
    base_url="https://api.openai.com/v1",
    envs=("OPENAI_API_KEY",),
    jeton="~/.codex/auth.json",
    protocole="openai",
    categorie="Abonnement",
    modeles_defaut=("gpt-5.2-codex", "gpt-5.1-codex", "o3", "gpt-4.1"),
    note="Lit le jeton de `codex login` (~/.codex/auth.json) ou OPENAI_API_KEY.",
)

ABONNEMENT_GOOGLE = Fournisseur(
    id="google-abonnement",
    etiquette="Google Code Assist (OAuth direct)",
    auth="oauth",
    base_url="https://daily-cloudcode-pa.googleapis.com/v1internal",
    jeton="~/.gemini/antigravity-cli/antigravity-oauth-token",
    protocole="code-assist",
    agent="Antigravity/1.0 (golem)",
    categorie="Abonnement",
    modeles_defaut=(
        "claude-opus-5-5-high",
        "claude-opus-5-5-medium",
        "claude-opus-5-5-low",
        "claude-sonnet-5-5-high",
        "claude-sonnet-5-5-medium",
        "claude-sonnet-5-5-low",
        "gemini-4-hydrogen-sonar",
        "gemini-3-flash",
        "gemini-3.8-flash-tiered",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
    ),
    note="Abonnement Google en HTTP direct (sans lancer agy) : Opus 5.5, Sonnet 5.5 et Gemini.",
)

# ── Clés d'API directes (HTTP SSE streaming) ─────────────────────

OPENROUTER = Fournisseur(
    id="openrouter",
    etiquette="OpenRouter (tous modèles)",
    auth="api-key",
    base_url="https://openrouter.ai/api/v1",
    envs=("OPENROUTER_API_KEY", "GOLEM_API_KEY"),
    categorie="Clé API",
    modeles_defaut=(
        "anthropic/claude-sonnet-4",
        "google/gemini-2.5-flash",
        "openai/gpt-4.1",
        "deepseek/deepseek-chat",
        "openrouter/auto",
    ),
    note="Un seul compte pour tous les modèles ; borne max_tokens incluse.",
)

GOOGLE_AI_STUDIO = Fournisseur(
    id="google-ai-studio",
    etiquette="Google AI Studio (clé Gemini)",
    auth="api-key",
    base_url="https://generativelanguage.googleapis.com/v1beta/openai",
    envs=("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    categorie="Clé API",
    modeles_defaut=("gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"),
    note="Utilise ta clé Google AI Studio (ou tes crédits API mensuels Ultra).",
)

ANTHROPIC = Fournisseur(
    id="anthropic",
    etiquette="Anthropic (Claude API / OAuth)",
    auth="api-key",
    base_url="https://api.anthropic.com",
    envs=("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"),
    protocole="anthropic",
    categorie="Clé API",
    modeles_defaut=(
        "claude-sonnet-4-20250514",
        "claude-opus-4-20250514",
        "claude-3-7-sonnet-latest",
        "claude-3-5-haiku-latest",
    ),
    note="Accepte ANTHROPIC_API_KEY ou CLAUDE_CODE_OAUTH_TOKEN (claude setup-token).",
)

OPENAI = Fournisseur(
    id="openai",
    etiquette="OpenAI API",
    auth="api-key",
    base_url="https://api.openai.com/v1",
    envs=("OPENAI_API_KEY",),
    categorie="Clé API",
    modeles_defaut=("gpt-4.1", "gpt-4.1-mini", "o3", "o4-mini"),
    note="API directe OpenAI (HTTP streaming SSE).",
)

DEEPSEEK = Fournisseur(
    id="deepseek",
    etiquette="DeepSeek API",
    auth="api-key",
    base_url="https://api.deepseek.com/v1",
    envs=("DEEPSEEK_API_KEY",),
    categorie="Clé API",
    modeles_defaut=("deepseek-chat", "deepseek-reasoner"),
    note="API directe DeepSeek (très rapide et économique).",
)

XAI = Fournisseur(
    id="xai",
    etiquette="xAI (Grok API)",
    auth="api-key",
    base_url="https://api.x.ai/v1",
    envs=("XAI_API_KEY",),
    categorie="Clé API",
    modeles_defaut=("grok-4", "grok-3", "grok-3-mini"),
    note="API directe xAI Grok.",
)

MISTRAL = Fournisseur(
    id="mistral",
    etiquette="Mistral AI",
    auth="api-key",
    base_url="https://api.mistral.ai/v1",
    envs=("MISTRAL_API_KEY",),
    categorie="Clé API",
    modeles_defaut=("mistral-large-latest", "devstral-medium-latest", "codestral-latest"),
    note="API directe Mistral AI (Europe).",
)

KIMI = Fournisseur(
    id="kimi",
    etiquette="Kimi / Moonshot AI",
    auth="api-key",
    base_url="https://api.moonshot.ai/v1",
    envs=("KIMI_API_KEY", "MOONSHOT_API_KEY"),
    categorie="Clé API",
    modeles_defaut=("kimi-k2-thinking", "kimi-k2-0905-preview", "moonshot-v1-128k"),
    note="API directe Moonshot / Kimi.",
)

# ── Local & Personnalisé ─────────────────────────────────────────

OLLAMA = Fournisseur(
    id="ollama",
    etiquette="Ollama (local, gratuit)",
    auth="local",
    base_url="http://127.0.0.1:11434/v1",
    envs=("OLLAMA_API_KEY",),
    categorie="Local",
    modeles_defaut=("qwen3:32b", "qwen2.5-coder:14b", "llama3.3:latest"),
    url_modifiable=True,
    cle_optionnelle=True,
    note="Modèles 100 % locaux via Ollama.",
)

LMSTUDIO = Fournisseur(
    id="lmstudio",
    etiquette="LM Studio (local, gratuit)",
    auth="local",
    base_url="http://127.0.0.1:1234/v1",
    envs=("LM_API_KEY",),
    categorie="Local",
    modeles_defaut=("local-model",),
    url_modifiable=True,
    cle_optionnelle=True,
    note="Modèles locaux via le serveur LM Studio.",
)

CUSTOM = Fournisseur(
    id="custom",
    etiquette="Endpoint personnalisé (URL libre)",
    auth="api-key",
    base_url="http://127.0.0.1:8000/v1",
    envs=("CUSTOM_API_KEY", "GOLEM_API_KEY"),
    categorie="Local",
    modeles_defaut=("default",),
    url_modifiable=True,
    cle_optionnelle=True,
    note="Tout serveur compatible OpenAI (vLLM, Cloud Run GPU, proxy maison).",
)

SIMULE = Fournisseur(
    id="simule",
    etiquette="Modèle simulé (hors ligne)",
    auth="simule",
    categorie="Hors ligne",
    modeles_defaut=("simulé",),
    cle_optionnelle=True,
)

REGISTRE: Dict[str, Fournisseur] = {
    p.id: p
    for p in (
        ANTIGRAVITY_CLI,
        OPENAI_CODEX,
        ABONNEMENT_GOOGLE,
        OPENROUTER,
        GOOGLE_AI_STUDIO,
        ANTHROPIC,
        OPENAI,
        DEEPSEEK,
        XAI,
        MISTRAL,
        KIMI,
        OLLAMA,
        LMSTUDIO,
        CUSTOM,
        SIMULE,
    )
}


def noms() -> List[str]:
    return list(REGISTRE)


def resoudre(identifiant: str) -> Fournisseur:
    """Renvoie le fournisseur ; ``KeyError`` si l'identifiant est inconnu."""
    return REGISTRE[identifiant]


def cle(f: Fournisseur) -> str:
    """La clé d'API, cherchée dans les variables d'environnement déclarées."""
    for var in f.envs:
        valeur = os.environ.get(var, "").strip()
        if valeur:
            return valeur
    return ""


def jeton(f: Fournisseur) -> str:
    """Le jeton d'abonnement lu dans son fichier, ou ``""``."""
    if not f.jeton:
        return ""
    chemin = Path(f.jeton).expanduser()
    if not chemin.exists():
        return ""
    try:
        brut: Dict[str, Any] = json.loads(chemin.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return ""
    for conteneur in (brut.get("tokens"), brut.get("token"), brut):
        if isinstance(conteneur, dict):
            for k in ("access_token", "OPENAI_API_KEY"):
                if isinstance(conteneur.get(k), str) and conteneur[k].strip():
                    return conteneur[k].strip()
    return ""


def est_pret(f: Fournisseur) -> tuple[bool, str]:
    """Indique si le fournisseur est immédiatement utilisable et pourquoi."""
    if f.auth == "simule":
        return True, "hors ligne"
    if f.commande:
        if shutil.which(f.commande):
            return True, f"client `{f.commande}` prêt"
        return False, f"client `{f.commande}` introuvable"
    if f.cle_optionnelle:
        return True, f.base_url
    if cle(f):
        return True, "clé configurée"
    if jeton(f):
        return True, "abonnement connecté"
    if f.envs:
        return False, f"clé {f.envs[0]} à saisir"
    return False, "connexion requise"


def lister_modeles_disponibles(
    f: Fournisseur,
    *,
    cle_api: str = "",
    base_url: str = "",
) -> list[str]:
    """Récupère les modèles disponibles en direct, complétés par les défauts."""
    trouves: list[str] = []
    if f.commande == "agy" and shutil.which("agy"):
        try:
            res = subprocess.run(
                ["agy", "models"], capture_output=True, text=True, timeout=4, check=False
            )
            if res.returncode == 0:
                for ln in res.stdout.splitlines():
                    part = ln.strip().split("\t")[0].strip()
                    if part and part not in trouves:
                        trouves.append(part)
        except Exception:
            pass
    elif f.protocole == "code-assist" and (base_url or f.base_url):
        url = (base_url or f.base_url).rstrip("/") + ":fetchAvailableModels"
        secret = cle_api or cle(f) or jeton(f)
        if secret:
            tetes = {
                "Authorization": f"Bearer {secret}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
            if f.agent:
                tetes["User-Agent"] = f.agent
            try:
                req = urllib.request.Request(url, data=b"{}", headers=tetes, method="POST")
                with urllib.request.urlopen(req, timeout=4) as rep:
                    data = json.loads(rep.read().decode("utf-8", errors="replace"))
                    models = data.get("models") if isinstance(data, dict) else None
                    if isinstance(models, dict):
                        for mid in sorted(models.keys()):
                            if (
                                isinstance(mid, str)
                                and mid
                                and not mid.startswith("tab_")
                                and mid not in trouves
                            ):
                                trouves.append(mid)
            except Exception:
                pass
    elif f.protocole == "openai" and (base_url or f.base_url):
        url = (base_url or f.base_url).rstrip("/") + "/models"
        secret = cle_api or cle(f) or jeton(f)
        if secret or f.cle_optionnelle:
            tetes = {"Accept": "application/json"}
            if secret:
                tetes["Authorization"] = f"Bearer {secret}"
            try:
                req = urllib.request.Request(url, headers=tetes)
                with urllib.request.urlopen(req, timeout=3) as rep:
                    data = json.loads(rep.read().decode("utf-8", errors="replace"))
                    items = data.get("data") if isinstance(data, dict) else data
                    if isinstance(items, list):
                        for it in items[:40]:
                            mid = it.get("id") if isinstance(it, dict) else None
                            if isinstance(mid, str) and mid and mid not in trouves:
                                trouves.append(mid)
            except Exception:
                pass

    for m in f.modeles_defaut:
        if m not in trouves:
            trouves.append(m)
    return trouves
