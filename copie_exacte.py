"""Lecture locale des commandes explicites du client, avant toute mise en forme."""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


COPIER = "/copie-exacte"
ANNULER = "/annuler-copie"
AIDE = ("Indique le fichier sur la première ligne, par exemple /copie-exacte fiche.txt, "
        "puis le texte dès la ligne suivante, dans un seul message. "
        "Pour retirer une copie en attente, envoie /annuler-copie fiche.txt.")
PLUSIEURS_BLOCS = ("Commande refusée. L’éditeur a envoyé plusieurs blocs. "
                   "Si une copie reste en attente, refuse-la dans l’éditeur pour l’annuler. "
                   "Envoie la commande seule, sans pièce jointe ni contexte ajouté.")


def decrire_texte(texte: str) -> str:
    """Repères sur ce que l'éditeur a envoyé, sans publier un extrait de la valeur."""
    taille = len(texte.encode("utf-8"))
    sauts = texte.count("\n") + texte.count("\r") - texte.count("\r\n")
    espaces = len(texte) - len(texte.rstrip(" "))
    if espaces:
        fin = "1 espace final" if espaces == 1 else f"{espaces} espaces finaux"
    elif texte.endswith(("\n", "\r")):
        fin = "avec fin de ligne"
    elif texte.endswith("\t"):
        fin = "avec tabulation finale"
    elif texte[-1:].isspace():
        fin = "avec un caractère blanc final"
    else:
        fin = "sans espace final"
    octets = "octets" if taille > 1 else "octet"
    lignes = "sauts de ligne" if sauts > 1 else "saut de ligne"
    return f"Texte reçu ({taille} {octets}, {sauts} {lignes}, {fin})"


@dataclass(frozen=True, eq=False)
class Copie:
    """L'identité de cette demande, et non son contenu, rattache le vote."""
    chemin: str = ""
    contenu: Optional[str] = None
    erreur: str = ""
    reveil: threading.Event = field(default_factory=threading.Event)

    def cible(self, racine: Path) -> Path:
        """Refuser aussi les liens apparus pendant l'attente de l'accord."""
        cible = racine / self.chemin
        if (cible.resolve() != cible or cible.is_symlink()
                or (cible.exists() and not cible.is_file())):
            raise ValueError("Destination de copie invalide.")
        return cible


def commande_copie(blocs: list, limite: int) -> Optional[Copie]:
    """None laisse le dialogue ordinaire intact. Une commande incorrecte reste locale."""
    for bloc in blocs:
        if not isinstance(bloc, dict) or bloc.get("type") != "text":
            continue
        texte = bloc.get("text")
        if not isinstance(texte, str) or not texte.lstrip().startswith("/"):
            continue
        debut = texte.lstrip().split(None, 1)
        if not debut or debut[0].lower() not in (COPIER, ANNULER):
            continue
        entete, saut, valeur = texte.partition("\n")
        if saut:
            entete = entete.removesuffix("\r")
        action, _, chemin = entete.partition(" ")
        if len(blocs) != 1:
            return Copie(erreur=PLUSIEURS_BLOCS)
        if (action not in (COPIER, ANNULER)
                or not chemin or chemin != chemin.strip() or not chemin.isprintable()):
            return Copie(erreur=AIDE)
        relatif = Path(chemin)
        if (relatif.is_absolute() or not relatif.name or ".." in relatif.parts
                or str(relatif) != chemin or ".git" in relatif.parts
                or chemin == "etat.json"):
            return Copie(erreur="Choisis un fichier du dossier de la session avec un chemin relatif.")
        if len(texte) > limite:
            return Copie(chemin, erreur="Commande de copie trop longue. Réduis le texte et réessaie.")
        try:
            texte.encode("utf-8")
        except UnicodeError:
            return Copie(chemin, erreur="Texte de copie invalide en UTF-8.")
        if action == ANNULER:
            return Copie(chemin, erreur=AIDE if saut else "")
        if not valeur:
            return Copie(chemin, erreur="Aucun texte reçu à copier. " + AIDE)
        return Copie(chemin, valeur)
    return None
