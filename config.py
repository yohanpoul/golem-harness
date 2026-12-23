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
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

FICHIER_CONFIG = "config.json"
FICHIER_ENV = ".env"
DOSSIER_SESSIONS = "sessions"
DOSSIER_BACKUPS = "backups"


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
    return mettre_a_jour_config(
        dossier_data,
        fournisseur=fournisseur.strip(),
        modele=modele.strip(),
        effort=effort.strip(),
        base_url=base_url.strip(),
    )


def mettre_a_jour_config(dossier_data: Path, **champs: Any) -> Path:
    """Met à jour des champs quelconques dans `data/config.json` atomiquement."""
    dossier = Path(dossier_data)
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = chemin_config(dossier)
    existant = charger_config(dossier)
    existant.update(champs)
    tmp = chemin.with_name("config.json.tmp")
    tmp.write_text(
        json.dumps(existant, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, chemin)
    return chemin


# ── Gestion des sessions (`data/sessions/`) ──────────────────────

def _slug(texte: str) -> str:
    propre = re.sub(r"[^a-zA-Z0-9_-]+", "-", texte.strip().lower()).strip("-")
    return propre[:40] or "session"


def sauvegarder_session(
    dossier_data: Path,
    session_id: str,
    *,
    titre: str,
    historique: list[dict],
    meta: dict[str, Any] | None = None,
    fil: list[dict[str, str]] | None = None,
) -> Path:
    """Persiste une session de conversation dans `data/sessions/<id>.json`."""
    dossier = Path(dossier_data) / DOSSIER_SESSIONS
    dossier.mkdir(parents=True, exist_ok=True)
    sid = _slug(session_id)
    chemin = dossier / f"{sid}.json"
    charge = {
        "id": sid,
        "titre": titre.strip() or sid,
        "maj": datetime.now().isoformat(timespec="seconds"),
        "messages": len([e for e in historique if e.get("type") in {"utilisateur", "reponse"}]),
        "meta": dict(meta or {}),
        "historique": list(historique),
    }
    if fil is not None:
        charge["fil"] = [
            {"role": str(m.get("role", "")), "content": str(m.get("content", ""))}
            for m in fil
            if isinstance(m, dict) and m.get("role") and "content" in m
        ]
    tmp = chemin.with_name(f"{sid}.json.tmp")
    tmp.write_text(json.dumps(charge, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, chemin)
    return chemin


def lister_sessions(dossier_data: Path, filtre: str = "") -> list[dict[str, Any]]:
    """Liste les sessions sauvegardées, triées de la plus récente à la plus ancienne."""
    dossier = Path(dossier_data) / DOSSIER_SESSIONS
    if not dossier.is_dir():
        return []
    terme = filtre.strip().lower()
    resultats: list[dict[str, Any]] = []
    for f in sorted(dossier.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if not isinstance(data, dict):
            continue
        if terme:
            corps = (
                str(data.get("id", ""))
                + " "
                + str(data.get("titre", ""))
                + " "
                + " ".join(str(e.get("texte", "")) for e in data.get("historique", [])[:20])
            ).lower()
            if terme not in corps:
                continue
        resultats.append(data)
    return resultats


def charger_session(dossier_data: Path, cible: str) -> dict[str, Any] | None:
    """Charge une session par numéro (1..N), identifiant ou titre partiel."""
    sessions = lister_sessions(dossier_data)
    if not sessions:
        return None
    cle = cible.strip()
    if cle.isdigit():
        idx = int(cle) - 1
        if 0 <= idx < len(sessions):
            return sessions[idx]
    cle_bas = cle.lower()
    for s in sessions:
        if str(s.get("id", "")).lower() == cle_bas or str(s.get("titre", "")).lower() == cle_bas:
            return s
    for s in sessions:
        if cle_bas in str(s.get("id", "")).lower() or cle_bas in str(s.get("titre", "")).lower():
            return s
    return None


# ── Snapshots de sauvegarde (`data/backups/`) ────────────────────

def creer_backup(dossier_data: Path, label: str = "") -> Path:
    """Crée un snapshot des fichiers de `data/` dans `data/backups/<horodatage>`."""
    racine = Path(dossier_data)
    racine.mkdir(parents=True, exist_ok=True)
    horo = datetime.now().strftime("%Y%m%d-%H%M%S")
    nom = f"{horo}-{_slug(label)}" if label.strip() else horo
    dest = racine / DOSSIER_BACKUPS / nom
    dest.mkdir(parents=True, exist_ok=True)
    for item in racine.iterdir():
        if item.name == DOSSIER_BACKUPS or item.name.endswith(".tmp"):
            continue
        cible = dest / item.name
        if item.is_dir():
            shutil.copytree(item, cible, dirs_exist_ok=True)
        elif item.is_file():
            shutil.copy2(item, cible)
    return dest


def lister_backups(dossier_data: Path) -> list[dict[str, Any]]:
    """Liste les snapshots disponibles du plus récent au plus ancien."""
    racine = Path(dossier_data) / DOSSIER_BACKUPS
    if not racine.is_dir():
        return []
    sortie = []
    for d in sorted(racine.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if not d.is_dir():
            continue
        fichiers = [f for f in d.rglob("*") if f.is_file()]
        sortie.append({
            "id": d.name,
            "fichiers": len(fichiers),
            "octets": sum(f.stat().st_size for f in fichiers),
            "chemin": d,
        })
    return sortie


def restaurer_backup(dossier_data: Path, nom_id: str) -> tuple[bool, str]:
    """Restaure un snapshot (par numéro 1..N ou nom exact) sans effacer les autres backups."""
    backups = lister_backups(dossier_data)
    if not backups:
        return False, "aucune sauvegarde disponible"
    cible_b = None
    cle = nom_id.strip()
    if cle.isdigit():
        idx = int(cle) - 1
        if 0 <= idx < len(backups):
            cible_b = backups[idx]
    else:
        for b in backups:
            if b["id"] == cle or cle in b["id"]:
                cible_b = b
                break
    if cible_b is None:
        return False, f"sauvegarde introuvable : {nom_id}"

    racine = Path(dossier_data)
    source: Path = cible_b["chemin"]
    copies = 0
    for item in source.iterdir():
        dest = racine / item.name
        if item.is_dir():
            shutil.copytree(item, dest, dirs_exist_ok=True)
            copies += sum(1 for f in item.rglob("*") if f.is_file())
        elif item.is_file():
            shutil.copy2(item, dest)
            copies += 1
    return True, f"sauvegarde `{cible_b['id']}` restaurée ({copies} fichier(s))"
