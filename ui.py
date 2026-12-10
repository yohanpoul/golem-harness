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
from typing import Callable, Optional

try:
    from textual.app import App, ComposeResult
    from textual.binding import Binding
    from textual.containers import Horizontal
    from textual.widgets import RichLog, Static, TextArea

    TEXTUAL = True
except ImportError:  # pas de Textual : le REPL sobre prend le relais
    TEXTUAL = False

from runtime import BoucleAgent, ModeleError
import commandes as _cmd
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

    Retourne None si la ligne n'est pas un événement d'écran. Les types :
    * ``reflexion`` : le modèle réfléchit (tour N) ;
    * ``outil``     : un outil est appelé (nom en langage courant, résultat) ;
    * ``note``      : événement discret (contexte étendu, permission).
    """
    match = _JOURNAL.match(ligne)
    if not match:
        return None
    tour, reste = match.groups()
    if reste.startswith("prière au modèle") or reste.startswith(
        "le modèle répond"
    ) or reste.startswith("FIN tenue par"):
        return {"type": "reflexion", "tour": int(tour)}
    match = re.match(r"outil (\w+) → (.*)$", reste, re.DOTALL)
    if match:
        return {
            "type": "outil",
            "tour": int(tour),
            "vase": etiquette_outil(match.group(1)),
            "resultat": match.group(2),
        }
    if reste.startswith("débordement absorbé"):
        return {
            "type": "note",
            "texte": "contexte étendu pour tenir la conversation",
        }
    if reste.startswith("permission refusée") or reste.startswith("golem :"):
        return {"type": "note", "texte": reste}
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


def calculer_pourcentage_contexte(boucle) -> int:
    """Estime le taux d'occupation réel du contexte (0 à 100 %)."""
    seuil = max(1, int(getattr(boucle, "seuil_debordement", 20000) or 20000))
    observations = getattr(boucle, "_observations", []) or []
    taille_obs = sum(len(str(o)) for o in observations)
    try:
        taille_base = len(boucle.prompt_constitution())
    except Exception:
        taille_base = 1200
    pct = int(round(((taille_base + taille_obs) / seuil) * 100))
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
    return f"[{palette['muted']}]contexte {pct}%[/] " + "".join(morceaux)


def formater_ligne_action(vase: str, resultat: str, palette: dict[str, str]) -> str:
    """Formate une ligne d'action d'outil pour la carte groupée, avec diff coloré si présent."""
    from rich.markup import escape

    extrait = resultat.strip()
    if len(extrait) > _LIMITE_CARTE:
        extrait = extrait[:_LIMITE_CARTE] + "…"

    lignes = extrait.splitlines() or [""]
    premiere = escape(lignes[0])
    est_erreur = premiere.lower().startswith(("erreur", "échec", "refus"))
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
        formater_ligne_action(a["vase"], a["resultat"], palette)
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
"""


def discuter_tui(
    boucle: BoucleAgent,
    harnais,
    chemin_etat: Path,
    modele_nom: str = "",
    sur_update: Optional[Callable[[], tuple[bool, str]]] = None,
    fournisseur_id: str = "",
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
    )
    boucle._journal = app._journal
    boucle._sur_delta = app._sur_delta
    app.run()
    if hasattr(boucle.modele, "fermer"):
        try:
            boucle.modele.fermer()
        except Exception:
            pass
    if app._relancer_apres_sortie:
        os.execv(sys.executable, [sys.executable, *sys.argv])
    return 0


class GolemConversation(App):
    """L'application Textual Version 4 : dialogue épuré et carte outils groupée."""

    TITLE = "Golem"

    BINDINGS = [
        Binding("enter", "envoyer", "Envoyer", priority=True),
        Binding("ctrl+j", "saut_de_ligne", "Nouvelle ligne", priority=True),
        Binding("ctrl+t", "theme", "Thème clair/sombre", priority=True),
        Binding("ctrl+q", "quitter", "Quitter", priority=True),
    ]

    def __init__(
        self,
        boucle: BoucleAgent,
        harnais,
        chemin_etat: Path,
        modele_nom: str,
        sur_update: Optional[Callable[[], tuple[bool, str]]] = None,
        fournisseur_id: str = "",
    ) -> None:
        super().__init__()
        self.boucle = boucle
        self.harnais = harnais
        self.chemin_etat = chemin_etat
        self.modele_nom = modele_nom or "modèle simulé"
        self.fournisseur_id = fournisseur_id or ""
        self._sur_update = sur_update
        self._relancer_apres_sortie = False
        self._occupe = False
        self._clair = False
        self._horodatage = False
        self._actions_tour: list[dict] = []
        self._debut_tour: float = 0.0
        self._tampon_flux: str = ""
        self._historique_salon: list[dict] = []
        self._dernier_prompt: str = ""
        self._derniere_reponse: str = ""
        self._statut_courant: str = "prêt"
        self._branche = detecter_branche_git(Path.cwd())
        self._dossier = Path.cwd().name or str(Path.cwd())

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
                "/help · Ctrl+T thème · Ctrl+Q quitter",
                id="raccourcis",
            )

    def on_mount(self) -> None:
        self._ajouter_entree({"type": "bienvenue"})
        self.query_one("#saisie", TextArea).focus()
        self._maj_chrome()
        if not self.is_headless and hasattr(self.boucle.modele, "prechauffer"):
            self.run_worker(self.boucle.modele.prechauffer, thread=True)

    def on_unmount(self) -> None:
        if hasattr(self.boucle.modele, "fermer"):
            try:
                self.boucle.modele.fermer()
            except Exception:
                pass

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
            salon.write(
                f"\n[{p['err']}][b]✗[/b] La course n'a pas abouti[/] "
                f"[{p['muted']}]({entree['tours']} tours)[/]\n"
            )
            if entree.get("debordement"):
                salon.write(
                    f"[{p['muted']}]Le contexte était trop plein ; il a été réparé, "
                    "tu peux relancer.[/]\n"
                )

    # ── La conversation ─────────────────────────────────────────

    def action_envoyer(self) -> None:
        if self._occupe:
            return
        zone = self.query_one("#saisie", TextArea)
        texte = zone.text.strip()
        if not texte:
            return
        zone.text = ""
        self._ajouter_entree({"type": "utilisateur", "texte": texte})
        analyse = _cmd.analyser_commande_slash(texte)
        if analyse is not None:
            self._executer_commande_slash(analyse[0], analyse[1])
            return
        self._envoyer_prompt(texte)

    def _envoyer_prompt(self, texte: str) -> None:
        self._dernier_prompt = texte
        self._occupe = True
        self._actions_tour = []
        self._tampon_flux = ""
        self._masquer_flux()
        self._debut_tour = time.monotonic()
        self._texte_etat("réfléchit…")
        if self.is_headless:
            self._tourner(texte)
        else:
            self.run_worker(
                functools.partial(self._tourner, texte),
                thread=True,
                exclusive=True,
            )

    def _executer_commande_slash(self, nom: str, args: str) -> None:
        """Exécute les commandes slash basiques (inspirées d'Hermes Agent)."""
        if nom == "update":
            self._lancer_mise_a_jour()
            return
        if nom == "help":
            self._ajouter_entree({"type": "info", "texte": _cmd.texte_aide()})
            return
        if nom == "quit":
            try:
                self._persister()
            except Exception:
                pass
            self.exit()
            return
        if nom == "clear":
            self._historique_salon = []
            self._actions_tour = []
            self._tampon_flux = ""
            self._masquer_flux()
            if isinstance(getattr(self.boucle, "_observations", None), list):
                self.boucle._observations.clear()
            if hasattr(self.boucle.modele, "fermer"):
                try:
                    self.boucle.modele.fermer()
                except Exception:
                    pass
            self.query_one("#salon", RichLog).clear()
            self._ajouter_entree({"type": "bienvenue"})
            self._texte_etat("session remise à neuf")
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
            self._horodatage = not self._horodatage
            self._reconstruire_salon()
            etat = "affichée" if self._horodatage else "masquée"
            self._ajouter_entree({"type": "note", "texte": f"heure des messages {etat}"})
            return
        if nom == "status":
            pct = calculer_pourcentage_contexte(self.boucle)
            nb_outils = self._compter_outils()
            nb_mem = self._compter_memoires()
            fournisseur = self.fournisseur_id or "auto"
            branche = self._branche or "hors dépôt Git"
            self._ajouter_entree({
                "type": "info",
                "texte": (
                    f"**État de Golem ({VERSION})**\n"
                    f"- **Modèle :** `{self.modele_nom}` (fournisseur : `{fournisseur}`)\n"
                    f"- **Dossier :** `{self._dossier}` (branche : `{branche}`)\n"
                    f"- **Contexte :** {pct}% utilisé\n"
                    f"- **Outils actifs :** {nb_outils} · **Souvenirs en mémoire :** {nb_mem}\n"
                    f"- **Sauvegarde :** `{self.chemin_etat.name}`"
                ),
            })
            return
        if nom == "context":
            pct = calculer_pourcentage_contexte(self.boucle)
            seuil = getattr(self.boucle, "seuil_debordement", 20000)
            obs = getattr(self.boucle, "_observations", []) or []
            taille_obs = sum(len(str(o)) for o in obs)
            try:
                taille_sys = len(self.boucle.prompt_constitution())
            except Exception:
                taille_sys = 0
            self._ajouter_entree({
                "type": "info",
                "texte": (
                    f"**Contexte ({pct}% utilisé)**\n"
                    f"- Base système : {taille_sys} caractères\n"
                    f"- Observations d'outils ({len(obs)}) : {taille_obs} caractères\n"
                    f"- Capacité courante : {seuil} caractères (tape `/compress` pour alléger)"
                ),
            })
            return
        if nom == "compress":
            avant, apres = _cmd.compacter_observations(self.boucle, garder=3)
            self._maj_chrome()
            self._ajouter_entree({
                "type": "note",
                "texte": f"contexte compacté : {avant} → {apres} observation(s) conservée(s)",
            })
            return
        if nom == "tools":
            noms = []
            try:
                noms = self.boucle.outils.noms()
            except Exception:
                pass
            lignes = ["**Outils actifs de Golem**"]
            for n in noms:
                lignes.append(f"- **{etiquette_outil(n)}** (`{n}`)")
            self._ajouter_entree({"type": "info", "texte": "\n".join(lignes)})
            return
        if nom == "memory":
            lignes = ["**Mémoire enregistrée**"]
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
            lignes.append(f"\nFichier : `{self.chemin_etat.parent / 'memoire' / 'MEMORY.md'}`")
            self._ajouter_entree({"type": "info", "texte": "\n".join(lignes)})
            return
        if nom == "diff":
            self._ajouter_entree({"type": "info", "texte": _cmd.lire_diff_git(Path.cwd())})
            return
        if nom == "version":
            self._ajouter_entree({
                "type": "note",
                "texte": f"Golem {VERSION} · interface Version 4",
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
            if not self._dernier_prompt:
                self._ajouter_entree({"type": "note", "texte": "aucun message précédent à relancer"})
                return
            self._envoyer_prompt(self._dernier_prompt)
            return
        if nom == "undo":
            # Retire la commande /undo elle-même puis le dernier échange utilisateur/réponse
            if self._historique_salon and self._historique_salon[-1].get("type") == "utilisateur":
                self._historique_salon.pop()
            dernier_txt = ""
            while self._historique_salon:
                e = self._historique_salon.pop()
                if e.get("type") == "utilisateur" and not str(e.get("texte", "")).startswith("/"):
                    dernier_txt = str(e.get("texte", ""))
                    break
            self._reconstruire_salon()
            if dernier_txt:
                self.query_one("#saisie", TextArea).load_text(dernier_txt)
                self._ajouter_entree({"type": "note", "texte": "dernier échange annulé, texte replacé dans la saisie"})
            else:
                self._ajouter_entree({"type": "note", "texte": "rien à annuler"})
            return
        if nom == "copy":
            if not self._derniere_reponse:
                self._ajouter_entree({"type": "note", "texte": "aucune réponse à copier"})
                return
            ok, msg = _cmd.copier_presse_papiers(self._derniere_reponse)
            self._ajouter_entree({"type": "note" if ok else "erreur", "texte": msg})
            return
        if nom == "save":
            chemin = _cmd.exporter_conversation(
                self._historique_salon, self.chemin_etat.parent, args
            )
            self._ajouter_entree({"type": "note", "texte": f"conversation exportée dans {chemin}"})
            return
        if nom == "modele":
            if not args:
                fournisseurs = ", ".join(f"`{n}`" for n in _providers.noms())
                modeles_agy = _cmd.lister_modeles_agy()
                exemples = (
                    ", ".join(f"`{m}`" for m in modeles_agy[:8])
                    if modeles_agy
                    else "`gemini-4-neon-high`, `gemini-4-neon-low`, `google-ai-studio:gemini-2.5-flash`, `openrouter:openai/gpt-4o`"
                )
                self._ajouter_entree({
                    "type": "info",
                    "texte": (
                        f"**Modèle actif :** `{self.modele_nom}` "
                        f"(fournisseur : `{self.fournisseur_id or 'auto'}`)\n\n"
                        f"- **Fournisseurs :** {fournisseurs}\n"
                        f"- **Exemples :** {exemples}\n"
                        f"- **Usage :** `/modele gemini-4-neon-low` ou `/modele openrouter:openai/gpt-4o`"
                    ),
                })
                return
            try:
                nouveau_modele, nom_m, fourn_id = _cmd.construire_nouveau_modele(
                    args, self.fournisseur_id
                )
            except ModeleError as exc:
                self._ajouter_entree({"type": "erreur", "texte": str(exc)})
                return
            ancien = self.boucle.modele
            if hasattr(ancien, "fermer"):
                try:
                    ancien.fermer()
                except Exception:
                    pass
            self.boucle.modele = nouveau_modele
            self.modele_nom = nom_m
            self.fournisseur_id = fourn_id
            if not self.is_headless and hasattr(nouveau_modele, "prechauffer"):
                self.run_worker(nouveau_modele.prechauffer, thread=True)
            self._maj_chrome()
            self._ajouter_entree({
                "type": "note",
                "texte": f"modèle basculé sur {nom_m} ({fourn_id})",
            })
            return

        # Commande slash inconnue : ne pas l'envoyer par erreur à l'IA
        suggestions = _cmd.suggerer_commandes(nom)
        conseil = (
            f" Tu voulais dire : {', '.join('/' + s for s in suggestions)} ?"
            if suggestions
            else " Tape /help pour voir la liste."
        )
        self._ajouter_entree({
            "type": "erreur",
            "texte": f"commande inconnue : /{nom}.{conseil}",
        })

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

    def _tourner(self, texte: str) -> None:
        """Le tour complet de la boucle, hors thread principal."""
        try:
            rapport = self.boucle.tourner(texte)
        except ModeleError as exc:
            self._emettre(self._clore_tour, None, f"échec : {exc}")
            return
        except Exception as exc:  # filet : le salon ne meurt jamais sur un tour
            self._emettre(self._clore_tour, None, str(exc))
            return
        self._emettre(self._clore_tour, rapport, None)

    def _clore_tour(self, rapport, erreur: str | None) -> None:
        self._occupe = False
        self._tampon_flux = ""
        self._masquer_flux()
        duree_totale = max(0.1, time.monotonic() - self._debut_tour)
        if self._actions_tour:
            self._ajouter_entree({
                "type": "outils",
                "actions": list(self._actions_tour),
                "duree": duree_totale,
            })
            self._actions_tour = []

        if erreur is not None:
            self._ajouter_entree({"type": "erreur", "texte": erreur})
            self._texte_etat("échec")
        elif rapport is not None:
            self._ecrire_rapport(rapport)
            self._persister()
            self._texte_etat(f"prêt · {duree_totale:.1f}s · {datetime.now():%H:%M}")
        else:
            self._texte_etat("prêt")

        self._maj_chrome()
        self.query_one("#saisie", TextArea).focus()

    def _sur_delta(self, morceau: str) -> None:
        """Reçoit un morceau de réponse en direct depuis le fil du modèle."""
        if not morceau:
            return
        try:
            self._emettre(self._afficher_delta, morceau)
        except Exception:
            pass

    def _afficher_delta(self, morceau: str) -> None:
        from rich.markup import escape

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

    def _ecrire_rapport(self, rapport) -> None:
        """La réponse de Golem avec son rond violet, rendue proprement."""
        if rapport.termine:
            reponse = (rapport.reponse or "(réponse vide)").strip()
            self._derniere_reponse = reponse
            self._ajouter_entree({"type": "reponse", "texte": reponse})
        else:
            self._ajouter_entree({
                "type": "inacheve",
                "tours": rapport.tours,
                "debordement": bool(rapport.debordement),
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
        p = self._palette()
        nb_outils = self._compter_outils()
        nb_mem = self._compter_memoires()
        mot_mem = "mémoires" if nb_mem > 1 else "mémoire"
        branche = f" ([{p['golem']}]{self._branche}[/])" if self._branche else ""
        return (
            f"[b][{p['text']}]GOLEM[/][/] [{p['golem']}]●[/] "
            f"[{p['dim']}]{VERSION}[/] [{p['border']}]·[/] "
            f"[{p['muted']}]{self._dossier}{branche}[/] [{p['border']}]·[/] "
            f"[{p['sec']}]◆ {nb_outils} outils · {nb_mem} {mot_mem}[/]"
        )

    def _texte_jauge(self) -> str:
        p = self._palette()
        pct = calculer_pourcentage_contexte(self.boucle)
        jauge = construire_jauge_contexte(pct, p)
        if self._occupe:
            etat = f"[{p['golem']}]◌ en cours[/]"
        else:
            etat = f"[{p['ok']}]● prêt[/]"
        return f"{jauge}  {etat}"

    def _texte_pied(self) -> str:
        p = self._palette()
        return (
            f"[{p['badge_fg']} on {p['badge_bg']}] AGENT [/] "
            f"[{p['muted']}]· {self.modele_nom} · {self._statut_courant} ·[/] "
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


if TEXTUAL:
    GolemConversation.CSS = CSS
