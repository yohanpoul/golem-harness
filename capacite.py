"""Vérification locale du contenu final et de la place réservée à la réponse."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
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

    def __post_init__(self) -> None:
        if type(self.limite) is not int or self.limite <= 0 or not callable(self.compter):
            raise ValueError("Indique une limite positive et un compteur local.")

    def verifier(self, contenu: Union[dict, str], reserve: Optional[int]) -> None:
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
