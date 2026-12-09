#!/usr/bin/env python3
"""
Golem : l'écran de conversation.
================================

Le client en terminal du harnais, au même niveau de design que les grands
harnais de la cartographie (Pi, Gemini CLI, Claude Code) : un écran plein
cadre, une conversation lisible, une barre d'état, des thèmes.

La règle de fond (Yohan, 09/12/2026) : **l'écran parle le langage courant.**
La Kabbale est la source du code, pas le vocabulaire de l'utilisateur. Ni
vessel, ni deveikut, ni tikkun à l'écran : ces noms vivent dans le code ;
la personne qui discute reçoit des cartes d'outils lisibles, des réponses
rendues, une barre d'état sobre.

Textual est la seule dépendance. Sans elle, `golem.py` retombe sur le REPL
sobre de `_discuter` (rien n'est perdu).
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

try:
    from textual.app import App, ComposeResult
    from textual.binding import Binding
    from textual.containers import Vertical
    from textual.widgets import RichLog, Static, TextArea

    TEXTUAL = True
except ImportError:  # pas de Textual : le REPL sobre prend le relais
    TEXTUAL = False

from runtime import BoucleAgent, ModeleError

VERSION = "V1"

# Les cinq vases, dits en langage courant. C'est la seule traduction que
# l'utilisateur voit : « écriture » plutôt que « ecrire », « délégation »
# plutôt que « deleguer ».
ETIQUETTES_OUTILS = {
    "lire": "lecture",
    "ecrire": "écriture",
    "chercher": "recherche",
    "executer": "exécution",
    "deleguer": "délégation",
}

# Une ligne du journal de la boucle : « [tour 2] outil ecrire → … ».
_JOURNAL = re.compile(r"^\[tour (\d+)\]\s+(.*)$")

# Limite d'affichage d'une observation d'outil : la boucle coupe déjà à
# LIMITE_OBSERVATION ; l'écran resserre pour rester lisible.
_LIMITE_CARTE = 600


def etiquette_outil(nom: str) -> str:
    """Le nom d'un vase, dit en langage courant."""
    return ETIQUETTES_OUTILS.get(nom, nom)


def analyser_journal(ligne: str) -> dict | None:
    """Décomposer une ligne du journal de la boucle en carte d'écran.

    Retourne None si la ligne n'est pas un événement d'écran (dans ce cas
    le REPL sobre l'affiche telle quelle). Les types :

    * ``reflexion`` : le modèle réfléchit (tour N) ;
    * ``outil``     : un vase est appelé (nom, arguments, résultat) ;
    * ``note``      : événement discret (contexte étendu, permission).
    """
    match = _JOURNAL.match(ligne)
    if not match:
        return None
    tour, reste = match.groups()
    if reste.startswith("prière au modèle") or reste.startswith(
        "le modèle répond"
    ):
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
        return {"type": "note", "texte": "contexte étendu pour tenir la conversation"}
    if reste.startswith("permission refusée") or reste.startswith("golem :"):
        return {"type": "note", "texte": reste}
    return {"type": "note", "texte": reste}


def texte_rapport(rapport) -> str:
    """Le rapport d'une course, en langage courant (jamais cabalistique)."""
    if rapport.termine:
        return rapport.reponse or "(réponse vide)"
    texte = f"La course n'a pas abouti ({rapport.tours} tours) : {rapport.echec}"
    if rapport.debordement:
        texte += " — contexte trop plein ; relance après réparation."
    return texte


CSS = """
Screen {
    background: #14100c;
    color: #e8dcc4;
}

#en-tete {
    dock: top;
    height: 1;
    background: #1e170f;
    color: #c9a227;
    border-bottom: solid #3a2e1a;
    padding: 0 1;
}

#salon {
    border: none;
    padding: 0 1;
    scrollbar-color: #3a2e1a $background;
}

#saisie {
    height: auto;
    max-height: 8;
    border-top: solid #3a2e1a ;
    background: #1a140d;
    padding: 0 1;
}

#saisie:focus {
    border-top: solid #c9a227 ;
}

#etat {
    dock: bottom;
    height: 1;
    background: #1e170f;
    color: #8a7a55;
    padding: 0 1;
}

.theme-clair Screen, Screen.theme-clair {
    background: #faf6ec;
    color: #2b2417;
}
"""


def discuter_tui(boucle: BoucleAgent, harnais, chemin_etat: Path,
                 modele_nom: str = "") -> int:
    """Ouvrir la conversation en écran plein cadre (Textual)."""
    if not TEXTUAL:
        raise ImportError("textual n'est pas installé")
    app = GolemConversation(
        boucle, harnais,
        Path(chemin_etat), modele_nom)
    # La boucle écrit son journal dans l'app : c'est ce qui transforme
    # « [tour 2]outil ecrire → … » en carte écran lisible.
    boucle._journal = app._journal
    app.run()
    return 0


class GolemConversation(App):
    """L'application Textual : un salon, une saisie, une barre d'état.

    Chaque message de l'utilisateur est un tour complet de la boucle ; la
    conversation continue dans le thread, le salon affiche les tours en
    direct (réflexion, cartes d'outils, réponse rendue), et l'état est
    persisté après chaque tour.
    """

    TITLE = "Golem"

    BINDINGS = [
        Binding("enter", "envoyer", "Envoyer", priority=True),
        Binding("ctrl+j", "saut_de_ligne", "Nouvelle ligne", priority=True),
        Binding("ctrl+t", "theme", "Thème clair/sombre", priority=True),
        Binding("ctrl+q", "quitter", "Quitter", priority=True),
    ]

    def __init__(self, boucle: BoucleAgent, harnais,
                 chemin_etat: Path, modele_nom: str) -> None:
        super().__init__()
        self.boucle = boucle
        self.harnais = harnais
        self.chemin_etat = chemin_etat
        self.modele_nom = modele_nom or "modèle simulé"
        self._occupe = False
        self._clair = False

    # ── Composition de l'écran ──────────────────────────────────

    def compose(self) -> ComposeResult:
        yield Static(self._texte_en_tete(), id="en-tete")
        yield RichLog(id="salon", markup=True, wrap=True)
        yield TextArea(
            id="saisie", placeholder="Écris ta tâche ou ta question…",
        )
        yield Static("  prêt", id="etat")

    def on_mount(self) -> None:
        salon = self.query_one("#salon", RichLog)
        salon.write(
            "[b]Golem[/b] est prêt. Pose ta question ou confie une tâche ; "
            "Entrée pour envoyer.\n"
        )
        self.query_one("#saisie", TextArea).focus()
        self._maj_en_tete()

    # ── La conversation ─────────────────────────────────────────

    def action_envoyer(self) -> None:
        if self._occupe:
            return
        zone = self.query_one("#saisie", TextArea)
        texte = zone.text.strip()
        if not texte:
            return
        zone.text = ""
        salon = self.query_one("#salon", RichLog)
        salon.write(f"[#c9a227][b]toi ›[/b][/]\n{texte}\n")
        self._occupe = True
        self._texte_etat("réfléchit…")
                # En mode piloté (tests), les workers en fil sont refusés :
        # le tour court alors dans le fil de l'application.
        if self.is_headless:
            # Mode piloté (tests) : pas de worker en fil, le tour court ici.
            self._tourner(texte)
        else:
            self.run_worker(self._tourner(texte), thread=True, exclusivee=True)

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
        salon = self.query_one("#salon", RichLog)
        if erreur is not None:
            salon.write(f"[red]échec[/red] : {erreur}\n")
        elif rapport is not None:
            self._ecrire_rapport(salon, rapport)
            chemin = self._persister()
            self._texte_etat(f"état sauvegardé à {datetime.now():%H:%M} · {chemin.name}")
        self._texte_etat("prêt")
        self.query_one("#saisie", TextArea).focus()

    def _ecrire_rapport(self, salon: RichLog, rapport) -> None:
        """La réponse du golem, rendue ; les échecs, dits en clair."""
        from rich.markdown import Markdown

        if rapport.termine:
            salon.write("\n")
            salon.write(Markdown(rapport.reponse or "(réponse vide)"))
            salon.write("\n")
        else:
            salon.write(f"[red]la course n'a pas abouti[/red] ({rapport.tours} tours)\n")
            if rapport.debordement:
                salon.write("le contexte était trop plein ; il a été réparé, "
                            "tu peux relancer\n")

    # ── Le journal de la boucle, traduit en cartes d'écran ──────

    def _emettre(self, fn, *args) -> None:
        """Renvoyer vers le fil de l'app, quel que soit le fil d'origine."""
        import threading

        if threading.current_thread() is threading.main_thread():
            fn(*args)
        else:
            self.call_from_thread(fn, *args)

    def _journal(self, ligne: str) -> None:
        """Reçoit chaque ligne du journal de la boucle (même thread)."""
        carte = analyser_journal(ligne)
        if carte is None or carte["type"] == "reflexion":
            return
        try:
            self._emettre(self._ecrire_carte, carte)
        except Exception:
            pass  # l'app peut être fermée pendant un tour

    def _ecrire_carte(self, carte: dict) -> None:
        salon = self.query_one("#salon", RichLog)
        if carte["type"] == "outil":
            resultat = carte["resultat"]
            if len(resultat) > _LIMITE_CARTE:
                resultat = resultat[:_LIMITE_CARTE] + "…"
            salon.write(
                f"[#8a7a55]▸ {carte['vase']} · {resultat}[/]\n"
            )
        elif carte["type"] == "note":
            salon.write(f"[dim]{carte['texte']}[/dim]\n")

    # ── État, persistance, thème ────────────────────────────────

    def _texte_en_tete(self) -> str:
        return f"◆ Golem {VERSION} · {self.modele_nom}"

    def _maj_en_tete(self) -> None:
        self.query_one("#en-tete", Static).update(self._texte_en_tete())

    def _texte_etat(self, texte: str) -> None:
        self.query_one("#etat", Static).update(f"  {texte}")

    def _persister(self) -> Path:
        from runtime import etat_du_harnais

        return etat_du_harnais(self.harnais).sauvegarder(self.chemin_etat)

    def action_saut_de_ligne(self) -> None:
        self.query_one("#saisie", TextArea).insert("\n")

    def action_theme(self) -> None:
        self._clair = not self._clair
        self.screen.toggle_class("theme-clair")

    def action_quitter(self) -> None:
        self.exit()


if TEXTUAL:
    GolemConversation.CSS = CSS
