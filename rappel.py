"""Retrouver les messages humains explicitement visés dans le salon actif.

La lecture locale garde les mots de l’auteur et leur rang. Un rappel
n’accorde aucun droit d’agir.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Optional

from runtime import AVIS_DOUBLON, empreinte_demande


_CITATION = re.compile(r'«[^»]*»|“[^”]*”|"[^"\n]*"|`[^`\n]*`')
_REPRISE = re.compile(
    r"\b(?:reprends?|reprendre|repose|refais|renvoie|relance|reformule|réécris|réessaie|"
    r"répète|recommence|retente|rappelle)(?:-moi)?\s+"
    r"(?:(?:ma|mon|la|le|cette|ce|notre)\s+|l['’])"
    r"(?:(?:dernière?|dernier|même|précédente?|première?)\s+)?"
    r"(?:question|demande|message|opération|tâche|envoi|commande|tentative)\b"
    r"(?!\s+(?:suivante?|ci-dessous)\b)", re.I)
_NOUVEL_ESSAI = re.compile(
    r"^(?:renvoie|réessaie|réessaye|retente|recommence|relance|refais)\b", re.I)
_BREF = re.compile(
    r"(?:réessaie|réessaye|retente|recommence|refais[- ]le|renvoie[- ]la|"
    r"relance|encore une fois|la même chose)[. !?]*", re.I)
_CORRECTION = re.compile(
    r"\b(?:(?:ma|notre|cette|la dernière) (?:dernière )?(?:correction|rectification)|"
    r"corrigé[es]*|rectifié[es]*|révisé[es]*|mis(?:e|es)? à jour)\b", re.I)
_VALEUR_PRESENTE = re.compile(
    r"\b(?:corrigé[es]*|rectifié[es]*|révisé[es]*) (?:de |à |est |vaut |obligatoire )?[-+]?\d+"
    r"|\bje (?:corrige|rectifie)\b[^?]+[.!\n]", re.I)
_MODIFICATION = re.compile(
    r"^\s*(?:correction|rectification)\b|\b(?:je corrige|je rectifie|je modifie|je change|remplac\w*|désormais|"
    r"au lieu de|finalement|nouve(?:au|lle)|à la place)\b", re.I)
_RETRAIT = re.compile(
    r"(?:^|[.,!]\s*)(?:retire|annule)\b|\b(?:caduc|caduque|en attente|je (?:le |la |les )?retire|"
    r"retiré[es]*|j['’]annule|annulé[es]*|suspendu[es]*|indéterminé[es]*|à confirmer|"
    r"n['’]est plus valable|à préciser|ne tiens plus compte|ne veux plus|"
    r"oublie|à définir|non retenu[es]*)\b", re.I)
_IDENTIFIANT = re.compile(
    r"\b(?:[\w-]+\.[A-Za-z]{1,8}|[A-Z](?!['’])|[A-Za-z]+[-_]?\d+[\w-]*|"
    r"(?i:lot|dossier|ticket|commande|fiche|article|projet)\s+(?:n°\s*)?\d+)\b")
_NOM = re.compile(
    r"\b(?i:lot|dossier|ticket|commande|fiche|article|projet)\s+([A-ZÀ-ÖØ-Þ][\w-]+)\b")
_CHAMP = re.compile(
    r"\b(?:seuil|montant|date|couleur|valeur|adresse|nom|heure|prix|lieu|"
    r"destinataire|quantité|destination|libellé|limite|choix|code|plafond)\b", re.I)
_DECLARATION = re.compile(r"\b(?:est|vaut|fixé[es]*|retenu[es]*)\b", re.I)
_COMMUNS = frozenset(
    "pour avec dans alors sous mais cette sont plus cela comment combien quel quelle quels quelles "
    "après avant fais donne peux vous nous votre notre tous aussi encore veux faire autre suite "
    "aujourd’hui dernier dernière choix date valeur compte dossier sujet projet correction corrige".split())


@dataclass(frozen=True)
class Message:
    rang: int
    texte: str
    retabli: bool = False
    inacheve: bool = False

    @property
    def sujets(self) -> set[str]:
        texte = unicodedata.normalize("NFC", self.texte)
        noms = _IDENTIFIANT.findall(texte) + _NOM.findall(texte)
        return {s.casefold().replace("n°", "").replace(" ", "") for s in noms}

    @property
    def champs(self) -> set[str]:
        return set(_CHAMP.findall(self.texte.casefold()))

    def compatible(self, sujets: set[str], champs: set[str]) -> bool:
        return (not sujets or bool(sujets & self.sujets)) and (
            not champs or not self.champs or bool(champs & self.champs))

    def meme_sujet(self, autre: Message) -> bool:
        """Après une coupe, réserver un message en attente à une suite qui le vise."""
        if self.sujets and autre.sujets:
            return bool(self.sujets & autre.sujets)
        if self.champs and autre.champs:
            return bool(self.champs & autre.champs)

        def mots(texte: str) -> set[str]:
            return set(re.findall(r"\b\w{4,}\b", texte.casefold())) - _COMMUNS

        return bool(mots(self.texte) & mots(autre.texte))


def retablir(messages: list[Message], position: int) -> set[int]:
    """Repérer une déclaration que l'annulation d'une correction laisse en vigueur.

    Conserver seulement le rang antérieur. L'annulation d'une autre demande
    ou d'une phrase sans cible ne prouve rien sur le choix précédent.
    """
    avant: dict[tuple[str, str], int] = {}
    retablis: set[int] = set()
    for m in messages:
        if len(m.sujets) != 1 or len(m.champs) != 1 or "?" in m.texte:
            continue
        cible = (next(iter(m.sujets)), next(iter(m.champs)))
        if m.rang < position:
            if _DECLARATION.search(m.texte):
                avant[cible] = m.rang
        elif cible in avant and _modification(m.texte):
            retablis.add(avant[cible])
    return retablis


def _modification(texte: str) -> bool:
    texte = _CITATION.sub(" ", texte)
    return bool("?" not in texte and not _REPRISE.search(texte)
                and (_CORRECTION.search(texte) or _MODIFICATION.search(texte) or _RETRAIT.search(texte)))


def _retiree(texte: str) -> bool:
    # Un ancien choix caduc peut être suivi de sa nouvelle valeur.
    retraits = list(_RETRAIT.finditer(texte))
    if not retraits:
        return False
    suite = texte[retraits[-1].end():]
    return not (_MODIFICATION.search(suite) or _VALEUR_PRESENTE.search(suite))


def _manque(champs: set[str]) -> ValueError:
    champ = next(iter(champs)) if len(champs) == 1 else "valeur"
    return ValueError(f"Quelle valeur retenir pour « {champ} » ?"
                      if champ != "valeur" else "Quelle valeur corrigée dois-je retenir ?")


def retrouver(texte: str, precedents: list[Message], incertains: set[str]) -> Optional[list[int]]:
    """Indices de la projection demandée, ou None pour le fil normal.

    Limité aux références explicites. Deux sujets plausibles, un retrait
    ou une question absente appellent une précision, jamais un choix deviné.
    """
    intention = _CITATION.sub(" ", texte)
    reprise = bool(_REPRISE.search(intention))
    cible = Message(-1, texte)
    sujets, champs = cible.sujets, cible.champs
    if _NOUVEL_ESSAI.match(texte) and incertains:
        for precedent in reversed(precedents):
            if ((not sujets or sujets & precedent.sujets)
                    and empreinte_demande(precedent.texte) in incertains):
                raise ValueError(AVIS_DOUBLON)
    if not reprise and (_VALEUR_PRESENTE.search(texte) or re.search(
            r"\b(?:ci-dessous|suivante?s?)\b", intention, re.I)):
        return None
    rappel = bool((_CORRECTION.search(intention) or (reprise and "à jour" in intention.lower()))
                  and (reprise or "?" in texte or re.match(
                      r"(?:donne|rappelle|indique|précise|affiche|quel|selon|avec)\b", texte, re.I))
                  and (reprise or champs or sujets or re.search(
                      r"\b(?:ma|la dernière|cette|notre) (?:dernière )?correction\b", texte, re.I)))
    if not reprise and not rappel:
        if (_BREF.fullmatch(texte) and precedents
                and empreinte_demande(precedents[-1].texte) in incertains):
            raise ValueError(AVIS_DOUBLON)
        return None

    utiles: set[int] = set()
    if reprise:
        questions = (m for m in reversed(precedents)
                     if m.compatible(sujets, champs) and not _REPRISE.search(m.texte)
                     and ("?" in m.texte or "question" not in texte.casefold()))
        question = next(questions, None)
        if question is None:
            raise ValueError("Quelle question veux-tu reprendre ?")
        if empreinte_demande(question.texte) in incertains:
            raise ValueError(AVIS_DOUBLON)
        if question.inacheve:
            raise ValueError("Quelle question veux-tu reprendre ?")
        sujets = sujets or question.sujets
        champs = champs or question.champs
        utiles.add(question.rang)
        rappel |= bool(_CORRECTION.search(question.texte))

    if rappel:
        choix = [m for m in precedents if (m.retabli or _modification(m.texte))
                 and m.compatible(sujets, champs)]
        if not choix:
            raise _manque(champs)
        if len(set().union(*(m.sujets for m in choix))) > 1:
            raise ValueError("De quel dossier ou sujet parles-tu ?")
        if not champs and len(set().union(*(m.champs for m in choix))) > 1:
            raise ValueError("Quelle correction veux-tu reprendre ?")
        dernier = choix[-1]
        # Une affirmation postérieure sur exactement le même champ du
        # même sujet peut donner la nouvelle valeur sans le mot « corrige ».
        for m in precedents:
            if (m.rang > dernier.rang and "?" not in m.texte and _DECLARATION.search(m.texte)
                    and m.sujets == dernier.sujets and len(m.sujets) == 1
                    and m.champs == dernier.champs and len(m.champs) == 1):
                dernier = m
        # Une phrase comme « je retire cette date » ne répète pas la cible.
        # Rien ne permet d’affirmer que l’ancienne valeur s’applique encore.
        if sujets and any(m.rang > dernier.rang and not m.sujets and _modification(m.texte)
                         and m.compatible(set(), champs) for m in precedents):
            raise _manque(champs or dernier.champs)
        if _retiree(dernier.texte) or dernier.inacheve:
            raise _manque(champs or dernier.champs)
        if empreinte_demande(dernier.texte) in incertains:
            raise ValueError(AVIS_DOUBLON)
        utiles.add(dernier.rang)
    return sorted(utiles)
