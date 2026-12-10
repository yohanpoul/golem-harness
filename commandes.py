#!/usr/bin/env python3
"""
Registre des commandes slash de Golem (inspiré de `hermes_cli/commands.py`).
===========================================================================

Source unique pour l'aide (`/help`), la résolution d'alias (FR et EN), la
bascule de modèle (`/modele`), le statut, le contexte, la mémoire, les outils,
le diff Git, le presse-papiers, la sauvegarde de conversation et la mise à jour.

Règle d'écran : langage courant uniquement, jamais de jargon cabalistique.
"""

from __future__ import annotations

import difflib
import os
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

import config as _config
import providers
from runtime import ModeleAPI, ModeleCLI, ModeleError, ModeleSimule

EFFORTS_VALIDES: tuple[str, ...] = ("", "none", "low", "medium", "high", "xhigh", "max")


@dataclass(frozen=True)
class CommandeDef:
    """Définition d'une commande slash du registre."""

    nom: str
    categorie: str
    description: str
    aliases: tuple[str, ...] = ()
    usage: str = ""


REGISTRE_COMMANDES: tuple[CommandeDef, ...] = (
    # Session
    CommandeDef("help", "Info", "Afficher toutes les commandes disponibles", ("aide", "?")),
    CommandeDef("clear", "Session", "Effacer l'écran et repartir sur une session neuve", ("new", "reset", "effacer")),
    CommandeDef("history", "Session", "Afficher l'historique des échanges de cette session", ("historique",)),
    CommandeDef("retry", "Session", "Relancer le dernier message envoyé", ("relancer",)),
    CommandeDef("undo", "Session", "Annuler le dernier échange et reprendre son texte", ("annuler",)),
    CommandeDef("save", "Session", "Exporter la conversation en fichier Markdown", ("sauver", "export"), "[fichier]"),
    CommandeDef("copy", "Session", "Copier la dernière réponse dans le presse-papiers", ("copier",)),
    CommandeDef("compress", "Session", "Compacter le contexte pour libérer de la place", ("compacter",)),
    # Modèle et affichage
    CommandeDef("modele", "Configuration", "Configurer fournisseur, clé API, modèle et effort (menu interactif)", ("model",), "[fournisseur:]<nom>"),
    CommandeDef("config", "Configuration", "Ouvrir l'assistant de configuration du modèle et des clés API", ("setup",)),
    CommandeDef("effort", "Configuration", "Changer le niveau d'effort de raisonnement", (), "[defaut|none|low|medium|high|xhigh|max]"),
    CommandeDef("theme", "Configuration", "Basculer ou choisir le thème (sombre / clair)", ("skin",), "[sombre|clair]"),
    CommandeDef("timestamps", "Configuration", "Afficher ou masquer l'heure [HH:MM] des messages", ("heures",)),
    # Inspection
    CommandeDef("status", "Info", "Afficher l'état de la session, du modèle et du contexte", ("statut",)),
    CommandeDef("context", "Info", "Afficher le détail de l'occupation du contexte", ("contexte",)),
    CommandeDef("tools", "Outils", "Lister les outils actifs de Golem", ("outils",)),
    CommandeDef("memory", "Outils", "Afficher les souvenirs enregistrés en mémoire", ("memoire",)),
    CommandeDef("diff", "Info", "Afficher les modifications Git du dossier courant", ()),
    # Système
    CommandeDef("update", "Système", "Mettre Golem à jour depuis GitHub sans toucher aux données", ()),
    CommandeDef("version", "Système", "Afficher la version de Golem", ()),
    CommandeDef("quit", "Système", "Sauvegarder et quitter Golem", ("exit", "quitter")),
)

_PAR_NOM: dict[str, CommandeDef] = {}
for _cmd in REGISTRE_COMMANDES:
    _PAR_NOM[_cmd.nom] = _cmd
    for _al in _cmd.aliases:
        _PAR_NOM[_al] = _cmd


def normaliser_nom_commande(nom: str) -> str:
    return nom.strip().lower().lstrip("/").replace("_", "-")


def trouver_commande(nom: str) -> Optional[CommandeDef]:
    return _PAR_NOM.get(normaliser_nom_commande(nom))


def analyser_commande_slash(texte: str) -> Optional[tuple[str, str]]:
    """Détecte si `texte` est une commande interne (slash ou `golem update`).

    Retourne `(nom_canonique_ou_brut, arguments)` ou `None` si c'est un
    message normal à envoyer au modèle IA.
    """
    brut = texte.strip()
    if not brut:
        return None
    normalise = " ".join(brut.lower().split())
    if normalise in {"golem update", "golem --update"}:
        return ("update", "")
    if not brut.startswith("/"):
        return None
    morceaux = brut[1:].split(None, 1)
    if not morceaux:
        return ("help", "")
    nom_brut = normaliser_nom_commande(morceaux[0])
    args = morceaux[1].strip() if len(morceaux) > 1 else ""
    trouvee = trouver_commande(nom_brut)
    return (trouvee.nom if trouvee else nom_brut, args)


def suggerer_commandes(nom_inconnu: str) -> list[str]:
    """Propose jusqu'à 3 noms de commandes proches en cas de faute de frappe."""
    cles = sorted(_PAR_NOM.keys())
    return difflib.get_close_matches(normaliser_nom_commande(nom_inconnu), cles, n=3, cutoff=0.55)


def texte_aide() -> str:
    """Rend le tableau complet d'aide en Markdown simple."""
    par_cat: dict[str, list[CommandeDef]] = {}
    for cmd in REGISTRE_COMMANDES:
        par_cat.setdefault(cmd.categorie, []).append(cmd)
    lignes = ["**Commandes disponibles** (aussi : `golem update`)", ""]
    for cat, cmds in par_cat.items():
        lignes.append(f"**{cat}**")
        for c in cmds:
            usage = f" {c.usage}" if c.usage else ""
            alias_txt = f" *(alias : {', '.join('/' + a for a in c.aliases)})*" if c.aliases else ""
            lignes.append(f"- `/{c.nom}{usage}` : {c.description}{alias_txt}")
        lignes.append("")
    return "\n".join(lignes).strip()


def lister_modeles_agy() -> list[str]:
    """Lit les modèles proposés par `agy models` si `agy` est disponible."""
    if not shutil.which("agy"):
        return []
    try:
        res = subprocess.run(
            ["agy", "models"], capture_output=True, text=True, timeout=5, check=False
        )
        if res.returncode != 0:
            return []
        noms = []
        for ln in res.stdout.splitlines():
            parts = ln.strip().split("\t")
            if parts and parts[0]:
                noms.append(parts[0].strip())
        return noms
    except Exception:
        return []


def normaliser_effort(valeur: str) -> Optional[str]:
    """Normalise un nom d'effort ou renvoie None si invalide."""
    v = valeur.strip().lower()
    if v in {"", "defaut", "défaut", "default", "auto"}:
        return ""
    if v in EFFORTS_VALIDES:
        return v
    return None


def construire_nouveau_modele(
    spec: str,
    fournisseur_courant: str = "",
    *,
    effort: str = "",
    base_url: str = "",
    cle_api: str = "",
    dossier_data: Optional[Path] = None,
) -> tuple[object, str, str]:
    """Construit un nouveau modèle à chaud depuis `/modele` ou l'assistant interactif.

    Retourne `(objet_modele, nom_modele, id_fournisseur)`.
    Lève `ModeleError` si la configuration est invalide ou s'il manque une clé.
    """
    if dossier_data is not None:
        _config.charger_env(dossier_data)

    cible = spec.strip()
    if not cible:
        raise ModeleError("préciser un nom de modèle, ex. `/modele gemini-4-neon-low`")

    if cible.lower() in {"simule", "simulé"}:
        return (
            ModeleSimule(["FIN: Mode simulé actif (hors ligne)."]),
            "simulé",
            "simule",
        )

    fournisseur_id = fournisseur_courant or "antigravity-cli"
    modele_nom = cible

    # Syntaxe explicite `fournisseur:nom-du-modele` (ex. `openrouter:openai/gpt-4o`)
    if ":" in cible:
        gauche, droite = cible.split(":", 1)
        if gauche.strip() in providers.REGISTRE and droite.strip():
            fournisseur_id = gauche.strip()
            modele_nom = droite.strip()

    try:
        fournisseur = providers.resoudre(fournisseur_id)
    except KeyError as exc:
        raise ModeleError(
            f"fournisseur inconnu : {fournisseur_id} (disponibles : {', '.join(providers.noms())})"
        ) from exc

    if fournisseur.id == "simule":
        return (
            ModeleSimule(["FIN: Mode simulé actif (hors ligne)."]),
            modele_nom or "simulé",
            "simule",
        )

    if fournisseur.commande:
        return (
            ModeleCLI(
                commande=[fournisseur.commande],
                model=modele_nom,
                effort=effort,
            ),
            modele_nom,
            fournisseur.id,
        )

    secret = cle_api.strip() or providers.cle(fournisseur) or providers.jeton(fournisseur)
    if not secret and not fournisseur.cle_optionnelle:
        envs = ", ".join(fournisseur.envs) if fournisseur.envs else fournisseur.jeton
        raise ModeleError(
            f"{fournisseur.etiquette} : clé ou jeton manquant ({envs}). "
            "Tape /modele pour le saisir dans l'assistant."
        )
    if not secret and fournisseur.cle_optionnelle:
        secret = "local"

    url_finale = base_url.strip() or fournisseur.base_url
    if not url_finale:
        raise ModeleError(f"{fournisseur.etiquette} : adresse URL manquante")

    return (
        ModeleAPI(
            base_url=url_finale,
            model=modele_nom,
            api_key=secret,
            max_tokens=8000,
            protocole=fournisseur.protocole,
            agent=fournisseur.agent,
            effort=effort,
        ),
        modele_nom,
        fournisseur.id,
    )


def copier_presse_papiers(texte: str) -> tuple[bool, str]:
    """Copie un texte dans le presse-papiers du système (macOS / Linux)."""
    for cmd in (["pbcopy"], ["wl-copy"], ["xclip", "-selection", "clipboard"]):
        if shutil.which(cmd[0]):
            try:
                subprocess.run(cmd, input=texte, text=True, check=True, timeout=5)
                return True, f"Dernière réponse copiée ({len(texte)} caractères)."
            except Exception as exc:
                return False, f"échec de la copie : {exc}"
    return False, "aucun utilitaire de presse-papiers trouvé (pbcopy / xclip / wl-copy)"


def lire_diff_git(dossier: Path | None = None) -> str:
    """Retourne un résumé court de `git status -s` et `git diff --stat`."""
    cible = str(dossier or Path.cwd())
    try:
        st = subprocess.run(
            ["git", "-C", cible, "status", "-s"],
            capture_output=True, text=True, timeout=5, check=False,
        )
        if st.returncode != 0:
            return "Ce dossier n'est pas un dépôt Git."
        statut = st.stdout.strip()
        if not statut:
            return "Dépôt Git propre : aucune modification en cours."
        df = subprocess.run(
            ["git", "-C", cible, "diff", "--stat"],
            capture_output=True, text=True, timeout=5, check=False,
        )
        blocs = ["**État Git (`git status -s`)**", f"```\n{statut}\n```"]
        if df.stdout.strip():
            blocs.extend(["**Résumé des diffs**", f"```\n{df.stdout.strip()}\n```"])
        return "\n".join(blocs)
    except Exception as exc:
        return f"Impossible de lire Git : {exc}"


def exporter_conversation(
    historique: list[dict],
    dossier_data: Path,
    cible: str = "",
) -> Path:
    """Exporte l'historique du salon en fichier Markdown lisible."""
    if cible.strip():
        chemin = Path(cible.strip()).expanduser()
        if not chemin.is_absolute():
            chemin = dossier_data / chemin
    else:
        dossier_conv = dossier_data / "conversations"
        dossier_conv.mkdir(parents=True, exist_ok=True)
        chemin = dossier_conv / f"{datetime.now():%Y-%m-%d-%H%M%S}.md"
    chemin.parent.mkdir(parents=True, exist_ok=True)

    lignes = [f"# Conversation Golem ({datetime.now():%Y-%m-%d %H:%M})", ""]
    for entree in historique:
        kind = entree.get("type")
        heure = f" [{entree['heure']}]" if entree.get("heure") else ""
        if kind == "utilisateur":
            lignes.append(f"## Toi{heure}\n\n{entree.get('texte', '')}\n")
        elif kind == "reponse":
            lignes.append(f"## Golem{heure}\n\n{entree.get('texte', '')}\n")
        elif kind == "outils":
            lignes.append(f"### Outils ({len(entree.get('actions', []))} action(s))\n")
            for a in entree.get("actions", []):
                lignes.append(f"- **{a.get('vase', '')}** : {a.get('resultat', '')}")
            lignes.append("")
    chemin.write_text("\n".join(lignes), encoding="utf-8")
    return chemin


def compacter_observations(boucle, garder: int = 3) -> tuple[int, int]:
    """Réduit les anciennes observations de la boucle pour libérer du contexte."""
    obs = getattr(boucle, "_observations", None)
    if not isinstance(obs, list):
        return 0, 0
    avant = len(obs)
    if avant <= garder:
        return avant, avant
    boucle._observations = obs[-garder:]
    return avant, len(boucle._observations)
