#!/usr/bin/env python3
"""
Golem : l'écran de conversation (Version 4).
============================================

Le client en terminal du harnais :
- fond charbon neutre et accents violets (lisibles en sombre et en clair) ;
- séparation nette entre qui parle : flèche orange « ❯ » pour toi,
  rond violet « ● » pour Golem, zéro boîte autour du dialogue ;
- carte d'outils groupée par tour avec coloration des diffs (+/-) ;
- en-tête avec dossier, branche Git, outils, mémoires et jauge de contexte ;
- barre inférieure compacte avec modèle, statut et raccourcis.

La règle de fond (Yohan, 09/12/2026) : l'écran parle le langage courant.
La Kabbale est la source du code, pas le vocabulaire de l'utilisateur. Ni
vessel, ni deveikut, ni tikkun à l'écran : ces noms vivent dans le code ;
la personne qui discute reçoit des cartes d'outils lisibles, des réponses
rendues et une barre d'état sobre.

Textual est la seule dépendance. Sans elle, `golem.py` retombe sur le REPL
sobre de `_discuter` (rien n'est perdu).
"""

from __future__ import annotations

import functools
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, ClassVar, Iterator, Optional

if TYPE_CHECKING:
    from textual.binding import BindingType

try:
    from textual.app import App, ComposeResult
    from textual.binding import Binding
    from textual.containers import Horizontal, Vertical
    from textual.screen import ModalScreen
    from textual.widgets import Button, Input, OptionList, RichLog, Static, TextArea
    from textual.widgets.option_list import Option

    TEXTUAL = True
except ImportError:  # pas de Textual : le REPL sobre prend le relais
    if TYPE_CHECKING:
        raise
    App = object
    TEXTUAL = False

from runtime import AVIS_DOUBLON, ArretTour, BoucleAgent, ModeleAPI, ModeleCLI, ModeleError, empreinte_demande
import commandes as _cmd
import config as _config
import providers as _providers

VERSION = "v1.0"

# Les cinq vases, dits en langage courant.
ETIQUETTES_OUTILS = {
    "lire": "lecture",
    "ecrire": "écriture",
    "chercher": "recherche",
    "executer": "exécution",
    "deleguer": "délégation",
}

# Une ligne du journal de la boucle : « [tour 2] outil ecrire → … ».
_JOURNAL = re.compile(r"^\[tour (\d+)\]\s+(.*)$")

# Limite d'affichage d'une observation d'outil dans la carte.
_LIMITE_CARTE = 600

# Palettes officielles Version 4 (Sombre charbon/violet/orange + Clair).
PALETTES = {
    "sombre": {
        "bg": "#121215",
        "header": "#0c0c0f",
        "panel": "#191920",
        "border": "#2d2d3a",
        "text": "#e6e6ef",
        "text_user": "#fff7ed",
        "muted": "#9090a3",
        "dim": "#656578",
        "user": "#ff8204",
        "golem": "#bb9af7",
        "sec": "#7aa2f7",
        "ok": "#9ece6a",
        "ok_bg": "#152918",
        "err": "#f7768e",
        "err_bg": "#32151c",
        "path": "#ff9e64",
        "badge_bg": "#271f38",
        "badge_fg": "#bb9af7",
        "gauge_empty": "#2d2d3a",
    },
    "clair": {
        "bg": "#f7f7fa",
        "header": "#ededf3",
        "panel": "#ffffff",
        "border": "#d6d6e4",
        "text": "#181820",
        "text_user": "#1f1206",
        "muted": "#5c5c70",
        "dim": "#85859a",
        "user": "#d95f02",
        "golem": "#6d28d9",
        "sec": "#2563eb",
        "ok": "#15803d",
        "ok_bg": "#e7f7ec",
        "err": "#be123c",
        "err_bg": "#fdecef",
        "path": "#c2410c",
        "badge_bg": "#ede9fe",
        "badge_fg": "#5b21b6",
        "gauge_empty": "#d6d6e4",
    },
}


def etiquette_outil(nom: str) -> str:
    """Le nom d'un vase, dit en langage courant."""
    return ETIQUETTES_OUTILS.get(nom, nom)


def est_commande_update(texte: str) -> bool:
    """Reconnaît les commandes de mise à jour tapées dans la conversation."""
    normalise = " ".join(texte.strip().lower().split())
    return normalise in {"golem update", "/update", "golem --update"}


def analyser_journal(ligne: str) -> dict | None:
    """Décomposer une ligne du journal de la boucle en carte d'écran.

    Le journal parle le langage du client (runtime.py émet, cet analyse) :
    « demande au modèle », « le modèle répond », « outil écrire : … »,
    « fin acceptée », « contexte étendu ». Retourne None si la ligne n'est
    pas un événement d'écran.
    """
    match = _JOURNAL.match(ligne)
    if not match:
        return None
    tour, reste = match.groups()
    if reste.startswith("la fin est refusée") or reste == AVIS_DOUBLON:
        # Le rapport traduira le diagnostic en un seul avis vérifié.
        return None
    if (reste.startswith("demande au modèle")
            or reste.startswith("le modèle répond")
            or reste.startswith("fin acceptée")):
        return {"type": "reflexion", "tour": int(tour)}
    match = re.match(r"outil (\w+)( en échec)? [:→] (.*)$", reste, re.DOTALL)
    if match:
        return {
            "type": "outil",
            "tour": int(tour),
            "nom": match.group(1),          # le nom du vase, en clair
            "vase": etiquette_outil(match.group(1)),   # ce que le client voit
            "echec": bool(match.group(2)),
            "resultat": match.group(3),
        }
    if reste.startswith("contexte étendu"):
        return {
            "type": "note",
            "texte": "contexte étendu pour tenir la conversation",
        }
    return {"type": "note", "texte": reste}


def texte_rapport(rapport) -> str:
    """Le rapport d'une course, en langage courant (jamais cabalistique)."""
    if rapport.termine:
        return rapport.reponse or "(réponse vide)"
    texte = f"La course n'a pas abouti ({rapport.tours} tours) : {rapport.echec}"
    if rapport.debordement:
        texte += " ; contexte trop plein, relance après réparation."
    return texte


def detecter_branche_git(dossier: Path | None = None) -> str:
    """Renvoie le nom de la branche Git courante, ou chaîne vide hors dépôt."""
    cible = str(dossier or Path.cwd())
    try:
        res = subprocess.run(
            ["git", "-C", cible, "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        if res.returncode == 0:
            return res.stdout.strip()
    except Exception:
        pass
    return ""


def mesurer_contexte(boucle) -> dict[str, int]:
    """Mesure les textes locaux avant les transformations du prochain appel."""
    seuil = max(1, int(getattr(boucle, "seuil_debordement", 20000) or 20000))
    fil = getattr(boucle, "_fil", []) or []
    taille_fil = sum(
        len(str(m.get("content", ""))) for m in fil if isinstance(m, dict)
    )
    observations = getattr(boucle, "_observations", []) or []
    taille_obs = sum(len(str(o)) for o in observations)
    try:
        taille_base = len(boucle.prompt_constitution())
    except Exception:
        taille_base = 1200
    return {
        "seuil": seuil,
        "base": taille_base,
        "fil": taille_fil,
        "nb_fil": len(fil),
        "observations": taille_obs,
        "nb_observations": len(observations),
        "prochain_appel": taille_base + taille_fil,
    }


def decrire_limites(modele) -> str:
    """Ne pas confondre la jauge, la règle de départ et la place distante."""
    fenetre = getattr(modele, "fenetre", None)
    limite = (f"Limite locale de {fenetre.limite} unités, entrée et réponse comprises. "
              if fenetre is not None else "Aucun compteur de modèle configuré. ")
    if getattr(fenetre, "par_fichier", False):
        source = "le corps JSON" if isinstance(modele, ModeleAPI) else "les textes du programme"
        limite += f"Estimation par fichier sur {source}. "
    reserve = getattr(modele, "max_tokens", None)
    if isinstance(modele, ModeleAPI):
        if reserve is None and modele.protocole == "anthropic":
            reserve = 4096
        if reserve is not None:
            limite += f"Plafond de réponse demandé à l’API de {reserve} jetons. "
    if isinstance(modele, ModeleCLI):
        if fenetre is not None and reserve is not None:
            limite += f"Réserve locale de {reserve} unités. "
        limite += "Le programme gère sa propre sortie. "
    return limite + "Capacité réelle du modèle inconnue."


def calculer_pourcentage_contexte(boucle, *, inclure_observations: bool = True) -> int:
    """Estime le taux d'occupation du seuil local en caractères (1 à 100 %).

    Inclut la base système, le fil de conversation réellement renvoyé au modèle
    et, pendant un tour en cours (ou par défaut), les observations d'outils.
    """
    m = mesurer_contexte(boucle)
    total = m["prochain_appel"] + (m["observations"] if inclure_observations else 0)
    pct = int(round((total / m["seuil"]) * 100))
    return max(1, min(100, pct))


def construire_jauge_contexte(pct: int, palette: dict[str, str], largeur: int = 12) -> str:
    """Construit une jauge segmentée colorée en markup Rich (système/outils/mémoire/chat)."""
    remplis = max(1, min(largeur, int(round((pct / 100) * largeur))))
    couleurs = ["#58a6ff", palette["user"], palette["golem"], palette["ok"]]
    morceaux = []
    for i in range(largeur):
        if i < remplis:
            couleur = couleurs[min(len(couleurs) - 1, (i * len(couleurs)) // max(1, remplis))]
            morceaux.append(f"[{couleur}]█[/]")
        else:
            morceaux.append(f"[{palette['gauge_empty']}]░[/]")
    return f"[{palette['muted']}]contexte local {pct}%[/] " + "".join(morceaux)


def formater_ligne_action(vase: str, resultat: str, palette: dict[str, str],
                         *, echec: bool | None = None) -> str:
    """Formate une ligne d'action d'outil pour la carte groupée, avec diff coloré si présent."""
    from rich.markup import escape

    extrait = resultat.strip()
    if len(extrait) > _LIMITE_CARTE:
        extrait = extrait[:_LIMITE_CARTE] + "…"

    lignes = extrait.splitlines() or [""]
    premiere = escape(lignes[0])
    est_erreur = echec if echec is not None else premiere.lower().startswith(("erreur", "échec", "refus"))
    icone = f"[{palette['err']}]✗[/]" if est_erreur else f"[{palette['ok']}]✓[/]"
    tete = f"{icone} [b][{palette['text']}]{escape(vase)}[/][/] [{palette['muted']}]{premiere}[/]"

    if len(lignes) == 1:
        return tete

    suite = []
    for ln in lignes[1:9]:
        ech = escape(ln)
        if ln.startswith("+") and not ln.startswith("+++"):
            suite.append(f"    [{palette['ok']} on {palette['ok_bg']}]{ech}[/]")
        elif ln.startswith("-") and not ln.startswith("---"):
            suite.append(f"    [{palette['err']} on {palette['err_bg']}]{ech}[/]")
        else:
            suite.append(f"    [{palette['dim']}]{ech}[/]")
    if len(lignes) > 9:
        suite.append(f"    [{palette['dim']}]… (+{len(lignes) - 9} lignes)[/]")
    return tete + "\n" + "\n".join(suite)


def construire_carte_outils(
    actions: list[dict],
    duree_s: float,
    palette: dict[str, str],
):
    """Construit la carte Rich groupée des outils exécutés durant un tour."""
    from rich import box
    from rich.panel import Panel
    from rich.text import Text

    nb = len(actions)
    pluriel = "s" if nb > 1 else ""
    titre = (
        f"[b][{palette['golem']}]◆ {nb} action{pluriel} exécutée{pluriel}[/][/] "
        f"[{palette['muted']}]· {duree_s:.1f}s[/]"
    )
    corps_lignes = [
        formater_ligne_action(a["vase"], a["resultat"], palette, echec=a.get("echec"))
        for a in actions
    ]
    contenu = Text.from_markup("\n".join(corps_lignes))
    return Panel(
        contenu,
        title=titre,
        title_align="left",
        box=box.ROUNDED,
        border_style=palette["border"],
        style=f"on {palette['panel']}",
        padding=(0, 2),
        expand=True,
    )


CSS = """
Screen {
    background: #121215;
    color: #e6e6ef;
}

#barre-haut {
    dock: top;
    height: 2;
    background: #0c0c0f;
    border-bottom: solid #2d2d3a;
    padding: 0 2;
}

#en-tete {
    width: 1fr;
    color: #e6e6ef;
    content-align: left middle;
}

#jauge {
    width: auto;
    color: #9090a3;
    content-align: right middle;
}

#salon {
    border: none;
    background: #121215;
    padding: 1 3;
    scrollbar-size: 1 1;
    scrollbar-background: #121215;
    scrollbar-background-hover: #121215;
    scrollbar-background-active: #121215;
    scrollbar-color: #2d2d3a;
    scrollbar-color-hover: #bb9af7;
    scrollbar-color-active: #bb9af7;
}

#zone-saisie {
    height: auto;
    max-height: 8;
    margin: 0 2 0 2;
    padding: 0 1;
    background: #191920;
    border: round #2d2d3a;
}

#flux-direct {
    display: none;
    height: auto;
    max-height: 10;
    margin: 0 3 1 3;
    padding: 0 1;
    background: #121215;
    color: #e6e6ef;
}

#zone-saisie:focus-within {
    border: round #bb9af7;
}

#invite {
    width: 3;
    height: auto;
    color: #ff8204;
    text-style: bold;
    padding: 0 0 0 1;
}

#saisie {
    width: 1fr;
    height: auto;
    min-height: 1;
    max-height: 6;
    border: none;
    background: #191920;
    color: #e6e6ef;
    padding: 0;
}

#pied {
    dock: bottom;
    height: 2;
    background: #0c0c0f;
    border-top: solid #2d2d3a;
    padding: 0 2;
}

#etat {
    width: 1fr;
    color: #9090a3;
    content-align: left middle;
}

#raccourcis {
    width: auto;
    color: #656578;
    content-align: right middle;
}

/* ── Thème clair (Ctrl+T) ─────────────────────────────────── */

Screen.theme-clair {
    background: #f7f7fa;
    color: #181820;
}

Screen.theme-clair #barre-haut {
    background: #ededf3;
    border-bottom: solid #d6d6e4;
}

Screen.theme-clair #en-tete {
    color: #181820;
}

Screen.theme-clair #jauge {
    color: #5c5c70;
}

Screen.theme-clair #salon {
    background: #f7f7fa;
    scrollbar-background: #f7f7fa;
    scrollbar-background-hover: #f7f7fa;
    scrollbar-background-active: #f7f7fa;
    scrollbar-color: #d6d6e4;
    scrollbar-color-hover: #6d28d9;
    scrollbar-color-active: #6d28d9;
}

Screen.theme-clair #flux-direct {
    background: #f7f7fa;
    color: #181820;
}

Screen.theme-clair #zone-saisie {
    background: #ffffff;
    border: round #d6d6e4;
}

Screen.theme-clair #zone-saisie:focus-within {
    border: round #6d28d9;
}

Screen.theme-clair #invite {
    color: #d95f02;
}

Screen.theme-clair #saisie {
    background: #ffffff;
    color: #181820;
}

Screen.theme-clair #pied {
    background: #ededf3;
    border-top: solid #d6d6e4;
}

Screen.theme-clair #etat {
    color: #5c5c70;
}

Screen.theme-clair #raccourcis {
    color: #85859a;
}

/* ── Assistant interactif /modele et /setup ─────────────────── */

SelecteurModele {
    align: center middle;
    background: rgba(10, 10, 14, 0.78);
}

#boite-modele {
    width: 90;
    max-width: 96%;
    height: auto;
    max-height: 88%;
    background: #191920;
    border: round #bb9af7;
    padding: 1 2;
}

#titre-modele {
    color: #e6e6ef;
    margin-bottom: 1;
}

#sous-titre-modele {
    color: #9090a3;
    margin-bottom: 1;
}

#erreur-modele {
    color: #f7768e;
    display: none;
    margin-bottom: 1;
}

#champ-cle, #champ-url, #filtre-modele {
    margin-bottom: 1;
    background: #121215;
    color: #e6e6ef;
    border: round #2d2d3a;
}

#champ-cle:focus, #champ-url:focus, #filtre-modele:focus {
    border: round #bb9af7;
}

#liste-fournisseurs, #liste-modeles, #liste-effort {
    height: auto;
    max-height: 17;
    background: #121215;
    border: round #2d2d3a;
    margin-bottom: 1;
}

#liste-fournisseurs:focus, #liste-modeles:focus, #liste-effort:focus {
    border: round #bb9af7;
}

#liste-fournisseurs > .option-list--option-highlighted,
#liste-modeles > .option-list--option-highlighted,
#liste-effort > .option-list--option-highlighted {
    background: #271f38;
    color: #ffffff;
    text-style: bold;
}

#barre-actions-modele {
    height: auto;
    align-horizontal: right;
    margin-top: 1;
}

#barre-actions-modele Button {
    margin-left: 1;
}

#btn-suivant {
    background: #6d28d9;
    color: #ffffff;
    border: none;
}

#btn-suivant:hover, #btn-suivant:focus {
    background: #7c3aed;
}

#btn-retour, #btn-annuler {
    background: #272733;
    color: #e6e6ef;
    border: none;
}

#etape-identifiants, #etape-modeles, #etape-effort {
    display: none;
    height: auto;
}

#etape-fournisseurs {
    height: auto;
}

#etiquette-cle, #etiquette-url {
    color: #9090a3;
    margin-bottom: 0;
}

SelecteurModele.theme-clair {
    background: rgba(240, 240, 246, 0.80);
}

SelecteurModele.theme-clair #boite-modele {
    background: #ffffff;
    border: round #6d28d9;
}

SelecteurModele.theme-clair #titre-modele {
    color: #181820;
}

SelecteurModele.theme-clair #sous-titre-modele,
SelecteurModele.theme-clair #etiquette-cle,
SelecteurModele.theme-clair #etiquette-url {
    color: #5c5c70;
}

SelecteurModele.theme-clair #champ-cle,
SelecteurModele.theme-clair #champ-url,
SelecteurModele.theme-clair #filtre-modele,
SelecteurModele.theme-clair #liste-fournisseurs,
SelecteurModele.theme-clair #liste-modeles,
SelecteurModele.theme-clair #liste-effort {
    background: #f7f7fa;
    color: #181820;
    border: round #d6d6e4;
}

/* ── Palette de commandes (Ctrl+P / /palette) et sélecteur /effort ── */

PaletteCommandes, SelecteurEffort {
    align: center middle;
    background: rgba(10, 10, 14, 0.78);
}

#boite-palette, #boite-effort {
    width: 86;
    max-width: 96%;
    height: auto;
    max-height: 86%;
    background: #191920;
    border: round #bb9af7;
    padding: 1 2;
}

#titre-palette, #titre-effort {
    color: #e6e6ef;
    margin-bottom: 1;
}

#filtre-palette {
    margin-bottom: 1;
    background: #121215;
    color: #e6e6ef;
    border: round #2d2d3a;
}

#filtre-palette:focus {
    border: round #bb9af7;
}

#liste-palette, #liste-effort-rapide {
    height: auto;
    max-height: 18;
    background: #121215;
    border: round #2d2d3a;
    margin-bottom: 1;
}

#liste-palette:focus, #liste-effort-rapide:focus {
    border: round #bb9af7;
}

#liste-palette > .option-list--option-highlighted,
#liste-effort-rapide > .option-list--option-highlighted {
    background: #271f38;
    color: #ffffff;
    text-style: bold;
}

PaletteCommandes.theme-clair #boite-palette,
SelecteurEffort.theme-clair #boite-effort {
    background: #ffffff;
    border: round #6d28d9;
}

PaletteCommandes.theme-clair #filtre-palette,
PaletteCommandes.theme-clair #liste-palette,
SelecteurEffort.theme-clair #liste-effort-rapide {
    background: #f7f7fa;
    color: #181820;
    border: round #d6d6e4;
}
"""


_EFFORTS_MENU: tuple[tuple[str, str], ...] = (
    ("", "Par défaut du modèle (recommandé)"),
    ("none", "none : réponse directe, la plus rapide"),
    ("minimal", "minimal : réflexion minimale"),
    ("low", "low : raisonnement léger et rapide"),
    ("medium", "medium : équilibre vitesse et profondeur"),
    ("high", "high : raisonnement approfondi"),
    ("xhigh", "xhigh : raisonnement très approfondi"),
    ("max", "max : raisonnement maximal"),
)


if TEXTUAL:
    class SelecteurModele(ModalScreen[Optional[dict]]):
        """Assistant interactif de configuration (/modele, /config, /setup).

        Inspiré de l'assistant Hermès Agent en 4 étapes navigables au clavier :
        1. Fournisseur (abonnements OAuth/CLI, clés API, serveurs locaux) ;
        2. Clé API et/ou adresse URL (enregistrée dans `data/.env` en 0600) ;
        3. Choix du modèle (liste filtrable + saisie libre) ;
        4. Effort de raisonnement et sauvegarde par défaut dans `data/config.json`.
        """

        BINDINGS = [
            Binding("escape", "annuler", "Annuler", priority=True),
        ]

        def __init__(
            self,
            *,
            fournisseur_courant: str = "",
            modele_courant: str = "",
            effort_courant: str = "",
            base_url_courante: str = "",
            clair: bool = False,
            charger_live: bool = True,
        ) -> None:
            super().__init__()
            self._fournisseur_courant = fournisseur_courant
            self._modele_courant = modele_courant
            self._effort_courant = effort_courant
            self._base_url_courante = base_url_courante
            self._clair = clair
            self._charger_live = charger_live

            self._etape = 1
            self._fournisseur_choisi: Optional[_providers.Fournisseur] = None
            self._cle_saisie = ""
            self._url_saisie = ""
            self._modele_choisi = ""
            self._tous_modeles: list[str] = []

        def _palette(self) -> dict[str, str]:
            return PALETTES["clair" if self._clair else "sombre"]

        def compose(self) -> ComposeResult:
            with Vertical(id="boite-modele"):
                yield Static("", id="titre-modele", markup=True)
                yield Static("", id="sous-titre-modele", markup=True)
                yield Static("", id="erreur-modele", markup=True)

                with Vertical(id="etape-fournisseurs"):
                    yield OptionList(id="liste-fournisseurs")

                with Vertical(id="etape-identifiants"):
                    yield Static("", id="etiquette-cle", markup=True)
                    yield Input(
                        placeholder="Colle ta clé API (laisse vide pour garder l'existante)",
                        password=True,
                        id="champ-cle",
                    )
                    yield Static("Adresse URL du serveur compatible OpenAI :", id="etiquette-url")
                    yield Input(
                        placeholder="http://127.0.0.1:11434/v1",
                        id="champ-url",
                    )

                with Vertical(id="etape-modeles"):
                    yield Input(
                        placeholder="Filtrer la liste ou taper un nom de modèle exact…",
                        id="filtre-modele",
                    )
                    yield OptionList(id="liste-modeles")

                with Vertical(id="etape-effort"):
                    yield OptionList(id="liste-effort")

                with Horizontal(id="barre-actions-modele"):
                    yield Button("← Retour", id="btn-retour", variant="default")
                    yield Button("Continuer →", id="btn-suivant", variant="primary")
                    yield Button("Annuler", id="btn-annuler", variant="default")

        def on_mount(self) -> None:
            if self._clair:
                self.add_class("theme-clair")
            self._remplir_fournisseurs()
            self._afficher_etape(1)

        def action_annuler(self) -> None:
            self.dismiss(None)

        def _afficher_erreur(self, texte: str) -> None:
            err = self.query_one("#erreur-modele", Static)
            if texte:
                err.update(f"[b]✗[/b] {texte}")
                err.styles.display = "block"
            else:
                err.update("")
                err.styles.display = "none"

        def _remplir_fournisseurs(self) -> None:
            from rich.markup import escape

            p = self._palette()
            ol = self.query_one("#liste-fournisseurs", OptionList)
            ol.clear_options()
            index_actif = 0
            for idx, f in enumerate(_providers.REGISTRE.values()):
                pret, detail = _providers.est_pret(f)
                pastille = f"[{p['ok']}]●[/]" if pret else f"[{p['dim']}]○[/]"
                cat_couleur = (
                    p["golem"] if f.categorie == "Abonnement"
                    else p["user"] if f.categorie == "Clé API"
                    else p["sec"]
                )
                actif = f"  [{p['ok']}][b]← actif[/b][/]" if f.id == self._fournisseur_courant else ""
                libelle = (
                    f"{pastille} [{cat_couleur}]\\[{escape(f.categorie)}][/] "
                    f"[b]{escape(f.etiquette)}[/b] "
                    f"[{p['muted']}]· {escape(detail)}[/]{actif}"
                )
                ol.add_option(Option(libelle, id=f.id))
                if f.id == self._fournisseur_courant:
                    index_actif = idx
            ol.highlighted = index_actif

        def _remplir_modeles(self, filtre: str = "") -> None:
            from rich.markup import escape

            p = self._palette()
            ol = self.query_one("#liste-modeles", OptionList)
            ol.clear_options()
            terme = filtre.strip().lower()
            visibles = [m for m in self._tous_modeles if not terme or terme in m.lower()]
            index_actif = 0
            for idx, nom in enumerate(visibles):
                est_courant = (
                    self._fournisseur_choisi is not None
                    and self._fournisseur_choisi.id == self._fournisseur_courant
                    and nom == self._modele_courant
                )
                marque = f"  [{p['ok']}][b]← actif[/b][/]" if est_courant else ""
                ol.add_option(Option(f"[b]{escape(nom)}[/b]{marque}", id=nom))
                if est_courant:
                    index_actif = idx
            brut = filtre.strip()
            if brut and brut not in visibles:
                ol.add_option(
                    Option(
                        f"[{p['user']}]❯ Utiliser le nom saisi :[/] [b]{escape(brut)}[/b]",
                        id=brut,
                    )
                )
            if ol.option_count > 0:
                ol.highlighted = min(index_actif, ol.option_count - 1)

        def _remplir_efforts(self) -> None:
            p = self._palette()
            ol = self.query_one("#liste-effort", OptionList)
            ol.clear_options()
            index_actif = 0
            for idx, (val, texte) in enumerate(_EFFORTS_MENU):
                marque = f"  [{p['ok']}][b]← actif[/b][/]" if val == self._effort_courant else ""
                ol.add_option(Option(f"{texte}{marque}", id=val or "__defaut__"))
                if val == self._effort_courant:
                    index_actif = idx
            ol.highlighted = index_actif

        def _afficher_etape(self, numero: int) -> None:
            p = self._palette()
            self._etape = numero
            self._afficher_erreur("")

            for idx, cid in enumerate(
                ("#etape-fournisseurs", "#etape-identifiants", "#etape-modeles", "#etape-effort"),
                start=1,
            ):
                self.query_one(cid, Vertical).styles.display = "block" if idx == numero else "none"

            btn_retour = self.query_one("#btn-retour", Button)
            btn_suivant = self.query_one("#btn-suivant", Button)
            btn_retour.styles.display = "none" if numero == 1 else "block"
            btn_suivant.label = "Appliquer ✓" if numero == 4 else "Continuer →"

            titre = self.query_one("#titre-modele", Static)
            sous = self.query_one("#sous-titre-modele", Static)

            if numero == 1:
                titre.update(f"[{p['golem']}][b]● Configuration du modèle[/b][/] [{p['dim']}](étape 1/4)[/]")
                sous.update(
                    "Choisis un abonnement, une clé API ou un serveur local "
                    "(↑/↓ puis Entrée, Échap pour annuler)."
                )
                self.query_one("#liste-fournisseurs", OptionList).focus()
            elif numero == 2 and self._fournisseur_choisi is not None:
                f = self._fournisseur_choisi
                titre.update(f"[{p['golem']}][b]● {f.etiquette}[/b][/] [{p['dim']}](étape 2/4)[/]")
                sous.update(f.note or "Renseigne tes identifiants (enregistrés localement dans data/.env).")
                deja_cle = bool(_providers.cle(f) or _providers.jeton(f))
                etiquette_cle = self.query_one("#etiquette-cle", Static)
                champ_cle = self.query_one("#champ-cle", Input)
                etiquette_url = self.query_one("#etiquette-url", Static)
                champ_url = self.query_one("#champ-url", Input)

                if f.envs:
                    nom_env = f.envs[0]
                    if deja_cle:
                        etiquette_cle.update(
                            f"[{p['ok']}]● Clé {nom_env} déjà présente[/] "
                            f"[{p['muted']}](laisse vide pour la garder ou colle une nouvelle clé)[/]"
                        )
                    elif f.cle_optionnelle:
                        etiquette_cle.update(
                            f"Clé {nom_env} [{p['muted']}](optionnelle pour ce serveur)[/]"
                        )
                    else:
                        etiquette_cle.update(
                            f"[{p['user']}]Clé {nom_env} requise[/] "
                            f"[{p['muted']}](sauvegardée en local dans data/.env, droits 0600)[/]"
                        )
                    etiquette_cle.styles.display = "block"
                    champ_cle.styles.display = "block"
                    champ_cle.value = self._cle_saisie
                else:
                    etiquette_cle.styles.display = "none"
                    champ_cle.styles.display = "none"

                if f.url_modifiable:
                    etiquette_url.styles.display = "block"
                    champ_url.styles.display = "block"
                    url_def = (
                        self._url_saisie
                        or (self._base_url_courante if f.id == self._fournisseur_courant else "")
                        or f.base_url
                    )
                    champ_url.value = url_def
                else:
                    etiquette_url.styles.display = "none"
                    champ_url.styles.display = "none"

                if f.envs:
                    champ_cle.focus()
                elif f.url_modifiable:
                    champ_url.focus()
            elif numero == 3 and self._fournisseur_choisi is not None:
                f = self._fournisseur_choisi
                titre.update(f"[{p['golem']}][b]● Choisir le modèle[/b][/] [{p['dim']}](étape 3/4 · {f.id})[/]")
                sous.update("Filtre, sélectionne dans la liste ou saisis un nom de modèle exact.")
                filtre = self.query_one("#filtre-modele", Input)
                filtre.value = ""
                self._remplir_modeles("")
                self.query_one("#liste-modeles", OptionList).focus()
            elif numero == 4 and self._fournisseur_choisi is not None:
                f = self._fournisseur_choisi
                titre.update(f"[{p['golem']}][b]● Effort de raisonnement[/b][/] [{p['dim']}](étape 4/4)[/]")
                sous.update(
                    f"Fournisseur : [b]{f.id}[/b] · Modèle : [b]{self._modele_choisi}[/b] · "
                    "sera enregistré par défaut."
                )
                self._remplir_efforts()
                self.query_one("#liste-effort", OptionList).focus()

        def _besoin_etape_identifiants(self, f: _providers.Fournisseur) -> bool:
            return bool(f.envs or f.url_modifiable)

        def _valider_etape_1(self, fournisseur_id: Optional[str] = None) -> None:
            ol = self.query_one("#liste-fournisseurs", OptionList)
            if fournisseur_id is None:
                if ol.highlighted is None or ol.option_count == 0:
                    return
                fournisseur_id = ol.get_option_at_index(ol.highlighted).id
            if not fournisseur_id or fournisseur_id not in _providers.REGISTRE:
                return
            f = _providers.resoudre(fournisseur_id)
            self._fournisseur_choisi = f
            self._cle_saisie = ""
            self._url_saisie = ""

            if f.id == "simule":
                self.dismiss({
                    "fournisseur": "simule",
                    "modele": "simulé",
                    "effort": "",
                    "base_url": "",
                    "cle_api": "",
                })
                return

            if self._besoin_etape_identifiants(f):
                self._afficher_etape(2)
            else:
                self._ouvrir_etape_modeles()

        def _valider_etape_2(self) -> None:
            f = self._fournisseur_choisi
            if f is None:
                return
            cle_val = self.query_one("#champ-cle", Input).value.strip() if f.envs else ""
            url_val = self.query_one("#champ-url", Input).value.strip() if f.url_modifiable else ""
            secret_dispo = bool(cle_val or _providers.cle(f) or _providers.jeton(f))
            if not secret_dispo and not f.cle_optionnelle:
                nom_env = f.envs[0] if f.envs else "API"
                self._afficher_erreur(f"Merci de coller ta clé {nom_env} pour continuer.")
                return
            if f.url_modifiable and not (url_val or f.base_url):
                self._afficher_erreur("Merci de renseigner l'adresse URL du serveur.")
                return
            self._cle_saisie = cle_val
            self._url_saisie = url_val or f.base_url
            self._ouvrir_etape_modeles()

        def _ouvrir_etape_modeles(self) -> None:
            f = self._fournisseur_choisi
            if f is None:
                return
            self._tous_modeles = list(f.modeles_defaut)
            if f.id == self._fournisseur_courant and self._modele_courant and self._modele_courant not in self._tous_modeles:
                self._tous_modeles.insert(0, self._modele_courant)
            self._afficher_etape(3)
            if self._charger_live and not self.app.is_headless:
                self.run_worker(
                    functools.partial(self._charger_modeles_distants, f, self._cle_saisie, self._url_saisie),
                    thread=True,
                )

        def _charger_modeles_distants(
            self,
            f: _providers.Fournisseur,
            cle_api: str,
            base_url: str,
        ) -> None:
            trouves = _providers.lister_modeles_disponibles(f, cle_api=cle_api, base_url=base_url)
            if not trouves:
                return
            try:
                self.app.call_from_thread(self._fusionner_modeles_distants, f.id, trouves)
            except Exception:
                pass

        def _fusionner_modeles_distants(self, fournisseur_id: str, trouves: list[str]) -> None:
            if (
                self._fournisseur_choisi is None
                or self._fournisseur_choisi.id != fournisseur_id
                or self._etape != 3
            ):
                return
            nouveaux = list(trouves)
            for m in self._tous_modeles:
                if m not in nouveaux:
                    nouveaux.append(m)
            if nouveaux != self._tous_modeles:
                self._tous_modeles = nouveaux
                filtre = self.query_one("#filtre-modele", Input).value
                self._remplir_modeles(filtre)

        def _valider_etape_3(self, modele_id: Optional[str] = None) -> None:
            if modele_id is None:
                ol = self.query_one("#liste-modeles", OptionList)
                saisie = self.query_one("#filtre-modele", Input).value.strip()
                if ol.option_count > 0 and ol.highlighted is not None:
                    modele_id = ol.get_option_at_index(ol.highlighted).id
                elif saisie:
                    modele_id = saisie
            if not modele_id or not modele_id.strip():
                self._afficher_erreur("Choisis un modèle ou tape son nom exact.")
                return
            self._modele_choisi = modele_id.strip()
            self._afficher_etape(4)

        def _valider_etape_4(self, effort_id: Optional[str] = None) -> None:
            if effort_id is None:
                ol = self.query_one("#liste-effort", OptionList)
                if ol.highlighted is not None and ol.option_count > 0:
                    effort_id = ol.get_option_at_index(ol.highlighted).id
                else:
                    effort_id = "__defaut__"
            effort = "" if effort_id in {None, "__defaut__"} else str(effort_id)
            f = self._fournisseur_choisi
            if f is None:
                self.dismiss(None)
                return
            self.dismiss({
                "fournisseur": f.id,
                "modele": self._modele_choisi,
                "effort": effort,
                "base_url": self._url_saisie if f.url_modifiable else "",
                "cle_api": self._cle_saisie,
            })

        def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
            oid = event.option.id
            if event.option_list.id == "liste-fournisseurs":
                self._valider_etape_1(oid)
            elif event.option_list.id == "liste-modeles":
                self._valider_etape_3(oid)
            elif event.option_list.id == "liste-effort":
                self._valider_etape_4(oid)

        def on_input_changed(self, event: Input.Changed) -> None:
            if event.input.id == "filtre-modele" and self._etape == 3:
                self._remplir_modeles(event.value)

        def on_input_submitted(self, event: Input.Submitted) -> None:
            if event.input.id in {"champ-cle", "champ-url"} and self._etape == 2:
                self._valider_etape_2()
            elif event.input.id == "filtre-modele" and self._etape == 3:
                self._valider_etape_3()

        def on_button_pressed(self, event: Button.Pressed) -> None:
            bid = event.button.id
            if bid == "btn-annuler":
                self.dismiss(None)
            elif bid == "btn-retour":
                if self._etape == 4:
                    self._afficher_etape(3)
                elif self._etape == 3:
                    if self._fournisseur_choisi and self._besoin_etape_identifiants(self._fournisseur_choisi):
                        self._afficher_etape(2)
                    else:
                        self._afficher_etape(1)
                elif self._etape == 2:
                    self._afficher_etape(1)
            elif bid == "btn-suivant":
                if self._etape == 1:
                    self._valider_etape_1()
                elif self._etape == 2:
                    self._valider_etape_2()
                elif self._etape == 3:
                    self._valider_etape_3()
                elif self._etape == 4:
                    self._valider_etape_4()


    class SelecteurEffort(ModalScreen[Optional[str]]):
        """Sélecteur rapide d'effort de raisonnement (/effort ou /reasoning sans argument)."""

        BINDINGS = [Binding("escape", "annuler", "Annuler", priority=True)]

        def __init__(
            self,
            *,
            modele_nom: str,
            effort_courant: str = "",
            clair: bool = False,
        ) -> None:
            super().__init__()
            self._modele_nom = modele_nom
            self._effort_courant = effort_courant
            self._clair = clair

        def compose(self) -> ComposeResult:
            p = PALETTES["clair" if self._clair else "sombre"]
            with Vertical(id="boite-effort"):
                yield Static(
                    f"[{p['golem']}][b]● Effort de raisonnement[/b][/] "
                    f"[{p['muted']}]· modèle actif : {self._modele_nom}[/]",
                    id="titre-effort",
                    markup=True,
                )
                yield OptionList(id="liste-effort-rapide")
                with Horizontal(id="barre-actions-modele"):
                    yield Button("Appliquer ✓", id="btn-suivant", variant="primary")
                    yield Button("Annuler", id="btn-annuler", variant="default")

        def on_mount(self) -> None:
            if self._clair:
                self.add_class("theme-clair")
            p = PALETTES["clair" if self._clair else "sombre"]
            ol = self.query_one("#liste-effort-rapide", OptionList)
            index_actif = 0
            for idx, (val, texte) in enumerate(_EFFORTS_MENU):
                marque = f"  [{p['ok']}][b]← actif[/b][/]" if val == self._effort_courant else ""
                ol.add_option(Option(f"{texte}{marque}", id=val or "__defaut__"))
                if val == self._effort_courant:
                    index_actif = idx
            ol.highlighted = index_actif
            ol.focus()

        def action_annuler(self) -> None:
            self.dismiss(None)

        def _valider(self, oid: Optional[str] = None) -> None:
            if oid is None:
                ol = self.query_one("#liste-effort-rapide", OptionList)
                if ol.highlighted is not None and ol.option_count > 0:
                    oid = ol.get_option_at_index(ol.highlighted).id
            if oid is None:
                self.dismiss(None)
                return
            self.dismiss("" if oid == "__defaut__" else str(oid))

        def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
            self._valider(event.option.id)

        def on_button_pressed(self, event: Button.Pressed) -> None:
            if event.button.id == "btn-annuler":
                self.dismiss(None)
            elif event.button.id == "btn-suivant":
                self._valider()


    class PaletteCommandes(ModalScreen[Optional[str]]):
        """Palette floue de toutes les commandes slash (Ctrl+P ou /palette)."""

        BINDINGS = [Binding("escape", "annuler", "Annuler", priority=True)]

        def __init__(self, *, clair: bool = False) -> None:
            super().__init__()
            self._clair = clair

        def compose(self) -> ComposeResult:
            p = PALETTES["clair" if self._clair else "sombre"]
            with Vertical(id="boite-palette"):
                yield Static(
                    f"[{p['golem']}][b]● Palette des commandes[/b][/] "
                    f"[{p['muted']}]· tape un mot pour filtrer, Entrée pour lancer, Échap pour fermer[/]",
                    id="titre-palette",
                    markup=True,
                )
                yield Input(
                    placeholder="Chercher : effort, modele, save, diff, backup, skills…",
                    id="filtre-palette",
                )
                yield OptionList(id="liste-palette")

        def on_mount(self) -> None:
            if self._clair:
                self.add_class("theme-clair")
            self._remplir("")
            self.query_one("#filtre-palette", Input).focus()

        def action_annuler(self) -> None:
            self.dismiss(None)

        def _remplir(self, filtre: str) -> None:
            from rich.markup import escape

            p = PALETTES["clair" if self._clair else "sombre"]
            ol = self.query_one("#liste-palette", OptionList)
            ol.clear_options()
            terme = filtre.strip().lower().lstrip("/")
            for cmd in _cmd.REGISTRE_COMMANDES:
                if terme:
                    botte = " ".join([cmd.nom, cmd.categorie, cmd.description, *cmd.aliases]).lower()
                    if terme not in botte:
                        continue
                usage = f" {cmd.usage}" if cmd.usage else ""
                lib = (
                    f"[{p['golem']}][b]/{cmd.nom}[/b][/]"
                    f"[{p['dim']}]{escape(usage)}[/] "
                    f"[{p['muted']}]· {escape(cmd.description)}[/]"
                )
                ol.add_option(Option(lib, id=cmd.nom))
            if ol.option_count > 0:
                ol.highlighted = 0

        def _valider(self, nom: Optional[str] = None) -> None:
            if nom is None:
                ol = self.query_one("#liste-palette", OptionList)
                if ol.highlighted is not None and ol.option_count > 0:
                    nom = ol.get_option_at_index(ol.highlighted).id
            self.dismiss(nom)

        def on_input_changed(self, event: Input.Changed) -> None:
            if event.input.id == "filtre-palette":
                self._remplir(event.value)

        def on_input_submitted(self, event: Input.Submitted) -> None:
            if event.input.id == "filtre-palette":
                self._valider()

        def on_key(self, event) -> None:
            if event.key == "down":
                ol = self.query_one("#liste-palette", OptionList)
                if ol.option_count > 0 and self.focused is self.query_one("#filtre-palette", Input):
                    ol.focus()
                    event.prevent_default()

        def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
            self._valider(event.option.id)



def _fermer_modele(modele: object) -> None:
    fermer = getattr(modele, "fermer", None)
    if callable(fermer):
        try:
            fermer()
        except Exception:
            pass


def discuter_tui(
    boucle: BoucleAgent,
    harnais,
    chemin_etat: Path,
    modele_nom: str = "",
    sur_update: Optional[Callable[[], tuple[bool, str]]] = None,
    fournisseur_id: str = "",
    effort: str = "",
    base_url: str = "",
) -> int:
    """Ouvrir la conversation en écran plein cadre (Textual)."""
    if not TEXTUAL:
        raise ImportError("textual n'est pas installé")
    app = GolemConversation(
        boucle,
        harnais,
        Path(chemin_etat),
        modele_nom,
        sur_update=sur_update,
        fournisseur_id=fournisseur_id,
        effort=effort,
        base_url=base_url,
    )
    boucle._journal = app._journal
    boucle._sur_delta = app._sur_delta
    app.run()
    _fermer_modele(boucle.modele)
    if app._relancer_apres_sortie:
        os.execv(sys.executable, [sys.executable, *sys.argv])
    return 0


class GolemConversation(App):
    """L'application Textual Version 4 : dialogue épuré et carte outils groupée."""

    TITLE = "Golem"
    # Sélection à la souris : elle est permise, comme dans les autres
    # harnais Textual ; ce qui est copié au relâchement est son effet.
    ALLOW_SELECT = True

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "envoyer", "Envoyer", priority=True),
        Binding("ctrl+j", "saut_de_ligne", "Nouvelle ligne", priority=True),
        Binding("ctrl+p", "palette", "Commandes", priority=True),
        Binding("ctrl+t", "theme", "Thème clair/sombre", priority=True),
        Binding("ctrl+q", "quitter", "Quitter", priority=True),
        Binding("ctrl+c", "copier", "Copier", priority=True),
    ] if TEXTUAL else []

    def __init__(
        self,
        boucle: BoucleAgent,
        harnais,
        chemin_etat: Path,
        modele_nom: str,
        sur_update: Optional[Callable[[], tuple[bool, str]]] = None,
        fournisseur_id: str = "",
        effort: str = "",
        base_url: str = "",
    ) -> None:
        super().__init__()
        self.boucle = boucle
        self.harnais = harnais
        self.chemin_etat = chemin_etat
        self.modele_nom = modele_nom or "modèle simulé"
        self.fournisseur_id = fournisseur_id or ""
        self.effort = effort or ""
        self.base_url = base_url or ""
        self._sur_update = sur_update
        self._relancer_apres_sortie = False
        self._occupe = False
        self._clair = False
        self._horodatage = False
        self._actions_tour: list[dict] = []
        self._debut_tour: float = 0.0
        self._tampon_flux: str = ""
        self._historique_salon: list[dict] = []
        # Une position de réponse par paire réellement conservée par la boucle.
        self._positions_fil: list[int] = []
        self._derniere_reponse: str = ""
        self._statut_courant: str = "prêt"
        self._branche = detecter_branche_git(Path.cwd())
        self._dossier = Path.cwd().name or str(Path.cwd())

        # Préférences et suivi de session (persistés dans data/config.json et data/sessions/)
        cfg = _config.charger_config(self.chemin_etat.parent)
        self._session_id = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        self._session_titre = ""
        self._personality = str(cfg.get("personality", "") or "")
        self._fast = bool(cfg.get("fast", False))
        self._approvals = str(cfg.get("approvals", "smart") or "smart")
        self._verbose = str(cfg.get("verbose", "normal") or "normal")
        self._statusbar_visible = bool(cfg.get("statusbar", True))
        self._goal = str(cfg.get("goal", "") or "")
        self._file_attente: list[str] = []
        self._operation_en_cours: Optional[str] = None
        self._arret: Optional[ArretTour] = None
        self._worker_tour = None
        self._stats_tours = 0
        self._stats_duree = 0.0
        self._stats_outils = 0
        self._stats_chars_in = 0
        self._stats_chars_out = 0
        for nom_desact in cfg.get("outils_desactives", []) or []:
            self._basculer_outil(str(nom_desact), activer=False, persister=False)

    def _palette(self) -> dict[str, str]:
        return PALETTES["clair" if self._clair else "sombre"]

    def _compter_outils(self) -> int:
        try:
            return len(self.boucle.outils.noms())
        except Exception:
            return 0

    def _compter_memoires(self) -> int:
        try:
            etages = self.harnais.memoire._etages
            return sum(len(v) for v in etages.values())
        except Exception:
            return 0

    # ── Composition de l'écran ──────────────────────────────────

    def compose(self) -> ComposeResult:
        with Horizontal(id="barre-haut"):
            yield Static(self._texte_en_tete(), id="en-tete", markup=True)
            yield Static(self._texte_jauge(), id="jauge", markup=True)
        yield RichLog(id="salon", markup=True, wrap=True, highlight=False, min_width=0)
        yield Static("", id="flux-direct", markup=True)
        with Horizontal(id="zone-saisie"):
            yield Static("❯", id="invite")
            yield TextArea(
                id="saisie",
                placeholder="Pose une question ou confie une tâche…",
            )
        with Horizontal(id="pied"):
            yield Static(self._texte_pied(), id="etat", markup=True)
            yield Static(
                "Ctrl+P commandes · /modele · /effort · Ctrl+T thème",
                id="raccourcis",
            )

    def on_mount(self) -> None:
        self._ajouter_entree({"type": "bienvenue"})
        self.query_one("#saisie", TextArea).focus()
        if not self._statusbar_visible:
            self._appliquer_statusbar()
        self._maj_chrome()
        self._prechauffer()

    def _prechauffer(self) -> None:
        prechauffer = getattr(self.boucle.modele, "prechauffer", None)
        if not self.is_headless and callable(prechauffer):
            self.run_worker(prechauffer, thread=True)

    def on_unmount(self) -> None:
        _fermer_modele(self.boucle.modele)

    def _ajouter_entree(self, entree: dict) -> None:
        entree_datee = dict(entree)
        entree_datee.setdefault("heure", datetime.now().strftime("%H:%M"))
        self._historique_salon.append(entree_datee)
        self._rendre_entree(self.query_one("#salon", RichLog), entree_datee)

    def _reconstruire_salon(self) -> None:
        salon = self.query_one("#salon", RichLog)
        salon.clear()
        for entree in self._historique_salon:
            self._rendre_entree(salon, entree)

    def _rendre_entree(self, salon: RichLog, entree: dict) -> None:
        from rich.console import Group
        from rich.markdown import Markdown
        from rich.markup import escape
        from rich.text import Text

        p = self._palette()
        kind = entree["type"]
        prefixe_heure = (
            f"[{p['dim']}][{entree.get('heure', '')}][/] "
            if self._horodatage and entree.get("heure")
            else ""
        )
        if kind == "bienvenue":
            salon.write(
                f"[{p['golem']}][b]●[/b][/] [b][{p['text']}]Golem[/][/] "
                f"[{p['text']}]est prêt.[/] "
                f"[{p['muted']}]Pose ta question, tape /help pour les commandes ou « golem update ».[/]\n"
            )
        elif kind == "utilisateur":
            salon.write(
                f"\n{prefixe_heure}[{p['user']}][b]❯[/b][/] "
                f"[{p['text_user']}][b]{escape(entree['texte'])}[/b][/]\n"
            )
        elif kind == "info":
            salon.write(Markdown(entree["texte"]))
            salon.write("")
        elif kind == "outils":
            salon.write(
                construire_carte_outils(entree["actions"], entree["duree"], p)
            )
        elif kind == "note":
            salon.write(f"[{p['dim']}]· {escape(entree['texte'])}[/]\n")
        elif kind == "erreur":
            salon.write(
                f"\n[{p['err']}][b]✗ échec[/b][/] : "
                f"[{p['text']}]{escape(entree['texte'])}[/]\n"
            )
        elif kind == "reponse":
            reponse = entree["texte"]
            est_simple = (
                "\n" not in reponse
                and not any(tok in reponse for tok in ("```", "**", "# ", "- ", "* "))
            )
            if est_simple:
                salon.write(
                    f"\n{prefixe_heure}[{p['golem']}][b]●[/b][/] [{p['text']}]{escape(reponse)}[/]\n"
                )
            else:
                en_tete = Text.from_markup(
                    f"\n{prefixe_heure}[{p['golem']}][b]● Golem[/b][/]"
                )
                salon.write(Group(en_tete, Markdown(reponse)))
                salon.write("")
        elif kind == "update_ok":
            salon.write(
                f"\n[{p['ok']}][b]✓ Mise à jour réussie[/b][/] "
                f"[{p['text']}]{escape(entree['texte'])}[/]\n"
            )
        elif kind == "inacheve":
            if entree.get("avis"):
                salon.write(f"\n[{p['err']}]✗[/] {escape(entree['avis'])}\n")
                return
            salon.write(
                f"\n[{p['err']}][b]✗[/b] La course n'a pas abouti[/] "
                f"[{p['muted']}]({entree['tours']} tours)[/]\n"
            )
            if entree.get("echec"):
                salon.write(
                    f"[{p['muted']}]{escape(str(entree['echec']))}[/]\n"
                )
            if entree.get("debordement"):
                salon.write(
                    f"[{p['muted']}]Le contexte était trop plein ; il a été réparé, "
                    "tu peux relancer.[/]\n"
                )

    # ── La conversation ─────────────────────────────────────────

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        """Désactive Entrée du salon quand une fenêtre modale est ouverte."""
        if action in {"envoyer", "saut_de_ligne", "palette"} and len(self.screen_stack) > 1:
            return False
        return True

    def action_palette(self) -> None:
        """Ouvre la palette floue de toutes les commandes (Ctrl+P)."""
        self.push_screen(PaletteCommandes(clair=self._clair), self._executer_depuis_palette)

    def _executer_depuis_palette(self, nom_cmd: Optional[str]) -> None:
        if not nom_cmd:
            self.query_one("#saisie", TextArea).focus()
            return
        cmd_def = _cmd.trouver_commande(nom_cmd)
        if cmd_def and "<" in cmd_def.usage and not cmd_def.usage.startswith("["):
            zone = self.query_one("#saisie", TextArea)
            zone.load_text(f"/{cmd_def.nom} ")
            zone.focus()
            return
        self._executer_commande_slash(nom_cmd, "")

    def action_envoyer(self) -> None:
        zone = self.query_one("#saisie", TextArea)
        texte = zone.text.strip()
        if not texte:
            return
        analyse = _cmd.analyser_commande_slash(texte)
        zone.text = ""
        if self._occupe and analyse is not None:
            self._executer_commande_slash(*analyse)
            return
        if self._occupe:
            self._file_attente.append(texte)
            self._ajouter_entree({
                "type": "note",
                "texte": f"ajouté à la file d'attente ({len(self._file_attente)} en attente)",
            })
            return
        if analyse is not None:
            self._ajouter_entree({"type": "utilisateur", "texte": texte})
            self._executer_commande_slash(*analyse)
            return
        self._soumettre_demande(texte)

    def _soumettre_demande(self, texte: str) -> None:
        self._ajouter_entree({"type": "utilisateur", "texte": texte})
        self._envoyer_prompt(texte, demande=self._historique_salon[-1])

    def _demandes(self) -> Iterator[tuple[int, dict]]:
        for i, entree in enumerate(self._historique_salon):
            if (entree.get("type") == "utilisateur" and not entree.get("ephemere")
                    and _cmd.analyser_commande_slash(entree.get("texte", "")) is None):
                yield i, entree

    def _preparer_prompt_avec_preferences(self, texte: str) -> str:
        entetes = []
        if self._personality:
            consigne = _cmd.PERSONNALITES.get(self._personality, self._personality)
            if consigne:
                entetes.append(f"[Style demandé : {consigne}]")
        if self._fast:
            entetes.append("[Mode rapide actif : réponds directement et de manière concise.]")
        if self._goal:
            entetes.append(f"[Objectif suivi de la session : {self._goal}]")
        if not entetes:
            return texte
        return "\n".join(entetes) + "\n\n" + texte

    def _envoyer_prompt(
        self,
        texte: str,
        *,
        demande: dict | None = None,
        ephemere: bool = False,
    ) -> None:
        if empreinte_demande(texte) in self.boucle.envois_incertains():
            self._ajouter_entree({"type": "note", "texte": AVIS_DOUBLON})
            return
        origine = next((i for i, e in self._demandes() if e is demande), None)
        if demande is not None and origine is None:
            self._ajouter_entree({"type": "note", "texte": "Demande introuvable dans ce salon. Rien envoyé."})
            return
        try:
            fil = _cmd.fil_du_salon(self._historique_salon, self.boucle._fil,
                                    self._positions_fil, origine, self.boucle.envois_incertains())
        except ValueError as exc:
            self._ajouter_entree({"type": "note", "texte": str(exc)})
            return
        if demande is not None:
            # Un arrêt brutal peut précéder le bilan, y compris pendant une relance.
            avant = demande.get("relance_sure", True)
            demande["relance_sure"] = False
            self._operation_en_cours = texte
            if not self._sauvegarder_session_courante():
                self._operation_en_cours = None
                demande["relance_sure"] = avant is True
                self._ajouter_entree({
                    "type": "note",
                    "texte": "Rien envoyé. La sauvegarde du salon est nécessaire avant l’envoi.",
                })
                return
        self._stats_chars_in += len(texte)
        prompt_eff = self._preparer_prompt_avec_preferences(texte)
        self._occupe = True
        self._arret = ArretTour()
        self._actions_tour = []
        self._tampon_flux = ""
        self._masquer_flux()
        self._debut_tour = time.monotonic()
        self._texte_etat("réfléchit…")
        if self.is_headless:
            self._tourner(prompt_eff, ephemere=ephemere, demande=demande, fil=fil, arret=self._arret)
        else:
            self._worker_tour = self.run_worker(
                functools.partial(self._tourner, prompt_eff, ephemere=ephemere, demande=demande,
                                  fil=fil, arret=self._arret),
                thread=True,
                exclusive=True,
            )

    def _appliquer_statusbar(self) -> None:
        affichage = "block" if self._statusbar_visible else "none"
        for wid in ("#barre-haut", "#pied"):
            try:
                self.query_one(wid).styles.display = affichage
            except Exception:
                pass

    def _basculer_outil(self, nom: str, *, activer: bool, persister: bool = True) -> tuple[bool, str]:
        outils = self.boucle.outils
        if not outils.basculer(nom, activer=activer):
            return False, f"Outil inconnu, {nom}."
        self.boucle.actualiser_outils()
        etat = "activé" if activer else "désactivé"
        message = f"Outil {nom} ({etiquette_outil(nom)}) {etat}."
        if persister:
            try:
                _config.mettre_a_jour_config(
                    self.chemin_etat.parent, outils_desactives=outils.desactives())
            except OSError:
                return False, message + " Sauvegarde impossible. Ce choix vaut pour cette ouverture."
        return True, message

    def _reinitialiser_session_modele(self) -> None:
        """Invalide toute session modèle chaude pour repartir sur la projection locale."""
        modele = getattr(self.boucle, "modele", None)
        if modele is None:
            return
        reconstruire = getattr(modele, "reconstruire_contexte", None)
        if callable(reconstruire):
            try:
                reconstruire()
                return
            except Exception:
                pass
        _fermer_modele(modele)

    def _borner_positions(self) -> None:
        # La boucle et /compress ne gardent que la fin du fil.
        taille = len(self.boucle._fil) // 2
        self._positions_fil = self._positions_fil[-taille:] if taille else []

    def _synchroniser_contexte_boucle(self, fil: list[dict], positions: list[int]) -> None:
        """Remplace le contexte par des paires prouvées et invalide la session modèle."""
        limite = max(0, self.boucle.LIMITE_FIL // 2)
        self._positions_fil = positions[-limite:] if limite else []
        self.boucle._fil[:] = fil[-2 * limite:] if limite else []
        self._derniere_reponse = next(
            (e["texte"] for e in reversed(self._historique_salon) if e.get("type") == "reponse"), ""
        )
        if isinstance(getattr(self.boucle, "_observations", None), list):
            self.boucle._observations.clear()
        self._reinitialiser_session_modele()

    def _annuler_depuis(self, position: int) -> None:
        # La position de la réponse distingue les textes identiques, même
        # après plusieurs tentatives, une annexe ou une coupe du contexte.
        positions = [p for p in self._positions_fil if p < position]
        fil = self.boucle._fil[:2 * len(positions)]
        _cmd.marquer_annulation(list(self._demandes()), position)
        self._historique_salon = self._historique_salon[:position]
        self._synchroniser_contexte_boucle(fil, positions)
        self._reconstruire_salon()
        self._maj_chrome()
        self._sauvegarder_session_courante(meme_vide=True)

    def _sauvegarder_session_courante(self, *, meme_vide: bool = False) -> bool:
        try:
            self._ecrire_session(meme_vide)
        except OSError:
            self._ajouter_entree({
                "type": "erreur",
                "texte": "Sauvegarde impossible. Les changements restent dans le salon ouvert.",
            })
            return False
        return True

    def _ecrire_session(self, meme_vide: bool) -> None:
        echanges = [
            e for e in self._historique_salon
            if e.get("type") in {"utilisateur", "reponse"}
        ]
        if not echanges and not meme_vide:
            return
        titre = self._session_titre
        if not titre:
            for e in echanges:
                if e.get("type") == "utilisateur" and not str(e.get("texte", "")).startswith("/"):
                    titre = str(e.get("texte", ""))[:60]
                    break
        fil_courant = getattr(self.boucle, "_fil", None)
        suspensions = self.boucle.envois_incertains()
        if self._operation_en_cours is not None:
            suspensions.add(empreinte_demande(self._operation_en_cours))
        _config.sauvegarder_session(
            self.chemin_etat.parent,
            self._session_id,
            titre=titre or self._session_id,
            historique=self._historique_salon,
            meta={
                "fournisseur": self.fournisseur_id,
                "modele": self.modele_nom,
                "effort": self.effort,
                "goal": self._goal,
                "tours": self._stats_tours,
                "positions_fil": list(self._positions_fil),
                "envois_incertains": sorted(suspensions),
            },
            fil=list(fil_courant) if isinstance(fil_courant, list) else None,
        )

    def _ouvrir_selecteur_effort(self) -> None:
        self.push_screen(
            SelecteurEffort(
                modele_nom=self.modele_nom,
                effort_courant=self.effort,
                clair=self._clair,
            ),
            self._appliquer_effort_choisi,
        )

    def _appliquer_effort_choisi(self, nouvel_effort: Optional[str]) -> None:
        if nouvel_effort is None:
            self.query_one("#saisie", TextArea).focus()
            return
        self._appliquer_selection_modele({
            "fournisseur": self.fournisseur_id or "antigravity-cli",
            "modele": self.modele_nom,
            "effort": nouvel_effort,
            "base_url": self.base_url,
            "cle_api": "",
        })

    def _executer_commande_slash(self, nom: str, args: str) -> None:
        """Exécute toutes les commandes slash (registre complet Hermès Agent)."""
        dossier_data = self.chemin_etat.parent
        if self._occupe and nom not in {
            "stop", "queue", "status", "context", "usage", "help", "copy", "tools"
        }:
            self._ajouter_entree({"type": "note", "texte": "Tour en cours. Redemande cette action à la fin."})
            return

        if nom == "update":
            self._lancer_mise_a_jour()
            return
        if nom == "palette":
            self.action_palette()
            return
        if nom == "help":
            self._ajouter_entree({"type": "info", "texte": _cmd.texte_aide(args)})
            return
        if nom == "quit":
            try:
                self._persister()
            except Exception:
                pass
            self.exit()
            return
        if nom == "new":
            if not self._sauvegarder_session_courante():
                return
            self._session_id = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            self._session_titre = args.strip()
            self._historique_salon = []
            self.boucle.restaurer_envois([])
            self._actions_tour = []
            self._tampon_flux = ""
            self._masquer_flux()
            self._synchroniser_contexte_boucle([], [])
            self.query_one("#salon", RichLog).clear()
            self._ajouter_entree({"type": "bienvenue"})
            if self._session_titre:
                self._ajouter_entree({"type": "note", "texte": f"nouvelle session : {self._session_titre}"})
            self._maj_chrome()
            self._texte_etat("session remise à neuf")
            return
        if nom == "redraw":
            self._reconstruire_salon()
            self._maj_chrome()
            self.refresh(layout=True)
            self._ajouter_entree({"type": "note", "texte": "affichage rafraîchi"})
            return
        if nom == "title":
            if not args:
                self._ajouter_entree({
                    "type": "note",
                    "texte": f"titre actuel : {self._session_titre or '(sans titre)'} · usage : /title Mon titre",
                })
                return
            self._session_titre = args.strip()
            self._sauvegarder_session_courante()
            self._maj_chrome()
            self._ajouter_entree({"type": "note", "texte": f"titre de session défini : {self._session_titre}"})
            return
        if nom == "branch":
            if not self._sauvegarder_session_courante():
                return
            nouveau_nom = args.strip() or f"branche-{datetime.now():%H%M%S}"
            self._session_id = f"{datetime.now():%Y%m%d-%H%M%S}-{nouveau_nom[:20]}"
            self._session_titre = nouveau_nom
            self._sauvegarder_session_courante()
            self._maj_chrome()
            self._ajouter_entree({
                "type": "note",
                "texte": f"session dupliquée dans une nouvelle branche : {self._session_titre}",
            })
            return
        if nom == "resume":
            brut = args.strip()
            if not brut or brut.lower().startswith("search "):
                filtre = brut[7:].strip() if brut.lower().startswith("search ") else ""
                sessions = _config.lister_sessions(dossier_data, filtre=filtre)
                if not sessions:
                    self._ajouter_entree({"type": "note", "texte": "aucune session enregistrée pour le moment"})
                    return
                lignes = ["**Sessions enregistrées** *(tape `/resume <numéro>` pour reprendre)*"]
                for i, s in enumerate(sessions[:15], 1):
                    lignes.append(
                        f"{i}. **{s.get('titre', s.get('id'))}** "
                        f"(`{s.get('id')}` · {s.get('messages', 0)} messages · {s.get('maj', '')})"
                    )
                self._ajouter_entree({"type": "info", "texte": "\n".join(lignes)})
                return
            trouvee = _config.charger_session(dossier_data, brut)
            if trouvee is None:
                self._ajouter_entree({"type": "erreur", "texte": f"session introuvable : {brut}"})
                return
            if not self._sauvegarder_session_courante():
                return
            # La sélection par numéro précède la sauvegarde pour ne pas déplacer
            # la cible. Si elle désigne le salon ouvert, sa version en mémoire
            # prime sur toute lecture antérieure, même après un échec d'écriture.
            if trouvee.get("id") == self._session_id:
                self._synchroniser_contexte_boucle(self.boucle._fil, self._positions_fil)
                self._ajouter_entree({"type": "note", "texte": "Ce salon est déjà ouvert."})
                self._maj_chrome()
                return
            self._session_id = str(trouvee.get("id", self._session_id))
            self._session_titre = str(trouvee.get("titre", ""))
            self._historique_salon = list(trouvee.get("historique", []))
            meta = trouvee.get("meta")
            envois = meta.get("envois_incertains") if isinstance(meta, dict) else None
            self.boucle.restaurer_envois(envois if isinstance(envois, list) else [])
            positions_fil = meta.get("positions_fil") if isinstance(meta, dict) else None
            fil, positions, incertain = _cmd.restaurer_fil(
                self._historique_salon, trouvee.get("fil"), positions_fil
            )
            self._synchroniser_contexte_boucle(fil, positions)
            self._reconstruire_salon()
            if incertain:
                self._ajouter_entree({
                    "type": "note",
                    "texte": "Certaines réponses restent visibles mais leur origine est incertaine. "
                             "Elles sont exclues du contexte.",
                })
            self._maj_chrome()
            self._ajouter_entree({
                "type": "note",
                "texte": f"session reprise : {self._session_titre} ({len(self._historique_salon)} entrées)",
            })
            return
        if nom == "stop":
            if self._arret is None:
                message = "Aucun tour en cours."
            elif self._arret.demander():
                # Attendre le vrai retour du travailleur sans bloquer l'écran
                # ni libérer le salon au profit d'une deuxième demande.
                self._masquer_flux()
                self._texte_etat("arrêt demandé")
                message = ("Arrêt demandé. Un appel déjà engagé peut encore se terminer. "
                           "La file reprendra à la fin de ce tour.")
            else:
                message = "Résultat déjà validé. Le tour se termine."
            self._ajouter_entree({"type": "note", "texte": message})
            return
        if nom == "queue":
            morceaux = args.strip().split(None, 1)
            sous = morceaux[0].lower() if morceaux else "list"
            if sous == "list" and len(morceaux) <= 1:
                if not self._file_attente:
                    self._ajouter_entree({"type": "note", "texte": "file d'attente vide"})
                else:
                    lignes = ["**File d'attente**"] + [f"{i}. {m}" for i, m in enumerate(self._file_attente, 1)]
                    self._ajouter_entree({"type": "info", "texte": "\n".join(lignes)})
                return
            if sous == "clear":
                self._file_attente.clear()
                self._ajouter_entree({"type": "note", "texte": "file d'attente vidée"})
                return
            texte_q = morceaux[1] if sous == "add" and len(morceaux) > 1 else args.strip()
            commande = _cmd.analyser_commande_slash(texte_q)
            if commande and commande[0] != "tools":
                self._ajouter_entree({"type": "note", "texte": "Tape cette commande directement, hors de la file."})
                return
            self._file_attente.append(texte_q)
            self._ajouter_entree({
                "type": "note",
                "texte": f"ajouté à la file d'attente ({len(self._file_attente)}) : {texte_q[:60]}",
            })
            if not self._occupe:
                self._traiter_file()
            return
        if nom == "btw":
            if not args.strip():
                self._ajouter_entree({"type": "note", "texte": "usage : /btw <ta question rapide>"})
                return
            self._envoyer_prompt(
                f"[Question annexe rapide, réponds en 3 lignes max sans modifier de fichier] {args.strip()}",
                ephemere=True,
            )
            return
        if nom == "goal":
            brut = args.strip()
            if not brut or brut.lower() == "show":
                self._ajouter_entree({
                    "type": "note",
                    "texte": f"objectif actif : {self._goal or '(aucun)'} · usage : /goal <texte> ou /goal clear",
                })
                return
            if brut.lower() == "clear":
                self._goal = ""
                _config.mettre_a_jour_config(dossier_data, goal="")
                self._maj_chrome()
                self._ajouter_entree({"type": "note", "texte": "objectif effacé"})
                return
            self._goal = brut
            _config.mettre_a_jour_config(dossier_data, goal=brut)
            self._maj_chrome()
            self._ajouter_entree({"type": "note", "texte": f"objectif fixé : {brut}"})
            return
        if nom == "plan":
            if not args.strip():
                self._ajouter_entree({"type": "note", "texte": "usage : /plan <description de la tâche>"})
                return
            dossier_plans = dossier_data / "plans"
            dossier_plans.mkdir(parents=True, exist_ok=True)
            nom_plan = f"{datetime.now():%Y-%m-%d-%H%M%S}-plan.md"
            self._envoyer_prompt(
                f"Écris un plan d'action clair en Markdown pour : {args.strip()}. "
                f"Ne modifie aucun fichier de code. Si tu utilises un outil, écris seulement le plan dans plans/{nom_plan}.",
            )
            return
        if nom == "review":
            diff_txt = _cmd.lire_diff_git(Path.cwd(), "all")
            consigne = args.strip() or "Repère les bugs, régressions, failles de sécurité et points d'amélioration prioritaires."
            self._envoyer_prompt(f"Relecture critique demandée : {consigne}\n\n{diff_txt}")
            return
        if nom == "refine":
            focus = args.strip() or "les décisions importantes et leçons utiles pour les prochaines sessions"
            self._envoyer_prompt(
                f"Fais le bilan de cette conversation en ciblant {focus}. "
                "Donne 3 à 5 points courts à retenir dans la mémoire."
            )
            return
        if nom == "backup":
            morceaux = args.strip().split(None, 1)
            sous = morceaux[0].lower() if morceaux else "list"
            reste = morceaux[1].strip() if len(morceaux) > 1 else ""
            if sous == "snapshot":
                morceaux2 = reste.split(None, 1)
                sous = morceaux2[0].lower() if morceaux2 else "list"
                reste = morceaux2[1].strip() if len(morceaux2) > 1 else ""
            if sous in {"create", "new"}:
                dest = _config.creer_backup(dossier_data, label=reste)
                self._ajouter_entree({"type": "note", "texte": f"sauvegarde créée : {dest.name}"})
                return
            if sous == "restore" and reste:
                ok, msg = _config.restaurer_backup(dossier_data, reste)
                self._ajouter_entree({"type": "note" if ok else "erreur", "texte": msg})
                return
            backups = _config.lister_backups(dossier_data)
            if not backups:
                self._ajouter_entree({
                    "type": "note",
                    "texte": "aucune sauvegarde dans data/backups/ · tape `/backup create [nom]`",
                })
                return
            lignes = ["**Sauvegardes de `data/`** *(tape `/backup restore <numéro>` pour restaurer)*"]
            for i, b in enumerate(backups[:15], 1):
                lignes.append(f"{i}. `{b['id']}` · {b['fichiers']} fichier(s) ({b['octets']} octets)")
            self._ajouter_entree({"type": "info", "texte": "\n".join(lignes)})
            return
        if nom == "worktree":
            self._ajouter_entree({"type": "info", "texte": _cmd.gerer_worktree(Path.cwd(), args)})
            return
        if nom == "theme":
            cible = args.strip().lower()
            if cible in {"clair", "light"}:
                self._clair = True
                self.screen.add_class("theme-clair")
            elif cible in {"sombre", "dark"}:
                self._clair = False
                self.screen.remove_class("theme-clair")
            else:
                self._clair = not self._clair
                self.screen.toggle_class("theme-clair")
            self._reconstruire_salon()
            self._maj_chrome()
            return
        if nom == "timestamps":
            cible = args.strip().lower()
            if cible == "on":
                self._horodatage = True
            elif cible == "off":
                self._horodatage = False
            elif cible == "status":
                pass
            else:
                self._horodatage = not self._horodatage
            self._reconstruire_salon()
            etat = "affichée" if self._horodatage else "masquée"
            self._ajouter_entree({"type": "note", "texte": f"heure des messages {etat}"})
            return
        if nom == "statusbar":
            cible = args.strip().lower()
            if cible == "on":
                self._statusbar_visible = True
            elif cible == "off":
                self._statusbar_visible = False
            elif cible != "status":
                self._statusbar_visible = not self._statusbar_visible
            _config.mettre_a_jour_config(dossier_data, statusbar=self._statusbar_visible)
            self._appliquer_statusbar()
            etat = "affichée" if self._statusbar_visible else "masquée"
            self._ajouter_entree({"type": "note", "texte": f"barre d'état {etat}"})
            return
        if nom == "verbose":
            cible = args.strip().lower()
            niveaux = ("off", "normal", "verbose")
            if cible in niveaux:
                self._verbose = cible
            elif not cible:
                self._verbose = niveaux[(niveaux.index(self._verbose) + 1) % len(niveaux)] if self._verbose in niveaux else "normal"
            else:
                self._ajouter_entree({"type": "erreur", "texte": "choisis : off, normal ou verbose"})
                return
            _config.mettre_a_jour_config(dossier_data, verbose=self._verbose)
            self._ajouter_entree({"type": "note", "texte": f"détail des outils réglé sur : {self._verbose}"})
            return
        if nom == "personality":
            brut = args.strip()
            if not brut:
                dispo = ", ".join(f"`{k}`" for k in _cmd.PERSONNALITES)
                self._ajouter_entree({
                    "type": "info",
                    "texte": (
                        f"**Personnalité active :** `{self._personality or 'defaut'}`\n"
                        f"- **Préréglages :** {dispo}\n"
                        "- **Usage :** `/personality concis` ou `/personality <texte libre>`"
                    ),
                })
                return
            self._personality = "" if brut.lower() in {"defaut", "défaut", "off", "none"} else brut
            _config.mettre_a_jour_config(dossier_data, personality=self._personality)
            self._ajouter_entree({
                "type": "note",
                "texte": f"personnalité réglée sur : {self._personality or 'défaut'}",
            })
            return
        if nom == "fast":
            cible = args.strip().lower()
            if cible in {"on", "fast", "ultrafast"}:
                self._fast = True
            elif cible in {"off", "normal"}:
                self._fast = False
            elif cible != "status":
                self._fast = not self._fast
            _config.mettre_a_jour_config(dossier_data, fast=self._fast)
            self._maj_chrome()
            etat = "activé" if self._fast else "désactivé"
            self._ajouter_entree({"type": "note", "texte": f"mode rapide {etat}"})
            return
        if nom == "approvals":
            cible = args.strip().lower()
            if not cible:
                self._ajouter_entree({
                    "type": "note",
                    "texte": f"validation des commandes : `{self._approvals}` (valeurs : manual, smart, off)",
                })
                return
            if cible not in {"manual", "smart", "off"}:
                self._ajouter_entree({"type": "erreur", "texte": "valeurs possibles : manual, smart, off"})
                return
            self._approvals = cible
            _config.mettre_a_jour_config(dossier_data, approvals=cible)
            self._ajouter_entree({"type": "note", "texte": f"validation réglée sur : {cible}"})
            return
        if nom == "yolo":
            self._approvals = "smart" if self._approvals == "off" else "off"
            _config.mettre_a_jour_config(dossier_data, approvals=self._approvals)
            etat = "activé (approvals=off)" if self._approvals == "off" else "désactivé (approvals=smart)"
            self._ajouter_entree({"type": "note", "texte": f"mode autonome YOLO {etat}"})
            return
        if nom == "reload":
            env_vals = _config.charger_env(dossier_data, ecraser=True)
            cfg = _config.charger_config(dossier_data)
            self._personality = str(cfg.get("personality", self._personality) or "")
            self._fast = bool(cfg.get("fast", self._fast))
            self._approvals = str(cfg.get("approvals", self._approvals) or "smart")
            self._verbose = str(cfg.get("verbose", self._verbose) or "normal")
            self._goal = str(cfg.get("goal", self._goal) or "")
            self._maj_chrome()
            self._ajouter_entree({
                "type": "note",
                "texte": f"rechargé : {len(env_vals)} variable(s) dans data/.env et {len(cfg)} réglage(s) dans config.json",
            })
            return
        if nom == "status":
            pct = calculer_pourcentage_contexte(
                self.boucle, inclure_observations=self._occupe
            )
            nb_outils = self._compter_outils()
            nb_mem = self._compter_memoires()
            fournisseur = self.fournisseur_id or "auto"
            branche = self._branche or "hors dépôt Git"
            effort_txt = self.effort or "défaut"
            url_ligne = f"- **Adresse URL :** `{self.base_url}`\n" if self.base_url else ""
            goal_ligne = f"- **Objectif :** {self._goal}\n" if self._goal else ""
            self._ajouter_entree({
                "type": "info",
                "texte": (
                    f"**État de Golem ({VERSION})**\n"
                    f"- **Modèle :** `{self.modele_nom}` (fournisseur : `{fournisseur}` · effort : `{effort_txt}`)\n"
                    f"{url_ligne}"
                    f"- **Session :** `{self._session_titre or self._session_id}` ({self._stats_tours} tour(s))\n"
                    f"{goal_ligne}"
                    f"- **Réglages :** style `{self._personality or 'defaut'}` · rapide `{'on' if self._fast else 'off'}` · validation `{self._approvals}` · détail `{self._verbose}`\n"
                    f"- **Dossier :** `{self._dossier}` (branche : `{branche}`)\n"
                    f"- **Contexte local** {pct}% du seuil en caractères · **Outils :** {nb_outils} · **Mémoire :** {nb_mem}\n"
                    f"- {decrire_limites(self.boucle.modele)}"
                ),
            })
            return
        if nom == "context":
            m = mesurer_contexte(self.boucle)
            pct = calculer_pourcentage_contexte(
                self.boucle, inclure_observations=self._occupe
            )
            statut_obs = (
                "du tour en cours"
                if self._occupe
                else "du dernier tour, réinitialisées au prochain appel"
            )
            self._ajouter_entree({
                "type": "info",
                "texte": (
                    f"**Contexte local ({pct}% du seuil en caractères)**\n"
                    f"- Base système : {m['base']} caractères\n"
                    f"- Fil de conversation ({m['nb_fil']} message(s)) : {m['fil']} caractères\n"
                    f"- Observations d'outils ({m['nb_observations']}, {statut_obs}) : {m['observations']} caractères\n"
                    f"- Base et fil avant saisie, {m['prochain_appel']} / {m['seuil']} caractères. "
                    "Une correction ou un outil peut modifier le prochain envoi. "
                    "Tape `/compress` pour réduire le fil.\n"
                    f"- {decrire_limites(self.boucle.modele)}"
                ),
            })
            return
        if nom == "usage":
            self._ajouter_entree({
                "type": "info",
                "texte": (
                    "**Utilisation de la session**\n"
                    f"- **Tours IA :** {self._stats_tours}\n"
                    f"- **Actions d'outils :** {self._stats_outils}\n"
                    f"- **Volume échangé :** {self._stats_chars_in} car. envoyés · {self._stats_chars_out} car. reçus\n"
                    f"- **Temps cumulé :** {self._stats_duree:.1f}s"
                ),
            })
            return
        if nom == "insights":
            sessions = _config.lister_sessions(dossier_data)
            total_msg = sum(int(s.get("messages", 0)) for s in sessions)
            backups = _config.lister_backups(dossier_data)
            self._ajouter_entree({
                "type": "info",
                "texte": (
                    "**Bilan de tes sessions Golem**\n"
                    f"- **Sessions enregistrées :** {len(sessions)} ({total_msg} messages au total)\n"
                    f"- **Sauvegardes `data/backups/` :** {len(backups)}\n"
                    f"- **Session active :** {self._stats_tours} tour(s), {self._stats_outils} outil(s)"
                ),
            })
            return
        if nom == "debug":
            cfg = _config.charger_config(dossier_data)
            self._ajouter_entree({
                "type": "info",
                "texte": _cmd.generer_rapport_debug(
                    dossier_data=dossier_data,
                    fournisseur_id=self.fournisseur_id,
                    modele_nom=self.modele_nom,
                    effort=self.effort,
                    cfg=cfg,
                ),
            })
            return
        if nom == "profile":
            prop = getattr(getattr(self.harnais, "inscription", None), "proprietaire", "inconnu")
            self._ajouter_entree({
                "type": "info",
                "texte": (
                    "**Profil actif**\n"
                    f"- **Propriétaire :** `{prop}`\n"
                    f"- **Dossier privé (`data/`) :** `{dossier_data}`\n"
                    f"- **Dossier de travail :** `{Path.cwd()}`\n"
                    f"- **Code installé :** `{Path(__file__).resolve().parent}`"
                ),
            })
            return
        if nom == "compress":
            morceaux = args.strip().split()
            preview = "--preview" in morceaux or "--dry-run" in morceaux
            garder = 3
            for m in morceaux:
                if m.isdigit():
                    garder = max(0, int(m))
            if preview:
                ap = _cmd.apercu_compaction_contexte(self.boucle, garder=garder)
                gain = ap["chars_avant"] - ap["chars_apres"]
                if ap["fil_apres"] < ap["fil_avant"]:
                    txt = (
                        f"aperçu : fil réduit de {ap['fil_avant']} → {ap['fil_apres']} message(s) "
                        f"({gain} caractères libérés pour le prochain appel)"
                    )
                else:
                    txt = (
                        f"aperçu : fil inchangé ({ap['fil_avant']} message(s), "
                        f"sous la limite de {garder} échange(s))"
                    )
                if ap["obs_apres"] < ap["obs_avant"]:
                    txt += f" · observations locales {ap['obs_avant']} → {ap['obs_apres']}"
                self._ajouter_entree({"type": "note", "texte": txt})
                return
            res = _cmd.compacter_contexte(self.boucle, garder=garder)
            attentes = _cmd.compacter_attentes(self._historique_salon, garder)
            self._maj_chrome()
            if res["fil_modifie"]:
                self._borner_positions()
                self._sauvegarder_session_courante()
                gain = int(res["chars_avant"]) - int(res["chars_apres"])
                msg = (
                    f"contexte compacté : fil réduit de {res['fil_avant']} → {res['fil_apres']} "
                    f"message(s) ({gain} caractères libérés pour le prochain appel)"
                )
                if res["session_reinitialisee"]:
                    msg += " · session modèle réinitialisée"
                if int(res["obs_apres"]) < int(res["obs_avant"]):
                    msg += f" · observations {res['obs_avant']} → {res['obs_apres']}"
            elif int(res["obs_apres"]) < int(res["obs_avant"]):
                msg = (
                    f"fil de conversation inchangé ({res['fil_avant']} message(s), "
                    f"sous la limite de {garder} échange(s)) · "
                    f"observations locales réduites de {res['obs_avant']} → {res['obs_apres']} "
                    "(déjà réinitialisées au prochain appel)"
                )
            else:
                msg = (
                    f"rien à compacter : le fil contient {res['fil_avant']} message(s) "
                    f"(limite : {garder} échange(s))"
                )
            if attentes:
                if not res["fil_modifie"]:
                    self._sauvegarder_session_courante()
                    msg = "Fil des réponses inchangé."
                msg += f" {attentes} demande(s) sans réponse valide mises de côté pour les autres sujets."
            self._ajouter_entree({"type": "note", "texte": msg})
            return
        if nom == "tools":
            morceaux = args.strip().split()
            if len(morceaux) >= 2 and morceaux[0].lower() in {"enable", "disable", "activer", "desactiver"}:
                activer = morceaux[0].lower() in {"enable", "activer"}
                messages = []
                for nom_t in morceaux[1:]:
                    _, msg = self._basculer_outil(nom_t.strip(), activer=activer)
                    messages.append(msg)
                self._maj_chrome()
                self._ajouter_entree({"type": "note", "texte": " ".join(messages)})
                return
            noms = []
            try:
                noms = self.boucle.outils.noms()
            except Exception:
                pass
            lignes = ["**Outils actifs de Golem** *(tape `/tools disable <nom>` ou `/tools enable <nom>`)*"]
            for n in noms:
                lignes.append(f"- ✓ **{etiquette_outil(n)}** (`{n}`)")
            for n in self.boucle.outils.desactives():
                lignes.append(f"- ○ **{etiquette_outil(n)}** (`{n}`) *(désactivé)*")
            self._ajouter_entree({"type": "info", "texte": "\n".join(lignes)})
            return
        if nom == "memory":
            morceaux = args.strip().split(None, 1)
            if morceaux and morceaux[0].lower() == "add" and len(morceaux) > 1:
                note_mem = morceaux[1].strip()
                fichier_mem = dossier_data / "memoire" / "MEMORY.md"
                fichier_mem.parent.mkdir(parents=True, exist_ok=True)
                with fichier_mem.open("a", encoding="utf-8") as fh:
                    fh.write(f"\n- [{datetime.now():%Y-%m-%d}] {note_mem}\n")
                try:
                    if hasattr(self.harnais.memoire, "retenir"):
                        self.harnais.memoire.retenir(note_mem)
                    elif self.harnais.memoire._etages:
                        premier_etage = next(iter(self.harnais.memoire._etages))
                        self.harnais.memoire._etages[premier_etage].append(note_mem)
                except Exception:
                    pass
                self._maj_chrome()
                self._ajouter_entree({"type": "note", "texte": f"souvenir enregistré dans {fichier_mem.name}"})
                return
            lignes = ["**Mémoire enregistrée** *(tape `/memory add <souvenir>` pour en ajouter un)*"]
            total = 0
            try:
                for etage, entrees in self.harnais.memoire._etages.items():
                    for item in entrees:
                        total += 1
                        lignes.append(f"- {item}")
            except Exception:
                pass
            if total == 0:
                lignes.append("Aucun souvenir enregistré pour le moment.")
            lignes.append(f"\nFichier : `{dossier_data / 'memoire' / 'MEMORY.md'}`")
            self._ajouter_entree({"type": "info", "texte": "\n".join(lignes)})
            return
        if nom == "skills":
            tous = _cmd.lister_skills_locaux(dossier_data, Path.cwd())
            morceaux = args.strip().split(None, 1)
            sous = morceaux[0].lower() if morceaux else "list"
            cible = morceaux[1].strip() if len(morceaux) > 1 else ""
            if sous == "show" and cible:
                trouve = next((s for s in tous if s["nom"].lower() == cible.lower()), None)
                if not trouve:
                    self._ajouter_entree({"type": "erreur", "texte": f"skill introuvable : {cible}"})
                    return
                extrait = Path(trouve["chemin"]).read_text(encoding="utf-8", errors="replace")[:2500]
                self._ajouter_entree({"type": "info", "texte": f"**Skill `{trouve['nom']}`**\n\n{extrait}"})
                return
            terme = cible.lower() if sous == "search" else (args.strip().lower() if sous != "list" else "")
            filtres = [s for s in tous if not terme or terme in s["nom"].lower() or terme in s["description"].lower()]
            if not filtres:
                self._ajouter_entree({"type": "note", "texte": "aucun skill local trouvé (ajoute-en avec `/learn <nom>`)"})
                return
            lignes = [f"**Skills disponibles ({len(filtres)})** *(tape `/skills show <nom>` pour lire)*"]
            for s in filtres[:25]:
                lignes.append(f"- **`{s['nom']}`** : {s['description'][:100]}")
            self._ajouter_entree({"type": "info", "texte": "\n".join(lignes)})
            return
        if nom == "mcp":
            serveurs = _cmd.lister_serveurs_mcp(dossier_data)
            if not serveurs:
                self._ajouter_entree({
                    "type": "info",
                    "texte": (
                        "**Serveurs MCP**\n"
                        f"Aucun serveur configuré dans `{dossier_data / 'mcp.json'}`.\n"
                        "Ajoute un objet `{\"mcpServers\": {...}}` dans ce fichier puis tape `/reload`."
                    ),
                })
                return
            lignes = ["**Serveurs MCP configurés**"]
            for s in serveurs:
                ico = "●" if s["actif"] else "○"
                lignes.append(f"- {ico} **{s['nom']}** (`{s['commande']}`)")
            self._ajouter_entree({"type": "info", "texte": "\n".join(lignes)})
            return
        if nom == "init":
            cible = Path.cwd() / "AGENTS.md"
            if cible.exists():
                self._ajouter_entree({"type": "note", "texte": f"AGENTS.md existe déjà dans {Path.cwd()}"})
                return
            notes = args.strip() or "Instructions du projet générées par Golem."
            cible.write_text(
                f"# {Path.cwd().name}\n\n{notes}\n\n## Règles locales\n- Tests à lancer avant livraison.\n",
                encoding="utf-8",
            )
            self._ajouter_entree({"type": "note", "texte": f"fichier créé : {cible}"})
            return
        if nom == "learn":
            morceaux = args.strip().split(None, 1)
            if not morceaux:
                self._ajouter_entree({"type": "note", "texte": "usage : /learn <nom-du-skill> [description]"})
                return
            slug = _config._slug(morceaux[0])
            desc = morceaux[1].strip() if len(morceaux) > 1 else f"Procédure apprise pour {slug}"
            cible = dossier_data / "skills" / slug / "SKILL.md"
            cible.parent.mkdir(parents=True, exist_ok=True)
            cible.write_text(
                f"---\nname: {slug}\ndescription: {desc}\n---\n\n# {slug}\n\n{desc}\n",
                encoding="utf-8",
            )
            self._ajouter_entree({"type": "note", "texte": f"skill créé : {cible}"})
            return
        if nom == "diff":
            self._ajouter_entree({"type": "info", "texte": _cmd.lire_diff_git(Path.cwd(), args)})
            return
        if nom == "version":
            self._ajouter_entree({
                "type": "note",
                "texte": f"Golem {VERSION} · interface Version 4 · {len(_cmd.REGISTRE_COMMANDES)} commandes",
            })
            return
        if nom == "history":
            echanges = [
                e for e in self._historique_salon
                if e.get("type") in {"utilisateur", "reponse"}
                and not str(e.get("texte", "")).startswith("/")
            ]
            if not echanges:
                self._ajouter_entree({"type": "note", "texte": "aucun échange dans cette session"})
                return
            lignes = ["**Historique de la session**"]
            for i, e in enumerate(echanges, 1):
                qui = "Toi" if e["type"] == "utilisateur" else "Golem"
                extrait = str(e.get("texte", "")).replace("\n", " ")[:110]
                lignes.append(f"{i}. **{qui}** : {extrait}")
            self._ajouter_entree({"type": "info", "texte": "\n".join(lignes)})
            return
        if nom == "retry":
            if args:
                self._ajouter_entree({"type": "note", "texte": "La commande /retry ne prend pas d’argument."})
                return
            demandes = list(self._demandes())
            if not demandes:
                self._ajouter_entree({"type": "note", "texte": "Aucune demande à relancer dans ce salon."})
                return
            _, demande = demandes[-1]
            if empreinte_demande(demande["texte"]) in self.boucle.envois_incertains():
                self._ajouter_entree({"type": "note", "texte": AVIS_DOUBLON})
                return
            if demande.get("relance_sure") is not True or not demande.get("texte", "").strip():
                self._ajouter_entree({
                    "type": "note",
                    "texte": "Impossible de vérifier si cette demande a déjà eu un effet. Rien n’a été renvoyé.",
                })
                return
            self._envoyer_prompt(demande["texte"], demande=demande)
            return
        if nom == "undo":
            n_tours = int(args.strip()) if args.strip().isdigit() else 1
            n_tours = max(1, n_tours)
            demandes = list(self._demandes())[-n_tours:]
            if demandes:
                position, demande = demandes[0]
                self._annuler_depuis(position)
                self.query_one("#saisie", TextArea).load_text(demande["texte"])
                self._ajouter_entree({"type": "note", "texte": f"{len(demandes)} échange(s) annulé(s), texte replacé dans la saisie"})
            else:
                self._ajouter_entree({"type": "note", "texte": "rien à annuler"})
            return
        if nom == "rewind":
            prompts_idx = [(i, e["texte"]) for i, e in self._demandes()]
            if not prompts_idx:
                self._ajouter_entree({"type": "note", "texte": "aucun message précédent vers lequel revenir"})
                return
            if not args.strip().isdigit():
                lignes = ["**Messages précédents** *(tape `/rewind <numéro>` pour y revenir)*"]
                for num, (_, txt) in enumerate(prompts_idx, 1):
                    lignes.append(f"{num}. {txt[:90]}")
                self._ajouter_entree({"type": "info", "texte": "\n".join(lignes)})
                return
            num = int(args.strip())
            if not (1 <= num <= len(prompts_idx)):
                self._ajouter_entree({"type": "erreur", "texte": f"numéro invalide (1 à {len(prompts_idx)})"})
                return
            pos, txt = prompts_idx[num - 1]
            self._annuler_depuis(pos)
            self.query_one("#saisie", TextArea).load_text(txt)
            self._ajouter_entree({"type": "note", "texte": f"revenu au message n°{num}, prêt à modifier"})
            return
        if nom == "copy":
            reponses = [e.get("texte") for e in self._historique_salon if e.get("type") == "reponse"]
            if not reponses:
                self._ajouter_entree({"type": "note", "texte": "aucune réponse à copier"})
                return
            rang = (args.strip() or str(len(reponses))).lstrip("0")
            if (not re.fullmatch(r"[0-9]+", rang) or len(rang) > len(str(len(reponses)))
                    or int(rang) > len(reponses)):
                self._ajouter_entree({"type": "erreur", "texte": f"Numéro de réponse invalide (1 à {len(reponses)})."})
                return
            cible_txt = reponses[int(rang) - 1]
            if not isinstance(cible_txt, str) or not cible_txt.strip():
                self._ajouter_entree({"type": "erreur", "texte": "Texte de cette réponse indisponible."})
                return
            ok, msg = _cmd.copier_presse_papiers(cible_txt)
            self._ajouter_entree({"type": "note" if ok else "erreur", "texte": msg})
            return
        if nom == "save":
            chemin = _cmd.exporter_conversation(
                self._historique_salon, dossier_data, args
            )
            self._ajouter_entree({"type": "note", "texte": f"conversation exportée dans {chemin}"})
            return
        if nom == "config" and args.strip().lower() == "show":
            cfg = _config.charger_config(dossier_data)
            lignes = ["**Configuration enregistrée (`data/config.json`)**"]
            if not cfg:
                lignes.append("Aucun réglage enregistré (tape `/modele` ou `/config` pour configurer).")
            else:
                for k, v in sorted(cfg.items()):
                    lignes.append(f"- **`{k}`** : `{v}`")
            self._ajouter_entree({"type": "info", "texte": "\n".join(lignes)})
            return
        if nom == "config" or (nom == "modele" and not args):
            self._ouvrir_selecteur_modele()
            return
        if nom == "reasoning":
            if not args:
                self._ouvrir_selecteur_effort()
                return
            nouvel_effort = _cmd.normaliser_effort(args)
            if nouvel_effort is None:
                self._ajouter_entree({
                    "type": "erreur",
                    "texte": f"effort inconnu : {args}. Choisis parmi : defaut, none, minimal, low, medium, high, xhigh, max",
                })
                return
            self._appliquer_effort_choisi(nouvel_effort)
            return
        if nom == "modele":
            self._appliquer_selection_modele({
                "spec": args,
                "fournisseur": self.fournisseur_id,
                "effort": self.effort,
                "base_url": self.base_url,
                "cle_api": "",
            })
            return

        # Commande slash inconnue : ne pas l'envoyer par erreur à l'IA
        suggestions = _cmd.suggerer_commandes(nom)
        conseil = (
            f" Tu voulais dire : {', '.join('/' + s for s in suggestions)} ?"
            if suggestions
            else " Tape /palette (Ctrl+P) ou /help pour voir la liste."
        )
        self._ajouter_entree({
            "type": "erreur",
            "texte": f"commande inconnue : /{nom}.{conseil}",
        })

    def _ouvrir_selecteur_modele(self) -> None:
        """Ouvre la fenêtre interactive de sélection fournisseur / clé / modèle / effort."""
        _config.charger_env(self.chemin_etat.parent)
        self.push_screen(
            SelecteurModele(
                fournisseur_courant=self.fournisseur_id,
                modele_courant=self.modele_nom,
                effort_courant=self.effort,
                base_url_courante=self.base_url,
                clair=self._clair,
            ),
            self._appliquer_selection_modele,
        )

    def _appliquer_selection_modele(self, resultat: Optional[dict]) -> None:
        """Applique à chaud et sauvegarde dans `data/config.json` + `data/.env`."""
        if not resultat:
            self.query_one("#saisie", TextArea).focus()
            return

        if getattr(self.boucle.modele, "fenetre", None) is not None:
            self._ajouter_entree({
                "type": "erreur",
                "texte": ("Le compteur est lié au modèle actuel. Pour en changer, "
                          "rouvre Golem avec le modèle et le compteur voulus."),
            })
            self.query_one("#saisie", TextArea).focus()
            return

        dossier_data = self.chemin_etat.parent
        cle_api = str(resultat.get("cle_api", "") or "").strip()
        effort = str(resultat.get("effort", "") or "").strip()
        base_url = str(resultat.get("base_url", "") or "").strip()

        if "spec" in resultat:
            spec = str(resultat["spec"]).strip()
            fourn_initial = str(resultat.get("fournisseur", "") or "")
        else:
            fourn_id_sel = str(resultat.get("fournisseur", "") or "").strip()
            mod_sel = str(resultat.get("modele", "") or "").strip()
            spec = f"{fourn_id_sel}:{mod_sel}" if fourn_id_sel else mod_sel
            fourn_initial = fourn_id_sel
            if cle_api and fourn_id_sel in _providers.REGISTRE:
                f = _providers.resoudre(fourn_id_sel)
                if f.envs:
                    _config.enregistrer_secret_env(dossier_data, f.envs[0], cle_api)

        try:
            nouveau_modele, nom_m, fourn_id = _cmd.construire_nouveau_modele(
                spec,
                fourn_initial,
                effort=effort,
                base_url=base_url,
                cle_api=cle_api,
                dossier_data=dossier_data,
                max_tokens=self.boucle.max_tokens,
            )
        except ModeleError as exc:
            self._ajouter_entree({"type": "erreur", "texte": str(exc)})
            self.query_one("#saisie", TextArea).focus()
            return

        _fermer_modele(self.boucle.modele)

        self.boucle.modele = nouveau_modele
        self.modele_nom = nom_m
        self.fournisseur_id = fourn_id
        self.effort = effort
        self.base_url = base_url

        _config.enregistrer_config(
            dossier_data,
            fournisseur=fourn_id,
            modele=nom_m,
            effort=effort,
            base_url=base_url,
        )

        self._prechauffer()

        self._maj_chrome()
        details = [f"{nom_m} ({fourn_id})"]
        if effort:
            details.append(f"effort {effort}")
        if cle_api:
            details.append("clé enregistrée dans data/.env")
        details.append("sauvegardé par défaut")
        self._ajouter_entree({
            "type": "note",
            "texte": " · ".join(details),
        })
        self.query_one("#saisie", TextArea).focus()

    def _lancer_mise_a_jour(self) -> None:
        """Exécute la mise à jour depuis la conversation sans appeler le modèle IA."""
        if self._sur_update is None:
            self._ajouter_entree({
                "type": "erreur",
                "texte": "mise à jour non branchée sur cette session",
            })
            return
        self._occupe = True
        self._ajouter_entree({
            "type": "note",
            "texte": "récupération de la dernière version publique…",
        })
        self._texte_etat("mise à jour…")
        if self.is_headless:
            self._executer_update_worker()
        else:
            self.run_worker(
                self._executer_update_worker,
                thread=True,
                exclusive=True,
            )

    def _executer_update_worker(self) -> None:
        try:
            if self._sur_update is None:
                raise RuntimeError("Mise à jour indisponible.")
            ok, message = self._sur_update()
        except Exception as exc:
            self._emettre(self._clore_mise_a_jour, False, str(exc))
            return
        self._emettre(self._clore_mise_a_jour, ok, message)

    def _clore_mise_a_jour(self, ok: bool, message: str) -> None:
        self._occupe = False
        if ok:
            self._persister()
            self._ajouter_entree({
                "type": "update_ok",
                "texte": f"{message}. Redémarrage sur la nouvelle version…",
            })
            self._texte_etat("redémarrage…")
            self._relancer_apres_sortie = True
            if not self.is_headless:
                self.set_timer(0.6, self.exit)
        else:
            self._ajouter_entree({"type": "erreur", "texte": message})
            self._texte_etat("échec mise à jour")
            self.query_one("#saisie", TextArea).focus()

    def _tourner(self, texte: str, *, fil: list[dict] | None = None, ephemere: bool = False,
                 demande: dict | None = None, arret: Optional[ArretTour] = None) -> None:
        """Le tour complet de la boucle, hors thread principal."""
        try:
            operation = demande.get("texte") if demande is not None else None
            rapport = self.boucle.tourner(texte, ephemere=ephemere, operation=operation,
                                          arret=arret,
                                          fil_salon=fil if fil is not None else list(self.boucle._fil))
        except ModeleError as exc:
            self._emettre(self._clore_tour, None, f"échec : {exc}", ephemere, demande)
            return
        except Exception as exc:  # filet : le salon ne meurt jamais sur un tour
            self._emettre(self._clore_tour, None, str(exc), ephemere, demande)
            return
        self._emettre(self._clore_tour, rapport, None, ephemere, demande)

    def _clore_tour(self, rapport, erreur: str | None, ephemere: bool = False,
                    demande: dict | None = None) -> None:
        self._occupe = False
        self._operation_en_cours = None
        self._arret = None
        self._worker_tour = None
        self._tampon_flux = ""
        self._masquer_flux()
        duree_totale = max(0.1, time.monotonic() - self._debut_tour)
        self._stats_tours += 1
        self._stats_duree += duree_totale
        if self._actions_tour:
            self._stats_outils += len(self._actions_tour)
            if self._verbose != "off":
                self._ajouter_entree({
                    "type": "outils",
                    "actions": list(self._actions_tour),
                    "duree": duree_totale,
                })
            self._actions_tour = []

        if erreur is not None:
            self._ajouter_entree({"type": "erreur", "texte": erreur})
            if demande is not None:
                self.boucle.suspendre_envoi(demande["texte"])
                self._ajouter_entree({"type": "note", "texte": AVIS_DOUBLON})
                self._sauvegarder_session_courante()
            self._texte_etat("échec")
        elif rapport is not None:
            if demande is not None:
                demande["relance_sure"] = not (rapport.outil_appele or rapport.envoi_incertain)
            origine = next((i for i, e in self._demandes() if e is demande), None)
            self._ecrire_rapport(rapport, ephemere=ephemere, origine=origine)
            self._persister()
            if rapport.termine:
                statut = "prêt"
            elif rapport.interrompu:
                statut = "tour interrompu"
            elif rapport.reponse_ecartee:
                statut = "réponse écartée"
            elif rapport.envoi_incertain or rapport.debordement:
                statut = "envoi suspendu"
            else:
                statut = "échec"
            self._texte_etat(f"{statut} · {duree_totale:.1f}s · {datetime.now():%H:%M}")
        else:
            self._texte_etat("prêt")

        self._maj_chrome()
        self._traiter_file()

    def _traiter_file(self) -> None:
        # Un refus immédiat ne déclenche aucun rappel de fin de tour.
        if getattr(self, "_traitement_file", False):
            return
        self._traitement_file = True
        try:
            while self._file_attente and not self._occupe:
                texte = self._file_attente.pop(0)
                commande = _cmd.analyser_commande_slash(texte)
                if commande is None:
                    self._soumettre_demande(texte)
                elif commande[0] == "tools":
                    self._executer_commande_slash(*commande)
                else:
                    self._ajouter_entree({"type": "note", "texte": "Tape cette commande directement, hors de la file."})
            if not self._occupe:
                self.query_one("#saisie", TextArea).focus()
        finally:
            self._traitement_file = False

    def _sur_delta(self, morceau: str) -> None:
        """L'avancement est visible immédiatement, le texte après vérification."""
        if not morceau or self._tampon_flux:
            return
        try:
            self._emettre(self._afficher_delta, "Réception en cours…")
        except Exception:
            pass

    def _afficher_delta(self, morceau: str) -> None:
        from rich.markup import escape

        if self._arret is not None and self._arret.demande:
            return
        self._tampon_flux += morceau
        brut = self._tampon_flux.lstrip()
        # Ne jamais afficher en direct un appel d'outil brut OUTIL: {...}
        if brut.startswith("OUTIL:") or (len(brut) < 6 and "OUTIL:".startswith(brut)):
            return
        if len(brut) < 4 and "FIN:".startswith(brut):
            return
        if brut.startswith("FIN:"):
            visible = brut[4:].lstrip()
        else:
            visible = brut
        if not visible:
            return
        p = self._palette()
        flux = self.query_one("#flux-direct", Static)
        flux.styles.display = "block"
        flux.update(
            f"[{p['golem']}][b]●[/b][/] [{p['text']}]{escape(visible)}[/][{p['golem']}]▍[/]"
        )

    def _masquer_flux(self) -> None:
        try:
            flux = self.query_one("#flux-direct", Static)
            flux.update("")
            flux.styles.display = "none"
        except Exception:
            pass

    def _ecrire_rapport(self, rapport, *, ephemere: bool = False,
                        origine: int | None = None) -> None:
        """La réponse de Golem avec son rond violet, rendue proprement."""
        if rapport.termine:
            reponse = (rapport.reponse or "(réponse vide)").strip()
            self._derniere_reponse = reponse
            self._stats_chars_out += len(reponse)
            entree: dict[str, Any] = {"type": "reponse", "texte": reponse}
            if origine is not None:
                entree["origine"] = origine
            if ephemere:
                entree["ephemere"] = True
            else:
                self._positions_fil.append(len(self._historique_salon))
                self._borner_positions()
            self._ajouter_entree(entree)
        else:
            self._ajouter_entree({
                "type": "inacheve",
                "origine": origine,
                "ephemere": ephemere,
                "avis": rapport.avis,
                "rejet": rapport.reponse_ecartee,
                "tours": rapport.tours,
                "debordement": bool(rapport.debordement),
                "echec": str(getattr(rapport, "echec", "") or ""),
            })

    # ── Le journal de la boucle, groupé en carte d'outils ───────

    def _emettre(self, fn, *args) -> None:
        """Renvoyer vers le fil de l'app, quel que soit le fil d'origine."""
        import threading

        if threading.current_thread() is threading.main_thread():
            fn(*args)
        else:
            self.call_from_thread(fn, *args)

    def _journal(self, ligne: str) -> None:
        """Reçoit chaque ligne du journal de la boucle."""
        carte = analyser_journal(ligne)
        if carte is None:
            return
        try:
            self._emettre(self._traiter_evenement, carte)
        except Exception:
            pass  # l'app peut être fermée pendant un tour

    def _traiter_evenement(self, carte: dict) -> None:
        if self._arret is not None and self._arret.demande:
            return
        p = self._palette()
        if carte["type"] == "reflexion":
            self._tampon_flux = ""
            self._masquer_flux()
            self._texte_etat(f"réfléchit (tour {carte['tour']})…")
            return
        if carte["type"] == "outil":
            self._actions_tour.append(carte)
            nb = len(self._actions_tour)
            self._texte_etat(f"{carte['vase']} en cours · {nb} action(s)")
            self._maj_chrome()
            return
        if carte["type"] == "note":
            self._ajouter_entree({"type": "note", "texte": carte["texte"]})

    # ── En-tête, jauge, pied de page, persistance, thème ────────

    def _texte_en_tete(self) -> str:
        from rich.markup import escape

        p = self._palette()
        nb_outils = self._compter_outils()
        nb_mem = self._compter_memoires()
        mot_mem = "mémoires" if nb_mem > 1 else "mémoire"
        branche = f" ([{p['golem']}]{self._branche}[/])" if self._branche else ""
        titre_s = f" [{p['border']}]·[/] [{p['user']}]{escape(self._session_titre[:28])}[/]" if self._session_titre else ""
        obj_s = f" [{p['border']}]·[/] [{p['ok']}]◎ {escape(self._goal[:26])}[/]" if self._goal else ""
        return (
            f"[b][{p['text']}]GOLEM[/][/] [{p['golem']}]●[/] "
            f"[{p['dim']}]{VERSION}[/] [{p['border']}]·[/] "
            f"[{p['muted']}]{self._dossier}{branche}[/] [{p['border']}]·[/] "
            f"[{p['sec']}]◆ {nb_outils} outils · {nb_mem} {mot_mem}[/]"
            f"{titre_s}{obj_s}"
        )

    def _texte_jauge(self) -> str:
        p = self._palette()
        pct = calculer_pourcentage_contexte(
            self.boucle, inclure_observations=self._occupe
        )
        jauge = construire_jauge_contexte(pct, p)
        if self._occupe:
            etat = f"[{p['golem']}]◌ en cours[/]"
        else:
            etat = f"[{p['ok']}]● prêt[/]"
        return f"{jauge}  {etat}"

    def _texte_pied(self) -> str:
        p = self._palette()
        eff = f" ({self.effort})" if self.effort else ""
        rapide = f" [{p['user']}]⚡[/]" if self._fast else ""
        return (
            f"[{p['badge_fg']} on {p['badge_bg']}] AGENT [/] "
            f"[{p['muted']}]· {self.modele_nom}{eff}[/]{rapide} "
            f"[{p['muted']}]· {self._statut_courant} ·[/] "
            f"[{p['user']}]❯ toi[/] [{p['dim']}]·[/] [{p['golem']}]● golem[/]"
        )

    def _maj_chrome(self) -> None:
        self.query_one("#en-tete", Static).update(self._texte_en_tete())
        self.query_one("#jauge", Static).update(self._texte_jauge())
        self.query_one("#etat", Static).update(self._texte_pied())

    def _maj_en_tete(self) -> None:
        self._maj_chrome()

    def _texte_etat(self, texte: str) -> None:
        self._statut_courant = texte
        self._maj_chrome()

    def _persister(self) -> Path:
        from runtime import etat_du_harnais

        try:
            self._sauvegarder_session_courante()
        except Exception:
            pass
        return etat_du_harnais(self.harnais).sauvegarder(self.chemin_etat)

    def action_saut_de_ligne(self) -> None:
        self.query_one("#saisie", TextArea).insert("\n")

    def action_theme(self) -> None:
        self._clair = not self._clair
        self.screen.toggle_class("theme-clair")
        self._reconstruire_salon()
        self._maj_chrome()

    def action_quitter(self) -> None:
        self.exit()


    # ── Sélectionner, et copier ──────────────────────────────────

    def _copier_la_selection(self) -> Optional[str]:
        """Copie au presse-papiers ce qui est sélectionné à l'écran.

        11/12/2026, usage réel : Yohan ne pouvait pas sélectionner la phrase
        d'une course ni la recopier, et la redemandait par message à chaque
        fois. Le relâchement de la souris copie la sélection ; sans
        sélection, Ctrl+C / Cmd+C copie la dernière réponse du golem.
        """
        try:
            choix = self.screen.get_selected_text()
        except Exception:
            choix = None
        if not choix or not choix.strip():
            return None
        propre = choix.strip()
        self.copy_to_clipboard(propre)
        self._ajouter_entree({
            "type": "note",
            "texte": "sélection copiée (" + str(len(propre)) + " caractères)",
        })
        return propre

    def action_copier(self) -> None:
        """Copie la sélection (Ctrl+C / Cmd+C), sinon la dernière réponse."""
        if self._copier_la_selection():
            return
        cible = self._derniere_reponse or ""
        if not cible:
            reponses = [str(e.get("texte", "")) for e in self._historique_salon
                        if e.get("type") == "reponse"]
            cible = reponses[-1] if reponses else ""
        if cible:
            self.copy_to_clipboard(cible)
            self._ajouter_entree(
                {"type": "note", "texte": "dernière réponse copiée"}
            )

    def on_mouse_up(self, event) -> None:
        """Relâcher la souris copie ce qui vient d'être sélectionné."""
        self.set_timer(0.05, self._copier_la_selection)


if TEXTUAL:
    GolemConversation.CSS = CSS
