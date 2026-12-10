#!/usr/bin/env python3
"""
Configuration privée de l'installation Golem (`data/config.json` et `data/.env`).
================================================================================

Même posture de compartimentation qu'Hermès Agent (`~/.hermes/config.yaml` +
`~/.hermes/.env`) :
- le code public ne contient jamais de clé ni de choix personnel ;
- `data/config.json` retient le fournisseur, le modèle, l'effort et l'URL
  choisis par l'utilisateur via `/modele` ou `/setup` ;
- `data/.env` (droits 0600 stricts) stocke les clés API saisies dans l'écran,
  jamais commitées et toujours préservées par `golem update`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

FICHIER_CONFIG = "config.json"
FICHIER_ENV = ".env"


def chemin_config(dossier_data: Path) -> Path:
    return Path(dossier_data) / FICHIER_CONFIG


def chemin_env(dossier_data: Path) -> Path:
    return Path(dossier_data) / FICHIER_ENV


def charger_env(dossier_data: Path, *, ecraser: bool = False) -> dict[str, str]:
    """Charge `data/.env` dans `os.environ` (sans écraser sauf si demandé)."""
    chemin = chemin_env(dossier_data)
    valeurs: dict[str, str] = {}
    if not chemin.is_file():
        return valeurs
    try:
        lignes = chemin.read_text(encoding="utf-8").splitlines()
    except OSError:
        return valeurs
    for brut in lignes:
        ligne = brut.strip()
        if not ligne or ligne.startswith("#") or "=" not in ligne:
            continue
        cle, valeur = ligne.split("=", 1)
        cle = cle.strip()
        valeur = valeur.strip().strip('"').strip("'")
        if not cle:
            continue
        valeurs[cle] = valeur
        if ecraser or not os.environ.get(cle):
            os.environ[cle] = valeur
    return valeurs


def enregistrer_secret_env(dossier_data: Path, nom_var: str, valeur: str) -> Path:
    """Enregistre ou met à jour une clé API dans `data/.env` (droits 0600)."""
    dossier = Path(dossier_data)
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = chemin_env(dossier)

    lignes_existantes: list[str] = []
    if chemin.is_file():
        try:
            lignes_existantes = chemin.read_text(encoding="utf-8").splitlines()
        except OSError:
            lignes_existantes = []

    propre = valeur.strip().replace("\n", "").replace("\r", "")
    nouvelle_ligne = f'{nom_var}="{propre}"'
    trouve = False
    sortie: list[str] = []
    for ln in lignes_existantes:
        if ln.strip().startswith(f"{nom_var}="):
            sortie.append(nouvelle_ligne)
            trouve = True
        else:
            sortie.append(ln)
    if not trouve:
        sortie.append(nouvelle_ligne)

    tmp = chemin.with_name(".env.tmp")
    tmp.write_text("\n".join(sortie) + "\n", encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, chemin)
    try:
        os.chmod(chemin, 0o600)
    except OSError:
        pass
    os.environ[nom_var] = propre
    return chemin


def charger_config(dossier_data: Path) -> dict[str, Any]:
    """Lit `data/config.json` (retourne un dict vide s'il n'existe pas)."""
    chemin = chemin_config(dossier_data)
    if not chemin.is_file():
        return {}
    try:
        brut = json.loads(chemin.read_text(encoding="utf-8"))
        return brut if isinstance(brut, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def enregistrer_config(
    dossier_data: Path,
    *,
    fournisseur: str,
    modele: str,
    effort: str = "",
    base_url: str = "",
) -> Path:
    """Sauvegarde atomiquement le choix de modèle par défaut dans `data/config.json`."""
    dossier = Path(dossier_data)
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = chemin_config(dossier)
    existant = charger_config(dossier)
    existant.update({
        "fournisseur": fournisseur.strip(),
        "modele": modele.strip(),
        "effort": effort.strip(),
        "base_url": base_url.strip(),
    })
    tmp = chemin.with_name("config.json.tmp")
    tmp.write_text(
        json.dumps(existant, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, chemin)
    return chemin
