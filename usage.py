"""Comptes reçus pour une tentative. Aucun texte, en-tête ou prix conservé."""
from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import Optional


def _nombre(n: object) -> bool:
    return type(n) is int and 0 <= n < 2**63


@dataclass
class Appel:
    """La mesure préalable et les chiffres déclarés ont des unités distinctes."""

    protocole: str
    estimation: Optional[int] = None
    reserve: Optional[int] = None
    etat: str = "absent"
    entree: Optional[int] = None
    sortie: Optional[int] = None
    total: Optional[int] = None
    cache_lu: Optional[int] = None
    cache_ecrit: Optional[int] = None
    hors_cache: Optional[int] = None
    pensees: Optional[int] = None
    outils: Optional[int] = None

    def _lire(self, donnees: dict, **cles: str) -> None:
        # Les paquets sont des instantanés cumulatifs. Une omission ne remet
        # pas le compteur à zéro. Une diminution rend le bilan douteux.
        for champ, cle in cles.items():
            n = donnees.get(cle)
            if n is None:
                continue
            ancien = getattr(self, champ)
            if not _nombre(n) or (ancien is not None and n < ancien):
                self.etat = "invalide"
                return
            setattr(self, champ, n)

    def relever(self, usage: object, *, amorce: bool = False) -> None:
        """Une déclaration mal formée ne doit jamais interrompre la réponse."""
        if usage is None or self.etat == "invalide":
            return
        if not isinstance(usage, dict):
            self.etat = "invalide"
            return
        self.etat = "partiel"
        if self.protocole == "anthropic":
            self._lire(usage, hors_cache="input_tokens", cache_lu="cache_read_input_tokens",
                       cache_ecrit="cache_creation_input_tokens")
            if not amorce:
                self._lire(usage, sortie="output_tokens")
            if self.hors_cache is not None and self.cache_lu is not None and self.cache_ecrit is not None:
                self.entree = self.hors_cache + self.cache_lu + self.cache_ecrit
                if self.sortie is not None:
                    self.total = self.entree + self.sortie
        elif self.protocole == "code-assist":
            self._lire(usage, entree="promptTokenCount", sortie="candidatesTokenCount",
                       total="totalTokenCount", cache_lu="cachedContentTokenCount",
                       pensees="thoughtsTokenCount", outils="toolUsePromptTokenCount")
        else:
            self._lire(usage, entree="prompt_tokens", sortie="completion_tokens", total="total_tokens")
            details = usage.get("prompt_tokens_details")
            if isinstance(details, dict):
                self._lire(details, cache_lu="cached_tokens", cache_ecrit="cache_write_tokens")
            elif details is not None:
                self.etat = "invalide"

    def confirmer(self) -> None:
        """À appeler seulement après validation du texte par le connecteur."""
        if self.etat != "partiel":
            return
        if self.entree is not None and (self.cache_lu or 0) + (self.cache_ecrit or 0) > self.entree:
            self.etat = "invalide"
            return
        somme = (self.entree or 0) + (self.sortie or 0) + (self.pensees or 0) + (self.outils or 0)
        if self.total is not None and (self.total < somme or not _nombre(self.total)):
            self.etat = "invalide"
        elif None not in (self.entree, self.sortie, self.total):
            self.etat = "complet" if self.total == somme else "invalide"

    @classmethod
    def restaurer(cls, d: dict) -> Appel:
        """Ne pas afficher de texte libre lu dans les statistiques d'un fichier."""
        if not isinstance(d, dict) or d.get("protocole") not in (
                "openai", "anthropic", "code-assist", "programme", "autre"):
            raise ValueError
        if d.get("etat") not in ("absent", "partiel", "invalide", "complet"):
            raise ValueError
        for f in fields(cls):
            if f.name not in ("protocole", "etat") and d.get(f.name) is not None and not _nombre(d[f.name]):
                raise ValueError
        a = cls(**d)
        if a.etat == "complet":
            a.etat = "partiel"
            a.confirmer()
            if a.etat != "complet":
                raise ValueError
        return a

    def decrire(self, rang: int) -> str:
        titre = f"Appel {rang}"
        if self.estimation is not None:
            titre += f" · estimation locale de {self.estimation} unités en entrée"
        if self.reserve is not None:
            if self.protocole == "programme":
                titre += f" · réserve locale de {self.reserve} unités"
            else:
                titre += f" · plafond demandé de {self.reserve} jetons"
        if self.etat == "absent":
            return titre + " · aucun bilan de jetons reçu"
        if self.etat == "invalide":
            return titre + " · bilan de jetons incohérent"
        valeurs = [("entrée", self.entree), ("sortie", self.sortie), ("total", self.total),
                   ("cache lu", self.cache_lu), ("cache écrit", self.cache_ecrit),
                   ("réflexion", self.pensees), ("outils", self.outils)]
        if self.entree is None:
            valeurs.append(("entrée hors cache", self.hors_cache))
        etat = "Jetons déclarés" if self.etat == "complet" else "Bilan partiel en jetons"
        return titre + "\n" + " · ".join([etat] + [f"{k} {v}" for k, v in valeurs if v is not None])


def decrire_appels(appels: tuple[Appel, ...]) -> str:
    if not appels:
        return "Aucun appel engagé."
    lignes = [a.decrire(i) for i, a in enumerate(appels, 1)]
    return "\n".join(lignes + ["Capacité distante et montant facturé inconnus."])


@dataclass
class Activite:
    """Cumuls locaux du salon et détail du dernier tour clos, sans somme de jetons."""

    tours: int = 0
    outils: int = 0
    demandes: int = 0
    reponses: int = 0
    duree: float = 0.0
    appels: Optional[tuple[Appel, ...]] = None
    incomplet: bool = False

    def sauvegarder(self) -> dict:
        valeurs = asdict(self)
        if self.appels is not None:
            valeurs["appels"] = [{k: v for k, v in appel.items() if v is not None}
                                 for appel in valeurs["appels"]]
        return valeurs

    @classmethod
    def restaurer(cls, d: object) -> Activite:
        if not isinstance(d, dict):
            return cls(incomplet=True)
        try:
            if not all(_nombre(d[k]) for k in ("tours", "outils", "demandes", "reponses")):
                raise ValueError
            if type(d["duree"]) not in (int, float) or not 0 <= d["duree"] < 2**63:
                raise ValueError
            if type(d["incomplet"]) is not bool:
                raise ValueError
            valeurs = dict(d)
            if d["appels"] is not None:
                if not isinstance(d["appels"], list):
                    raise ValueError
                valeurs["appels"] = tuple(Appel.restaurer(a) for a in d["appels"])
            return cls(**valeurs)
        except (TypeError, KeyError, ValueError):
            return cls(incomplet=True)

    def decrire(self, en_cours: bool) -> str:
        lignes = ["**Utilisation de la session**"]
        if self.incomplet:
            lignes.append("Les statistiques antérieures à la reprise manquent.")
        lignes.extend([
            f"{self.tours} tour{'s' if self.tours > 1 else ''} clos · "
            f"{self.outils} action{'s' if self.outils > 1 else ''} d’outil · {self.duree:.1f} s",
            f"{self.demandes} caractères de demande · {self.reponses} caractères de réponse affichée",
        ])
        if en_cours:
            lignes.append("Le tour en cours est exclu.")
        if self.tours:
            lignes.append("**Dernier tour clos**")
            if self.appels is None:
                lignes.append("Détail des appels indisponible.")
            else:
                lignes.extend(decrire_appels(self.appels).splitlines())
        return "\n\n".join(lignes)
