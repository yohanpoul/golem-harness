"""Vérification locale du contenu final et de la place réservée à la réponse."""
from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import Callable, Optional, Union


class RefusContexte(Exception):
    """Aucune remise pour cet appel. Les appels antérieurs restent possibles."""


@dataclass(frozen=True)
class Fenetre:
    """Le compteur local et la réserve doivent employer la même unité.

    Le compteur mesure l'entrée seule sur une copie du corps HTTP final
    (sans les en-têtes) ou sur les textes observables du processus courant.
    """

    limite: int
    compter: Callable[[Union[dict, str]], int]
    par_fichier: bool = False

    def __post_init__(self) -> None:
        if type(self.limite) is not int or self.limite <= 0 or not callable(self.compter):
            raise ValueError("Indique une limite positive et un compteur local.")

    def verifier(self, contenu: Union[dict, str], reserve: Optional[int]) -> int:
        if type(reserve) is not int or reserve <= 0:
            raise RefusContexte(
                "Envoi suspendu. Fixe une réserve de réponse positive avec --max-tokens.")
        try:
            entree = self.compter(deepcopy(contenu))
        except Exception:
            entree = None
        if type(entree) is not int or entree < 0:
            raise RefusContexte(
                "Envoi suspendu. Le compteur local est indisponible ou invalide. "
                "Vérifie son réglage avant de réessayer.")
        if entree + reserve > self.limite:
            raise RefusContexte(
                f"Envoi suspendu. L’entrée ({entree}) et la place réservée à la réponse "
                f"({reserve}) dépassent la limite locale de {self.limite} unités. "
                "Découpe la demande ou réduis le contexte.")
        return entree


def texte_http(corps: dict) -> str:
    """Sérialisation commune à la mesure locale et aux deux transports HTTP."""
    return json.dumps(corps)


def charger_fenetre(limite: int, fichier: str) -> Fenetre:
    """Lire le découpage une fois. Le comptage lui-même se fait hors ligne."""
    try:
        module = import_module("tokenizers")
    except Exception:
        raise ValueError(
            "Le compteur local nécessite le module Python tokenizers. "
            "Vérifie son installation.") from None
    try:
        chemin = Path(fichier).expanduser()
        if not chemin.is_file():
            raise ValueError
        lecteur = module.Tokenizer.from_file(str(chemin))
        # Une configuration d'entraînement peut couper ou compléter les textes.
        lecteur.no_truncation()
        lecteur.no_padding()
    except Exception:
        raise ValueError(
            "Impossible de charger le fichier du compteur local. "
            "Vérifie le chemin et le format tokenizer.json.") from None

    def compter(contenu: Union[dict, str]) -> int:
        texte = texte_http(contenu) if isinstance(contenu, dict) else contenu
        taille = len(lecteur.encode(texte, add_special_tokens=False).ids)
        if texte and not taille:
            raise ValueError("Mesure vide pour une entrée non vide.")
        return taille

    return Fenetre(limite, compter, par_fichier=True)
