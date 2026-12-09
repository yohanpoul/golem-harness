"""Registre des fournisseurs : clé d'API **ou** abonnement, dans le style d'Hermès Agent.

Hermès Agent tient ses fournisseurs en deux formes dans un seul registre
(``hermes_cli/auth.py``, ``PROVIDER_REGISTRY``) :

* une ``ProviderConfig`` avec ``auth_type`` **oauth** pour les abonnements
  (``xai-oauth`` = SuperGrok, ``openai-codex`` = ChatGPT, ``minimax-oauth``),
  avec ``portal_base_url``, ``client_id`` et ``scope`` ;
* un tuple pour les **clés d'API** (``gemini`` = Google AI Studio,
  ``openai-api``, ``deepseek``, ``xai``…), avec ``base_url`` et la liste des
  variables d'environnement de la clé.

Golem fait exactement pareil : chaque fournisseur dit son ``auth``
(``api-key``, ``oauth`` ou ``simule``), son point d'entrée et, pour l'oauth, le
fichier de jeton. Le contrat du modèle ne change pas : ``Modele.prier``.

Ce que le registre a appris en le remplissant (09/12/2026) :

* l'abonnement Google n'est **pas** une clé d'API. Le jeton d'`agy`
  (``~/.gemini/antigravity-cli/antigravity-oauth-token``) passe sur
  ``daily-cloudcode-pa.googleapis.com/v1internal:generateContent`` à condition
  d'envoyer un ``User-Agent`` **Antigravity** ; sans lui, `403 You do not have a
  valid license of this product` ;
* ce service n'expose **pas** ``gemini-4-neon`` (404) : il expose
  ``gemini-3-flash``, ``gemini-4-hydrogen-sonar``, ``gemini-3.5-flash-lite``,
  ``claude-sonnet-5-5-*``, ``claude-opus-5-5-*``. La liste vient de
  ``v1internal:fetchAvailableModels``, qui répond avec le même jeton ;
* la voie API (OpenRouter, Google AI Studio) reste un tuple ordinaire.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

__all__ = [
    "Fournisseur", "REGISTRE", "resoudre", "cle", "jeton", "noms",
    "ABONNEMENT_GOOGLE", "OPENROUTER", "GOOGLE_AI_STUDIO", "SIMULE",
]


@dataclass(frozen=True)
class Fournisseur:
    """Un point d'entrée vers un modèle, avec sa façon de s'authentifier.

    Attributs
    ---------
    id, etiquette : identifiant et nom humain.
    auth : ``"api-key"``, ``"oauth"`` ou ``"simule"`` (hors ligne).
    base_url : point d'entrée. Pour ``code-assist``, c'est la base des méthodes
        ``/v1internal:*``.
    envs : variables d'environnement dans lesquelles chercher la clé d'API, dans
        l'ordre (comme ``api_key_env_vars`` chez Hermès).
    jeton : fichier de jeton pour l'oauth (champ ``access_token`` en JSON).
    protocole : ``"openai"`` (``/chat/completions``) ou ``"code-assist"``
        (``/v1internal:generateContent`` avec l'enveloppe ``{model, request}``).
    agent : ``User-Agent`` à envoyer. Google vérifie la licence par cet en-tête :
        sans « Antigravity » dedans, l'abonnement répond 403.
    commande : le client en ligne de commande qui porte la route (``agy``). Un
        fournisseur avec ``commande`` se prie par ``ModeleCLI``, pas par HTTP.
    """

    id: str
    etiquette: str
    auth: str
    base_url: str = ""
    envs: tuple = ()
    jeton: str = ""
    protocole: str = "openai"
    agent: str = ""
    commande: str = ""
    note: str = ""


ABONNEMENT_GOOGLE = Fournisseur(
    id="google-abonnement",
    etiquette="Abonnement Google (Antigravity), rien de payé en plus",
    auth="oauth",
    base_url="https://daily-cloudcode-pa.googleapis.com/v1internal",
    jeton="~/.gemini/antigravity-cli/antigravity-oauth-token",
    protocole="code-assist",
    agent="Antigravity/1.0 (golem)",
    note=("Le jeton vient d'`agy` ; sans User-Agent Antigravity, Google répond "
          "403 « you do not have a valid license of this product »."),
)

OPENROUTER = Fournisseur(
    id="openrouter",
    etiquette="OpenRouter (facture à l'usage)",
    auth="api-key",
    base_url="https://openrouter.ai/api/v1",
    envs=("OPENROUTER_API_KEY", "GOLEM_API_KEY"),
    note=("Réserve ``max_tokens × prix`` sur le solde : toute requête doit porter "
          "une borne ``max_tokens``."),
)

GOOGLE_AI_STUDIO = Fournisseur(
    id="google-ai-studio",
    etiquette="Google AI Studio (clé d'API)",
    auth="api-key",
    base_url="https://generativelanguage.googleapis.com/v1beta/openai",
    envs=("GOOGLE_API_KEY", "GEMINI_API_KEY"),
    note=("Le même hébergeur que l'abonnement, mais avec une clé. C'est le "
          "fournisseur ``gemini`` d'Hermès Agent."),
)

ANTIGRAVITY_CLI = Fournisseur(
    id="antigravity-cli",
    etiquette="Abonnement Google par le client `agy` (Néon, Carbon, Hydrogen)",
    auth="oauth",
    commande="agy",
    protocole="cli",
    note=("Le client porte la route : `gemini-4-neon-high` répond 404 par "
          "`v1internal:generateContent`, mais `agy --model … --print` répond. "
          "Le jeton reste celui d'`agy`, hors du harnais."),
)

SIMULE = Fournisseur(
    id="simule",
    etiquette="Modèle simulé (aucun réseau)",
    auth="simule",
)

REGISTRE: Dict[str, Fournisseur] = {
    p.id: p for p in (
        ABONNEMENT_GOOGLE, OPENROUTER, GOOGLE_AI_STUDIO, ANTIGRAVITY_CLI, SIMULE,
    )
}


def noms() -> List[str]:
    return list(REGISTRE)


def resoudre(identifiant: str) -> Fournisseur:
    """Renvoie le fournisseur ; ``KeyError`` si l'identifiant est inconnu."""
    return REGISTRE[identifiant]


def cle(f: Fournisseur) -> str:
    """La clé d'API, cherchée dans les variables d'environnement déclarées.

    Hermès préfère ``~/.hermes/.env`` à l'environnement du shell pour qu'une
    rotation volontaire ne soit pas masquée par un export périmé ; Golem lit
    l'environnement, et Hermès garde son fichier.
    """
    for var in f.envs:
        valeur = os.environ.get(var, "").strip()
        if valeur:
            return valeur
    return ""


def jeton(f: Fournisseur) -> str:
    """Le jeton d'abonnement lu dans son fichier, ou ``""``.

    Le fichier contient ``{"token": {"access_token", "refresh_token", …}}``
    (la forme d'`agy`) ou ``{"access_token", …}`` (la forme du Gemini CLI). Les
    deux sont acceptés. Un jeton expiré n'est pas renouvelé ici : c'est le client
    qui le fait, et Golem rend l'erreur au lieu de mentir.
    """
    if not f.jeton:
        return ""
    chemin = Path(f.jeton).expanduser()
    if not chemin.exists():
        return ""
    try:
        brut: Dict[str, Any] = json.loads(chemin.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return ""
    for conteneur in (brut.get("token"), brut):
        if isinstance(conteneur, dict) and isinstance(conteneur.get("access_token"), str):
            return conteneur["access_token"]
    return ""