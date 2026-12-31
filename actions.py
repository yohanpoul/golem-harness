"""Bilan local de l’éditeur. Seule la paire complète est comparable."""
from __future__ import annotations

import hmac
import json
import re
import secrets
import shlex
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Optional


_AIDE = ("Envoie /actions seule ou /actions verifier référence motif [dossier] "
         "sur une seule ligne, sans pièce jointe. Mets les valeurs avec espaces entre guillemets.")
_INDISPONIBLE = "Vérification indisponible. Consulte /actions dans cette conversation."
_CLE = secrets.token_bytes(32)


def _empreinte(reference: str, motif: str, chemin: str) -> bytes:
    # Le découpage des deux chaînes compte, tout comme les blancs et la casse.
    paire = json.dumps([reference, motif, chemin], ensure_ascii=True).encode("ascii")
    return hmac.digest(_CLE, paire, "sha256")


@dataclass(frozen=True)
class Recherche:
    reference: str
    empreinte: bytes = field(repr=False)


@dataclass(frozen=True)
class Bilan:
    texte: str
    recherches: tuple[Recherche, ...] = ()


@dataclass
class _Attente:
    appel: str
    observe: bool = False
    recherche: Optional[Recherche] = None


_attente: ContextVar[Optional[_Attente]] = ContextVar("recherche_editeur", default=None)


@contextmanager
def demande():
    """Isoler les observations d’une demande, même lors d’une interruption."""
    jeton = _attente.set(None)
    try:
        yield
    finally:
        _attente.reset(jeton)


def attendre(appel: str) -> None:
    _attente.set(_Attente(appel))


def observer(motif: str, chemin: str) -> None:
    """À l’entrée de l’outil natif, après les permissions et avant la lecture."""
    attente = _attente.get()
    if attente is None:
        return
    if attente.observe:
        attente.recherche = None  # Plusieurs entrées pour un seul résultat.
        return
    attente.observe = True
    if (isinstance(motif, str) and motif and isinstance(chemin, str)
            and motif.isprintable() and chemin.isprintable()):
        # Le numéro d’appel seul peut être réutilisé après reconnexion.
        numero = attente.appel.rsplit(":", 1)[-1]
        reference = numero + "-" + secrets.token_hex(6)
        attente.recherche = Recherche(reference, _empreinte(reference, motif, chemin))


def terminer(appel: str) -> Optional[Recherche]:
    """La permission sans entrée native ou sans résultat ne fournit aucune preuve."""
    attente = _attente.get()
    if attente is None or attente.appel != appel:
        return None
    _attente.set(None)
    return attente.recherche


def commande(blocs: list) -> Optional[str]:
    """None pour le dialogue. Une commande ambiguë reste locale, même en plusieurs blocs."""
    if not isinstance(blocs, list):
        return None
    textes = [b["text"] for b in blocs if isinstance(b, dict) and b.get("type") == "text"
              and isinstance(b.get("text"), str)]
    debut = ""
    for texte in textes:
        if re.match(r"^\s*/actions(?:\s|$)", texte, re.IGNORECASE):
            return texte.strip() if len(blocs) == 1 else ""
        # Un éditeur peut découper le nom lui-même après un bloc de contexte.
        if texte.lstrip().startswith("/"):
            debut = ""
        debut += texte.lstrip()[:9].lower()
        if re.match(r"^/actions(?:\s|$)", debut):
            return ""
        if not "/actions".startswith(debut):
            debut = ""
    return None


def consulter(texte: str, bilan: Optional[Bilan]) -> tuple[str, str]:
    if texte.lower() == "/actions":
        if bilan is None:
            return "Aucune demande terminée dans cette conversation.", "end_turn"
        suite = ("\nPour comparer, envoie `/actions verifier référence motif [dossier]`."
                 if bilan.recherches else "")
        return bilan.texte + suite, "end_turn"
    if not texte.isprintable():
        return _AIDE, "refusal"
    lecteur = shlex.shlex(texte, posix=True)
    lecteur.whitespace_split = True
    lecteur.commenters = ""
    lecteur.escape = ""  # Conserver chaque barre inverse.
    try:
        mots = list(lecteur)
    except ValueError:
        return _AIDE, "refusal"
    if (len(mots) not in (4, 5) or mots[0].lower() != "/actions"
            or mots[1].lower() not in ("verifier", "vérifier") or not mots[3]):
        return _AIDE, "refusal"
    _, _, reference, motif, *dossier = mots
    if bilan is not None:
        for recherche in bilan.recherches:
            if recherche.reference == reference:
                fourni = _empreinte(reference, motif, dossier[0] if dossier else "")
                if hmac.compare_digest(recherche.empreinte, fourni):
                    return "Les deux arguments correspondent.", "end_turn"
                return "Au moins un des deux arguments diffère.", "end_turn"
    return _INDISPONIBLE, "refusal"
