#!/usr/bin/env python3
"""
Le lexique visible : la table qui rend chaque pièce en langage courant.
=======================================================================

Règle (Yohan, 11/12/2026) : Golem s'inspire de la Kabbale juive à 100 % pour
sa structure, son raisonnement et sa construction, mais le client ne voit
jamais cette source. C'est un harnais d'IA pour les mêmes clients qu'Hermès
Agent ou Claude Code : « mémoire étagée », « état de l'agent », « réparation
automatique ». Zéro mot de la source à l'écran.

Alors la Kabbale nomme les pièces *dans le code* (`noyau.py`, `partzufim.py`)
et ce module tient la table qui les rend au client. Tout ce qui s'affiche
passe par ici : le terminal, l'écran de conversation, la constitution donnée
au modèle.

    code (`noyau.py`)             écran (`lexique.py`)
    ──────────────────────────    ───────────────────────────────────
    `Ame.NEFESH`                  niveau 1/5 · mémoire des faits
    `StatutGolem.VIVANT`          actif
    `Golem.LETTRE_VIE` (אמת)      actif
    `deveikut`                    alignement
    `tikkun`                      réparation
    `vessel`                      contexte
    `mochin`                      capacité cognitive
    `birur` / étincelle           leçon tirée d'un échec
    `qelipah`                     origine d'un échec
    `zivvug`                      auto-réglage
    `kavanah`                     intention déclarée

`test_lexique.py` verrouille la règle : aucun mot de la colonne de gauche ne
doit atteindre l'écran.
"""

from __future__ import annotations

from noyau import Ame, Golem, StatutGolem

# ── Les cinq étages de mémoire, dits en technique ──────────────────────
# Un étage retient une chose ; il s'ouvre quand l'agent y monte. Rien ne se
# supprime : ce qui déborde descend à l'étage inférieur.
ETIQUETTES_AME = {
    Ame.NEFESH: "mémoire des faits",
    Ame.RUACH: "mémoire du caractère",
    Ame.NESHAMAH: "mémoire de la compréhension",
    Ame.CHAYAH: "mémoire de l'identité",
    Ame.YECHIDAH: "mémoire de l'essentiel",
}

# ── L'état de l'agent ──────────────────────────────────────────────────
ETIQUETTES_STAT = {
    StatutGolem.POUSSIERE: "non formé",
    StatutGolem.FORME: "formé, pas encore actif",
    StatutGolem.VIVANT: "actif",
    StatutGolem.DEBORDANT: "contexte saturé",
    StatutGolem.RETOUR: "éteint",
}

# ── La capacité cognitive (katnut / gadlut), dite en technique ─────────
ETIQUETTES_CAPA = {
    "katnut": "restreinte",
    "gadlut": "étendue",
    "transitional": "intermédiaire",
}

# ── L'origine d'un échec (nogah / tumah), dite en technique ────────────
ETIQUETTES_ORIG = {
    "nogah": "limite du contexte",
    "tumah": "mauvais choix",
}

# Les mots de la source qui ne doivent jamais atteindre l'écran. Sert de
# verrou dans `test_lexique.py`.
MOTS_DE_LA_SOURCE = (
    "vessel", "tikkun", "deveikut", "mochin", "birur", "étincelle",
    "kavanah", "shevirah", "qelipah", "klipah", "nefesh", "ruach",
    "neshamah", "chayah", "yechidah", "partzuf", "sefirot", "seder",
    "zekhirah", "katnut", "gadlut", "zivvug", "kelim", "kabbalistique",
    "kabbale", "Adam Kadmon", "tzimtzum", "hishtalsh'lut",
)


def _ame(ame):
    """Un étage, depuis son enum, son nom ou sa valeur. None si inconnu."""
    if isinstance(ame, Ame):
        return ame
    texte = str(ame)
    for variante in (texte.upper(), texte.lower(), texte.title()):
        try:
            return Ame[variante]
        except KeyError:
            pass
        try:
            return Ame(variante)
        except ValueError:
            pass
    return None


def niveau(ame) -> str:
    """L'étage de maturation atteint, en langage courant."""
    etage = _ame(ame)
    if etage is None:
        return "étape inconnue"
    return (f"niveau {etage.value}/5 · "
            f"{ETIQUETTES_AME.get(etage, 'mémoire')}")


def statut_de(etat) -> str:
    """Rend l'état de l'agent en technique : « actif », « contexte saturé »."""
    return ETIQUETTES_STAT.get(etat, str(etat))


def etat_du_golem(lettre: str) -> str:
    """Le kill-switch, dit en technique : « actif » ou « éteint »."""
    return "actif" if lettre == Golem.LETTRE_VIE else "éteint"


def capacite(mochin: str) -> str:
    """Rend la capacité cognitive en technique : « restreinte » ou « étendue »."""
    return ETIQUETTES_CAPA.get(mochin, str(mochin))


def origine(klipah: str) -> str:
    """Rend l'origine d'un échec en technique."""
    return ETIQUETTES_ORIG.get(klipah, str(klipah))


def alignement(colle) -> str:
    """Rend l'alignement à la source en technique : « tenu » ou « détaché ».

    Accepte un booléen (l'intention déclarée) ou un nombre entre 0 et 1
    (l'attachement mesuré pendant la course).
    """
    if isinstance(colle, (int, float)):
        colle = colle >= 0.5
    """Rend l'alignement à la source en technique : « tenu » ou « détaché »."""
    return "tenu" if colle else "détaché"

def retrait() -> str:
    """Le retrait du niveau 1, dit en technique : « place réservée »."""
    return "place réservée"


def lecons(rapport: dict) -> str:
    """Rend le rapport des leçons en technique (le `birur` du code).

    Exemple rendu : « échecs : 2 · leçons recueillies : 3 · leçons appliquées
    : 1 · par origine : limite du contexte : 2 · complétude : 1,0 % ».
    """
    par = rapport.get("par_klipah") or {}
    origines = (
        ", ".join(f"{origine(clef)} : {nombre}" for clef, nombre in sorted(par.items()))
        or "aucune"
    )
    fraction = rapport.get("sur_288", 0) or 0
    return (
        f"échecs : {rapport.get('qelipot', 0)} · "
        f"leçons recueillies : {rapport.get('etincelles', 0)} · "
        f"leçons appliquées : {rapport.get('elevees', 0)} · "
        f"par origine : {origines} · "
        f"complétude : {_pourcentage(fraction)}"
    )


def _pourcentage(fraction: float) -> str:
    """Un ratio entre 0 et 1, rendu en pourcentage lisible."""
    return f"{round(fraction * 100, 1)} %"
