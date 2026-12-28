#!/usr/bin/env python3
"""
Registre complet des commandes slash de Golem (aligné sur `hermes_cli/commands.py`).
====================================================================================

Source unique pour l'aide (`/help [filtre]`), la palette interactive (`/palette`,
`Ctrl+P`), la résolution d'alias (FR et EN), la configuration du modèle et de
l'effort (`/modele`, `/reasoning`, `/effort`, `/config`, `/fast`, `/personality`),
la gestion de session (`/new`, `/resume`, `/title`, `/branch`, `/rewind`, `/undo`,
`/retry`, `/save`, `/stop`, `/btw`, `/queue`, `/goal`, `/plan`, `/review`,
`/refine`, `/backup`, `/worktree`), les outils et skills (`/tools`, `/memory`,
`/skills`, `/mcp`, `/init`, `/learn`), et l'inspection (`/status`, `/context`,
`/usage`, `/insights`, `/diff`, `/debug`, `/profile`, `/update`, `/version`).

Règle d'écran : langage courant uniquement, jamais de jargon cabalistique.
"""

from __future__ import annotations

import difflib
import html as _html
import json
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import config as _config
import providers
from rappel import Message, retablir, retrouver
from runtime import VERSION, Modele, ModeleAPI, ModeleCLI, ModeleError, ModeleSimule, empreinte_demande

EFFORTS_VALIDES: tuple[str, ...] = (
    "",
    "none",
    "minimal",
    "low",
    "medium",
    "high",
    "xhigh",
    "max",
)

PERSONNALITES: dict[str, str] = {
    "defaut": "",
    "concis": "Réponds toujours de manière ultra concise : verdict d'abord, zéro remplissage.",
    "direct": "Parle franchement, sans formules molles, avec des choix tranchés et des actions concrètes.",
    "architecte": "Analyse toujours l'architecture, les risques, les cas limites et les tests avant de conclure.",
    "pedagogue": "Explique chaque concept simplement, avec des mots du quotidien et des exemples courts.",
    "critique": "Challenge les hypothèses, repère les failles logiques et propose toujours une meilleure alternative.",
}


@dataclass(frozen=True)
class CommandeDef:
    """Définition d'une commande slash du registre."""

    nom: str
    categorie: str
    description: str
    aliases: tuple[str, ...] = ()
    usage: str = ""


REGISTRE_COMMANDES: tuple[CommandeDef, ...] = (
    # ── Session & Flux ───────────────────────────────────────────
    CommandeDef("new", "Session", "Sauvegarder et démarrer une nouvelle session", ("clear", "reset", "effacer"), "[titre]"),
    CommandeDef("resume", "Session", "Lister ou reprendre une session précédente", ("sessions", "reprendre"), "[numéro|nom|search <mot>]"),
    CommandeDef("title", "Session", "Donner ou afficher le titre de cette session", ("titre",), "[nom]"),
    CommandeDef("branch", "Session", "Dupliquer cette session pour explorer une autre piste", ("fork",), "[nom]"),
    CommandeDef("history", "Session", "Afficher l'historique des échanges de cette session", ("historique",)),
    CommandeDef("retry", "Session", "Relancer le dernier message envoyé", ("relancer",)),
    CommandeDef("undo", "Session", "Annuler les N derniers échanges et reprendre le texte", ("annuler",), "[N]"),
    CommandeDef("rewind", "Session", "Revenir au message numéro N pour le modifier et le renvoyer", (), "[N]"),
    CommandeDef("save", "Session", "Exporter la conversation en Markdown, JSON ou HTML", ("sauver", "export"), "[md|json|html] [fichier]"),
    CommandeDef("copy", "Session", "Copier la dernière réponse (ou la n° N) dans le presse-papiers", ("copier",), "[N]"),
    CommandeDef("compress", "Session", "Compacter le contexte pour libérer de la place", ("compact", "compacter"), "[N | --preview]"),
    CommandeDef("stop", "Session", "Arrêter la suite du tour. Un geste déjà engagé peut aboutir", ("cancel",)),
    CommandeDef("btw", "Session", "Poser une question rapide sans toucher au fil principal", (), "<question>"),
    CommandeDef("queue", "Session", "Mettre un message en file d'attente pour la suite", ("q",), "[message|list|clear]"),
    CommandeDef("goal", "Session", "Fixer un objectif durable suivi dans l'en-tête", ("objectif",), "[texte|show|clear]"),
    CommandeDef("plan", "Session", "Rédiger un plan Markdown dans data/plans/ sans rien exécuter", (), "<tâche>"),
    CommandeDef("review", "Session", "Relire de façon critique le travail ou le diff Git courant", (), "[consignes]"),
    CommandeDef("refine", "Session", "Extraire les leçons de cette conversation en mémoire", (), "[focus]"),
    CommandeDef("backup", "Session", "Créer, lister ou restaurer une sauvegarde de data/", ("snapshot",), "[create [nom]|list|restore <id>]"),
    CommandeDef("worktree", "Session", "Lister, créer ou nettoyer les worktrees Git", (), "[list|new <nom>|prune]"),
    CommandeDef("redraw", "Session", "Rafraîchir intégralement l'affichage du terminal", ()),
    # ── Configuration (Hermès Agent complet) ─────────────────────
    CommandeDef("modele", "Configuration", "Ouvrir l'assistant interactif fournisseur, clé API, modèle et effort", ("model",), "[fournisseur:]<nom>"),
    CommandeDef("config", "Configuration", "Configurer le modèle (ou /config show pour voir tous les réglages)", ("setup",), "[show]"),
    CommandeDef("reasoning", "Configuration", "Choisir l'effort de raisonnement (menu interactif si vide)", ("effort",), "[defaut|none|minimal|low|medium|high|xhigh|max]"),
    CommandeDef("fast", "Configuration", "Activer ou couper le mode rapide (réponse directe)", (), "[on|off|status]"),
    CommandeDef("personality", "Configuration", "Choisir le style de réponse de Golem", ("personnalite",), "[defaut|concis|direct|architecte|pedagogue|critique|<texte>]"),
    CommandeDef("theme", "Configuration", "Basculer ou choisir le thème (sombre / clair)", ("skin",), "[sombre|clair]"),
    CommandeDef("timestamps", "Configuration", "Afficher ou masquer l'heure [HH:MM] des messages", ("ts", "heures"), "[on|off|status]"),
    CommandeDef("statusbar", "Configuration", "Afficher ou masquer les barres d'état haut et bas", ("sb",), "[on|off|status]"),
    CommandeDef("verbose", "Configuration", "Régler le détail affiché pour les outils (off / normal / verbose)", (), "[off|normal|verbose]"),
    CommandeDef("approvals", "Configuration", "Régler la validation des commandes sensibles (manual / smart / off)", (), "[manual|smart|off]"),
    CommandeDef("yolo", "Configuration", "Basculer le mode autonome sans confirmation (approvals off)", ()),
    CommandeDef("reload", "Configuration", "Recharger data/.env et data/config.json à chaud", ()),
    # ── Outils, Mémoire & Compétences ────────────────────────────
    CommandeDef("tools", "Outils", "Lister, activer ou désactiver les outils de Golem", ("outils",), "[list|enable <nom>|disable <nom>]"),
    CommandeDef("memory", "Outils", "Lire ou enrichir la mémoire enregistrée", ("memoire",), "[list|add <souvenir>]"),
    CommandeDef("skills", "Outils", "Lister, chercher ou lire les skills locaux disponibles", (), "[list|search <mot>|show <nom>]"),
    CommandeDef("mcp", "Outils", "Afficher les serveurs MCP configurés dans data/mcp.json", (), "[list|status]"),
    CommandeDef("init", "Outils", "Générer un squelette AGENTS.md pour le dossier courant", (), "[notes]"),
    CommandeDef("learn", "Outils", "Enregistrer une nouvelle procédure réutilisable dans data/skills/", (), "<nom> [description]"),
    # ── Info, Palette & Système ──────────────────────────────────
    CommandeDef("palette", "Info", "Ouvrir la palette interactive de toutes les commandes (Ctrl+P)", ("p",)),
    CommandeDef("help", "Info", "Afficher les commandes disponibles (filtrable par mot-clé)", ("aide", "?"), "[filtre]"),
    CommandeDef("status", "Info", "Afficher l'état complet : modèle, effort, session, réglages", ("statut",)),
    CommandeDef("context", "Info", "Afficher le détail de l'occupation du contexte", ("ctx", "contexte")),
    CommandeDef("usage", "Info", "Afficher les statistiques de la session en cours", ()),
    CommandeDef("insights", "Info", "Afficher le bilan de tes sessions enregistrées", ()),
    CommandeDef("diff", "Info", "Afficher les modifications Git (courant, staged ou stat)", (), "[staged|all|--stat]"),
    CommandeDef("debug", "Info", "Afficher le diagnostic système et fournisseurs (sans aucune clé)", ()),
    CommandeDef("profile", "Info", "Afficher le dossier de données privé et le profil actif", ()),
    CommandeDef("update", "Système", "Mettre Golem à jour depuis GitHub sans toucher aux données", ()),
    CommandeDef("version", "Système", "Afficher la version de Golem", ("v",)),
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


def _fil_ancien(historique: list[dict], fil: list | None) -> tuple[list, list, bool]:
    """Sans repères enregistrés, une relance exige les deux côtés de la paire."""
    derniere = None
    directe = False
    candidats = []
    for i, entree in enumerate(historique):
        if entree.get("ephemere"):
            continue
        genre = entree.get("type")
        texte = entree.get("texte", "")
        if genre == "utilisateur":
            directe = bool(texte) and analyser_commande_slash(texte) is None
            if directe:
                derniere = texte
        elif genre in {"inacheve", "erreur"}:
            directe = False
        elif genre == "reponse":
            candidats.append((i, derniere, texte, directe))
            directe = False

    directs = [c for c in candidats if c[3]]
    if fil is None:
        # Aucune preuve du destinataire d'une ancienne relance par la seule
        # présence de /retry, ni d'une réponse isolée issue de la palette.
        fil = []
        for _, question, reponse, _ in directs:
            fil.extend([{"role": "user", "content": question},
                        {"role": "assistant", "content": reponse}])
        return fil, [c[0] for c in directs], len(directs) != len(candidats)

    # Une sauvegarde ancienne peut omettre les relances de la palette.
    # Comparer les suffixes entiers, sans chercher une réponse par son texte.
    taille = len(fil) // 2

    def aligner(liste):
        if len(liste) < taille:
            return []
        positions = []
        for n, (pos, question, reponse, _) in enumerate(liste[-taille:]):
            paire = [{"role": "user", "content": question},
                     {"role": "assistant", "content": reponse}]
            positions.append(pos if fil[2 * n:2 * n + 2] == paire else None)
        return positions

    positions = aligner(candidats)
    if None in positions:
        simples = aligner(directs)
        if simples and None not in simples:
            return fil, simples, True
    return fil, positions, False


def restaurer_fil(historique: list[dict], fil: list | None,
                  positions: list | None) -> tuple[list[dict], list[int], bool]:
    """Relie chaque paire conservée à la position de sa réponse dans le salon.

    Une liste vide fait foi, même si d'anciens échanges restent visibles.
    Le booléen signale des liens incertains à expliquer à l'utilisateur.
    """
    if fil == []:
        return [], [], False
    if fil is not None and (not isinstance(fil, list) or len(fil) % 2):
        return [], [], True
    incertain = False
    if positions is None:
        fil, positions, incertain = _fil_ancien(historique, fil)
    if fil is None or not isinstance(positions, list) or len(positions) * 2 != len(fil):
        return [], [], True
    retenu, indices = [], []
    for n, pos in enumerate(positions):
        demande, reponse = fil[2 * n:2 * n + 2]
        if (type(pos) is not int or not 0 <= pos < len(historique)
                or (indices and pos <= indices[-1])
                or historique[pos].get("type") != "reponse" or historique[pos].get("ephemere")
                or not isinstance(demande, dict) or demande.get("role") != "user"
                or not isinstance(demande.get("content"), str) or not demande["content"]
                or not isinstance(reponse, dict) or reponse.get("role") != "assistant"
                or not reponse.get("content") or reponse["content"] != historique[pos].get("texte")):
            incertain = True
            continue
        indices.append(pos)
        retenu.extend([{"role": "user", "content": demande["content"]},
                       {"role": "assistant", "content": reponse["content"]}])
    return retenu, indices, incertain


def marquer_annulation(demandes: list[tuple[int, dict]], position: int) -> None:
    messages = [Message(i, e["texte"]) for i, e in demandes]
    retablis = retablir(messages, position)
    for i, entree in demandes:
        if i in retablis:
            entree["retabli"] = True


def compacter_attentes(historique: list[dict], garder: int) -> int:
    """Écarter les anciennes demandes refusées du contexte ordinaire."""
    coupes = 0
    clos = set()
    for e in reversed(historique):
        if e.get("ephemere"):
            continue
        rang = e.get("origine")
        if e.get("type") == "reponse":
            if type(rang) is int:
                clos.add(rang)
        elif e.get("type") == "inacheve" and e.get("rejet") and type(rang) is int:
            if rang in clos or e.get("hors_fil"):
                continue
            clos.add(rang)
            if garder <= 0:
                e["hors_fil"] = True
                coupes += 1
        else:
            continue
        garder -= 1
    return coupes


def fil_du_salon(historique: list[dict], fil: list[dict], positions: list[int],
                 origine: Optional[int], incertains: set[str]) -> list[dict]:
    """Joindre aux paires validées les messages restés sans réponse valable.

    Seul le numéro de l'entrée relie une relance à sa demande. Ni un texte
    identique, ni une question annexe ne clôt une autre demande du salon.
    """
    if len(positions) * 2 != len(fil):
        raise ValueError("Impossible de retrouver les échanges du salon actif.")
    paires = {pos: fil[2 * i:2 * i + 2] for i, pos in enumerate(positions)}
    attentes: dict[int, tuple[int, str]] = {}
    departs: set[int] = set()
    interrompus: set[int] = set()
    for pos, entree in enumerate(historique):
        rang = entree.get("origine")
        # Dans les anciens salons seule une paire directement adjacente
        # permet ici de rattacher une réponse à son auteur.
        if ("origine" not in entree and entree.get("type") == "reponse"
                and pos and historique[pos - 1].get("type") == "utilisateur"):
            rang = pos - 1
        if (type(rang) is not int or not 0 <= rang < pos or rang == origine
                or entree.get("ephemere")):
            continue
        if entree.get("type") == "reponse":
            interrompus.discard(rang)
            departs.add(rang)
            attentes.pop(rang, None)
        elif entree.get("type") == "inacheve" and entree.get("rejet"):
            interrompus.discard(rang)
            departs.add(rang)
            avis = entree.get("avis")
            if isinstance(avis, str) and avis:
                attentes[rang] = pos, avis
        elif entree.get("type") == "inacheve":
            interrompus.add(rang)
    if origine is not None:
        messages = [Message(i, e["texte"], e.get("retabli") is True, i in interrompus)
                    for i, e in enumerate(historique)
                    if i != origine and e.get("type") == "utilisateur" and not e.get("ephemere")
                    and isinstance(e.get("texte"), str) and e["texte"].strip()
                    and analyser_commande_slash(e["texte"]) is None
                    and (i in departs or i in interrompus or empreinte_demande(e["texte"]) in incertains)]
        rangs = retrouver(historique[origine]["texte"], messages, incertains)
        if rangs is not None:
            projection = []
            for rang in rangs:
                projection.append({"role": "user", "content": historique[rang]["texte"]})
                if rang in attentes:
                    projection.append({"role": "assistant", "content": attentes[rang][1]})
            return projection
    for rang, (pos, avis) in attentes.items():
        demande = historique[rang]
        texte = demande.get("texte")
        if (demande.get("type") == "utilisateur" and not demande.get("ephemere")
                and isinstance(texte, str) and texte and analyser_commande_slash(texte) is None):
            if historique[pos].get("hors_fil") and (origine is None or not Message(
                    rang, texte).meme_sujet(Message(origine, historique[origine]["texte"]))):
                continue
            paires[pos] = [{"role": "user", "content": texte},
                           {"role": "assistant", "content": avis}]
    return [message for pos in sorted(paires) for message in paires[pos]]


def suggerer_commandes(nom_inconnu: str) -> list[str]:
    """Propose jusqu'à 3 noms de commandes proches en cas de faute de frappe."""
    cles = sorted(_PAR_NOM.keys())
    return difflib.get_close_matches(normaliser_nom_commande(nom_inconnu), cles, n=3, cutoff=0.55)


def texte_aide(filtre: str = "") -> str:
    """Rend le tableau complet d'aide en Markdown simple, filtrable par mot."""
    terme = filtre.strip().lower()
    par_cat: dict[str, list[CommandeDef]] = {}
    for cmd in REGISTRE_COMMANDES:
        if terme:
            botte = " ".join([cmd.nom, cmd.categorie, cmd.description, *cmd.aliases]).lower()
            if terme not in botte:
                continue
        par_cat.setdefault(cmd.categorie, []).append(cmd)

    if not par_cat:
        return f"Aucune commande ne correspond à `{filtre}`. Tape `/palette` (ou `Ctrl+P`) pour tout parcourir."

    en_tete = (
        f"**Commandes correspondant à `{filtre}`**"
        if terme
        else "**Commandes disponibles** (raccourci rapide : `Ctrl+P` ou `/palette` · aussi : `golem update`)"
    )
    lignes = [en_tete, ""]
    for cat, cmds in par_cat.items():
        lignes.append(f"**{cat}**")
        for c in cmds:
            usage = f" {c.usage}" if c.usage else ""
            alias_txt = f" *(alias : {', '.join('/' + a for a in c.aliases)})*" if c.aliases else ""
            lignes.append(f"- `/{c.nom}{usage}` : {c.description}{alias_txt}")
        lignes.append("")
    return "\n".join(lignes).strip()


def normaliser_effort(valeur: str) -> Optional[str]:
    """Normalise un nom d'effort ou renvoie None si invalide."""
    v = valeur.strip().lower()
    if v in {"", "defaut", "défaut", "default", "auto", "off"}:
        return ""
    if v == "ultra":
        return "max"
    if v in EFFORTS_VALIDES:
        return v
    return None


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


def construire_nouveau_modele(
    spec: str,
    fournisseur_courant: str = "",
    *,
    effort: str = "",
    base_url: str = "",
    cle_api: str = "",
    dossier_data: Optional[Path] = None,
    max_tokens: Optional[int] = 8000,
) -> tuple[Modele, str, str]:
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

    effort_eff = "low" if effort == "minimal" else effort

    if fournisseur.commande:
        return (
            ModeleCLI(
                commande=[fournisseur.commande],
                model=modele_nom,
                effort=effort_eff,
                max_tokens=max_tokens,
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
            max_tokens=max_tokens,
            protocole=fournisseur.protocole,
            agent=fournisseur.agent,
            effort=effort_eff,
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
                return True, f"Réponse copiée ({len(texte)} caractères)."
            except Exception as exc:
                return False, f"échec de la copie : {exc}"
    return False, "aucun utilitaire de presse-papiers trouvé (pbcopy / xclip / wl-copy)"


def lire_diff_git(dossier: Path | None = None, mode: str = "") -> str:
    """Retourne l'état Git et le diff (`staged`, `all`, `--stat` ou résumé)."""
    cible = str(dossier or Path.cwd())
    m = mode.strip().lower()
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

        cmd_diff = ["git", "-C", cible, "diff"]
        if m == "staged":
            cmd_diff.append("--cached")
        elif m == "all":
            cmd_diff.append("HEAD")
        else:
            cmd_diff.append("--stat")

        df = subprocess.run(cmd_diff, capture_output=True, text=True, timeout=5, check=False)
        corps = df.stdout.strip()
        if len(corps) > 3500:
            corps = corps[:3500] + "\n… (tronqué)"
        blocs = ["**État Git (`git status -s`)**", f"```\n{statut}\n```"]
        if corps:
            titre_df = "**Diff complet**" if m in {"staged", "all"} else "**Résumé des diffs**"
            blocs.extend([titre_df, f"```diff\n{corps}\n```"])
        return "\n".join(blocs)
    except Exception as exc:
        return f"Impossible de lire Git : {exc}"


def gerer_worktree(dossier: Path | None = None, args: str = "") -> str:
    """Liste, crée ou nettoie des worktrees Git du dossier courant."""
    cible = str(dossier or Path.cwd())
    morceaux = args.strip().split()
    action = morceaux[0].lower() if morceaux else "list"
    try:
        if action == "list":
            res = subprocess.run(
                ["git", "-C", cible, "worktree", "list"],
                capture_output=True, text=True, timeout=5, check=False,
            )
            if res.returncode != 0:
                return "Ce dossier n'est pas un dépôt Git."
            return "**Worktrees Git**\n```\n" + (res.stdout.strip() or "(aucun)") + "\n```"
        if action == "prune":
            cmd = ["git", "-C", cible, "worktree", "prune", "-v"]
            if "--dry-run" in morceaux:
                cmd.append("--dry-run")
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=False)
            sortie = (res.stdout + res.stderr).strip() or "Aucun worktree obsolète à nettoyer."
            return f"**Worktree prune**\n```\n{sortie}\n```"
        if action == "new" and len(morceaux) >= 2:
            nom = morceaux[1].strip()
            dest = Path(cible).parent / f"{Path(cible).name}-{nom}"
            res = subprocess.run(
                ["git", "-C", cible, "worktree", "add", "-b", nom, str(dest)],
                capture_output=True, text=True, timeout=15, check=False,
            )
            if res.returncode != 0:
                return f"Impossible de créer le worktree : {(res.stderr or res.stdout).strip()}"
            return f"Worktree créé sur la branche `{nom}` dans `{dest}`."
        return "Usage : `/worktree list`, `/worktree new <nom>`, ou `/worktree prune [--dry-run]`."
    except Exception as exc:
        return f"Erreur Git worktree : {exc}"


def exporter_conversation(
    historique: list[dict],
    dossier_data: Path,
    args: str = "",
) -> Path:
    """Exporte l'historique du salon en Markdown (`md`), `json` ou `html`."""
    morceaux = args.strip().split(None, 1)
    fmt = "md"
    cible = ""
    if morceaux:
        premier = morceaux[0].lower()
        if premier in {"md", "markdown", "json", "html"}:
            fmt = "md" if premier == "markdown" else premier
            cible = morceaux[1].strip() if len(morceaux) > 1 else ""
        else:
            cible = args.strip()
            ext = Path(cible).suffix.lower().lstrip(".")
            if ext in {"json", "html", "md"}:
                fmt = ext

    if cible:
        chemin = Path(cible).expanduser()
        if not chemin.is_absolute():
            chemin = dossier_data / chemin
    else:
        dossier_conv = dossier_data / "conversations"
        dossier_conv.mkdir(parents=True, exist_ok=True)
        chemin = dossier_conv / f"{datetime.now():%Y-%m-%d-%H%M%S}.{fmt}"
    chemin.parent.mkdir(parents=True, exist_ok=True)

    if fmt == "json":
        chemin.write_text(
            json.dumps(historique, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return chemin

    if fmt == "html":
        blocs = []
        for entree in historique:
            kind = entree.get("type")
            texte = _html.escape(str(entree.get("texte", "")))
            if kind == "utilisateur":
                blocs.append(f'<div class="msg user"><strong>Toi</strong><pre>{texte}</pre></div>')
            elif kind == "reponse":
                blocs.append(f'<div class="msg golem"><strong>Golem</strong><pre>{texte}</pre></div>')
        page = (
            "<!doctype html><html lang='fr'><head><meta charset='utf-8'>"
            "<title>Conversation Golem</title>"
            "<style>body{background:#121215;color:#e6e6ef;font-family:system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem}"
            ".msg{padding:1rem;border-radius:10px;margin-bottom:1rem;background:#191920;border:1px solid #2d2d3a}"
            ".user strong{color:#ff8204}.golem strong{color:#bb9af7}pre{white-space:pre-wrap;font-family:inherit}</style>"
            f"</head><body><h1>Conversation Golem ({datetime.now():%Y-%m-%d %H:%M})</h1>"
            + "\n".join(blocs)
            + "</body></html>\n"
        )
        chemin.write_text(page, encoding="utf-8")
        return chemin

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
    garder = max(0, int(garder))
    avant = len(obs)
    if avant <= garder:
        return avant, avant
    boucle._observations = [] if garder == 0 else obs[-garder:]
    return avant, len(boucle._observations)


def _taille_messages_fil(fil: list) -> int:
    return sum(len(str(m.get("content", ""))) for m in fil if isinstance(m, dict))


def apercu_compaction_contexte(boucle, garder: int = 3) -> dict[str, int]:
    """Calcule sans modifier ce que `/compress` retirerait du fil et des observations."""
    garder = max(0, int(garder))
    limite_msg = garder * 2
    fil = getattr(boucle, "_fil", None)
    fil_liste = fil if isinstance(fil, list) else []
    fil_avant = len(fil_liste)
    chars_avant = _taille_messages_fil(fil_liste)
    if fil_avant > limite_msg:
        retenu = [] if limite_msg == 0 else fil_liste[-limite_msg:]
        if retenu and isinstance(retenu[0], dict) and retenu[0].get("role") == "assistant" and len(retenu) > 1:
            retenu = retenu[1:]
    else:
        retenu = fil_liste
    obs = getattr(boucle, "_observations", None)
    obs_liste = obs if isinstance(obs, list) else []
    return {
        "garder": garder,
        "fil_avant": fil_avant,
        "fil_apres": len(retenu),
        "chars_avant": chars_avant,
        "chars_apres": _taille_messages_fil(retenu),
        "obs_avant": len(obs_liste),
        "obs_apres": min(len(obs_liste), garder),
    }


def compacter_contexte(boucle, garder: int = 3) -> dict[str, int | bool]:
    """Réduit réellement le fil transmis au modèle (et les observations) puis invalide la session chaude."""
    garder = max(0, int(garder))
    limite_msg = garder * 2
    fil = getattr(boucle, "_fil", None)
    fil_avant = len(fil) if isinstance(fil, list) else 0
    chars_avant = _taille_messages_fil(fil) if isinstance(fil, list) else 0
    fil_modifie = False
    if isinstance(fil, list) and fil_avant > limite_msg:
        retenu = [] if limite_msg == 0 else fil[-limite_msg:]
        if retenu and isinstance(retenu[0], dict) and retenu[0].get("role") == "assistant" and len(retenu) > 1:
            retenu = retenu[1:]
        boucle._fil = retenu
        fil_modifie = len(retenu) < fil_avant
    fil_apres = len(boucle._fil) if isinstance(getattr(boucle, "_fil", None), list) else 0
    chars_apres = _taille_messages_fil(boucle._fil) if isinstance(getattr(boucle, "_fil", None), list) else 0

    obs_avant, obs_apres = compacter_observations(boucle, garder=garder)

    session_reinitialisee = False
    if fil_modifie:
        modele = getattr(boucle, "modele", None)
        reconstruire = getattr(modele, "reconstruire_contexte", None)
        fermer = getattr(modele, "fermer", None)
        if callable(reconstruire):
            try:
                reconstruire()
                session_reinitialisee = True
            except Exception:
                pass
        elif callable(fermer):
            try:
                fermer()
                session_reinitialisee = True
            except Exception:
                pass

    return {
        "garder": garder,
        "fil_avant": fil_avant,
        "fil_apres": fil_apres,
        "chars_avant": chars_avant,
        "chars_apres": chars_apres,
        "obs_avant": obs_avant,
        "obs_apres": obs_apres,
        "fil_modifie": fil_modifie,
        "session_reinitialisee": session_reinitialisee,
    }


def lister_skills_locaux(dossier_data: Path, cwd: Path | None = None) -> list[dict[str, str]]:
    """Détecte les skills présents dans `data/skills/`, `.agents/skills/` ou `.claude/skills/`."""
    racines = [
        Path(dossier_data) / "skills",
        (cwd or Path.cwd()) / ".agents" / "skills",
        (cwd or Path.cwd()) / ".claude" / "skills",
    ]
    vus: set[str] = set()
    sortie: list[dict[str, str]] = []
    for racine in racines:
        if not racine.is_dir():
            continue
        for md in sorted(racine.glob("*/SKILL.md")):
            slug = md.parent.name
            if slug in vus:
                continue
            vus.add(slug)
            desc = ""
            try:
                for ln in md.read_text(encoding="utf-8", errors="replace").splitlines()[:25]:
                    if ln.lower().startswith("description:"):
                        desc = ln.split(":", 1)[1].strip().strip('"').strip("'")
                        break
            except OSError:
                pass
            sortie.append({"nom": slug, "description": desc or "(sans description)", "chemin": str(md)})
    return sortie


def lister_serveurs_mcp(dossier_data: Path) -> list[dict[str, Any]]:
    """Lit la liste des serveurs MCP déclarés dans `data/mcp.json` s'il existe."""
    chemin = Path(dossier_data) / "mcp.json"
    if not chemin.is_file():
        return []
    try:
        brut = json.loads(chemin.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    serveurs = brut.get("mcpServers") if isinstance(brut, dict) else None
    if not isinstance(serveurs, dict):
        return []
    sortie = []
    for nom, cfg in serveurs.items():
        if isinstance(cfg, dict):
            sortie.append({
                "nom": nom,
                "commande": cfg.get("command") or cfg.get("url") or "?",
                "actif": not bool(cfg.get("disabled", False)),
            })
    return sortie


def generer_rapport_debug(
    *,
    dossier_data: Path,
    fournisseur_id: str,
    modele_nom: str,
    effort: str,
    cfg: dict[str, Any],
) -> str:
    """Construit un rapport de diagnostic lisible, garanti sans aucune clé secrète."""
    prets = []
    non_prets = []
    for f in providers.REGISTRE.values():
        ok, detail = providers.est_pret(f)
        if ok:
            prets.append(f"`{f.id}` ({detail})")
        else:
            non_prets.append(f"`{f.id}`")
    cles_env = sorted(k for k in _config.charger_env(dossier_data).keys())
    return (
        f"**Diagnostic Golem ({VERSION})** *(aucune clé secrète affichée)*\n"
        f"- **Python :** `{platform.python_version()}` ({platform.system()} {platform.machine()})\n"
        f"- **Actif :** modèle `{modele_nom}` · fournisseur `{fournisseur_id or 'auto'}` · effort `{effort or 'défaut'}`\n"
        f"- **Dossier données :** `{dossier_data}`\n"
        f"- **Clés déclarées dans `data/.env` :** {', '.join(f'`{k}`' for k in cles_env) if cles_env else 'aucune'}\n"
        f"- **Fournisseurs prêts :** {', '.join(prets)}\n"
        f"- **Fournisseurs à configurer :** {', '.join(non_prets)}\n"
        f"- **Préférences `config.json` :** {', '.join(f'`{k}`' for k in sorted(cfg.keys())) if cfg else 'aucune'}"
    )
