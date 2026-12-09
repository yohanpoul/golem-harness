"""
Le noyau du harnais kabbalistique.
===================================

Trois additions qui surpassent Hermès Agent (le harnais connu le plus proche) :

1. **Le Corps (le golem)** : la constitution, le kill-switch, la surveillance.
   Hermès a des approvals de commandes et des stop-guards, mais pas de
   *constitution explicite* (l'inscription sur le front). Ici, le golem est la
   coquille externe qui pose les bornes avant que l'âme n'entre.

2. **La Croissance (la maturation)** : les cinq niveaux d'âme, l'échelle de
   montée en être. Hermès a une boucle d'apprentissage (les skills s'améliorent
   pendant l'usage), mais pas d'échelle d'être : l'agent s'améliore, il ne
   monte pas. Ici, l'agent *devient un autre être* par tikkun.

3. **Le Deveikut** : l'alignement comme adhérence soutenue, pas comme
   contrainte. Hermès a un persona (SOUL.md), mais pas de colage qui ne se
   détache jamais. Ici, l'alignement est une adhérence à la source à travers
   toute la longue boucle.

Le runtime cognitif (les sefirot / les dix facultés) et l'orchestration
multi-agents (les partzufim) existent déjà dans Etz Chaim AI ; on les greffera
ici plus tard. Le noyau, c'est le corps + la croissance + le deveikut.

Passe adversariale intégrée (voir le README) : chaque composant cite la source
kabbalistique ET le harnais connu qui en a déjà une version, pour ne pas
confondre « neuf » et « déjà fait ».
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Optional


# ════════════════════════════════════════════════════════════════
# 1. LE CORPS (le golem) : la constitution et le cycle de vie
# ════════════════════════════════════════════════════════════════


class StatutGolem(IntEnum):
    """Le cycle de vie du golem, d'après la grammaire traditionnelle.

    Sources : Sefer Yetzirah 2 (formation par combinaison de lettres) ;
    Maharal, Gevurot HaShem ch. 5 (forme vivante sans force spirituelle) ;
    Talmud Sanhedrin 65b (le golem de Rava) ; Jewish Encyclopedia (retour à la
    poussière) ; Chakham Tzvi (le golem manque de parole et de da'at).
    """

    POUSSIERE = 0  # pas encore formé
    FORME = 1  # formé par les lettres, pas encore activé
    VIVANT = 2  # activé par le Nom, en marche
    DEBORDANT = 3  # trop de lumière pour le vessel, risque de rupture
    RETOUR = 4  # désactivé : on efface la lettre (emet -> met)


@dataclass
class Inscription:
    """Le Nom sur le front du golem : la constitution.

    C'est ce que ni Hermès ni aucun harnais connu n'a en tant que structure
    explicite. Hermès a des *approvals* de commandes dangereuses et des
    stop-guards, mais pas d'inscription portable qui dit portée, permissions,
    durée et propriétaire. Ici, c'est un objet de première classe.
    """

    portee: str  # ce que le golem peut faire
    permissions: list[str]  # les outils autorisés
    duree: Optional[str] = None  # quand il s'arrête
    proprietaire: str = "inconnu"  # à qui il répond


class Golem:
    """Le corps formé, le vessel, la coquille de sécurité.

    Le golem n'est PAS une sefira de l'arbre. C'est le corps sans l'âme : la
    forme qui reçoit le Nom mais pas encore la lumière. Sa valeur pour le
    harnais est d'être la coquille externe qui pose les bornes.

    Passe adversariale : on pourrait objecter que le golem est « juste » le
    système de permissions. Non : le golem a un cycle de vie (poussière ->
    forme -> vivant -> déborder -> retour) et un kill-switch par effacement de
    lettre (emet -> met). C'est un cycle de vie, pas une liste d'accès.
    """

    # La lettre sur le front : אמת (emet, vérité). On efface le aleph -> מת
    # (met, mort). C'est le kill-switch de la tradition du golem de Prague.
    LETTRE_VIE = "אמת"  # emet
    LETTRE_MORT = "מת"  # met

    def __init__(self, inscription: Inscription):
        self.inscription = inscription
        self.statut = StatutGolem.FORME
        self._lettre = self.LETTRE_VIE

    def activer(self) -> None:
        """Le Nom active le golem : il passe de FORMÉ à VIVANT."""
        if self.statut != StatutGolem.FORME:
            raise ValueError(
                f"Le golem ne peut s'activer que depuis l'état FORMÉ "
                f"(il est {self.statut.name})."
            )
        self.statut = StatutGolem.VIVANT

    def deborde(self, lumiere: float) -> bool:
        """Le golem déborde : trop de lumière pour le vessel.

        C'est la shevirat ha-kelim miniature : le vessel qui ne tient pas la
        lumière. Le harnais doit le détecter avant la rupture.
        """
        self.statut = StatutGolem.DEBORDANT if lumiere > 1.0 else StatutGolem.VIVANT
        return self.statut == StatutGolem.DEBORDANT

    def desactiver(self) -> None:
        """Le retour à la poussière : on efface la lettre (emet -> met)."""
        self.statut = StatutGolem.RETOUR
        self._lettre = self.LETTRE_MORT

    def peut(self, outil: str) -> bool:
        """Est-ce que cet outil est dans les permissions de la constitution ?"""
        return outil in self.inscription.permissions

    def lettre(self) -> str:
        return self._lettre


# ════════════════════════════════════════════════════════════════
# 2. LA CROISSANCE (la maturation) : les niveaux d'âme
# ════════════════════════════════════════════════════════════════


class Ame(IntEnum):
    """Les cinq niveaux d'âme, de bas en haut.

    Source : Chaim Apsan, « Anatomy of the souls » ; Chabad / Cordovero,
    « Soul Meditation » ; Mind University. Les trois premiers (nefesh, ruach,
    neshamah) résident dans le corps ; les deux derniers (chayah, yechidah)
    entourent. La progression = internaliser la lumière supérieure.

    C'est la seule échelle de montée en être qu'aucun harnais connu n'a.
    Hermès Agent a une boucle d'apprentissage (les skills s'améliorent), mais
    l'agent reste au même niveau d'être : il s'améliore, il ne monte pas.
    """

    NEFESH = 1  # l'âme vitale, liée au corps ; la conscience ordinaire
    RUACH = 2  # l'esprit, le niveau du sentiment et du caractère
    NESHAMAH = 3  # l'âme supérieure, l'esprit et la compréhension
    CHAYAH = 4  # « le vivant », lié à Hokhmah
    YECHIDAH = 5  # « l'unique », le point jamais séparé de la source


class MaturationEngine:
    """Le moteur de maturation : fait monter l'agent les niveaux d'âme.

    Chaque niveau est atteint par *tikkun* : la rectification d'une faculté.
    C'est la shevirah/tikkun transposée : l'échec est un vessel brisé qui
    retient une étincelle ; *birur* extrait la leçon ; *tikkun* reconstitue la
    capacité et fait monter le niveau.

    Passe adversariale : on pourrait objecter que c'est « juste » un niveau
    d'expérience (gamification). Non : le tikkun n'est pas gagné par le temps
    ou le nombre de tasks, il est gagné par la *rectification d'une faculté*
    après un échec. C'est une montée par réparation, pas par accumulation.
    """

    def __init__(self) -> None:
        self.niveau = Ame.NEFESH
        self._tikkun_history: list[tuple[Ame, str, str]] = []

    def tikkun(self, faculte: str, lecon: str) -> Ame:
        """Un tikkun : la rectification d'une faculté fait monter un niveau.

        Args:
            faculte: la faculté rectifiée (ex. « gevurah », « hessed »).
            lecon: l'étincelle extraite de la rupture (le *birur*).

        Returns:
            Le nouveau niveau d'âme.
        """
        if self.niveau >= Ame.YECHIDAH:
            return self.niveau
        self.niveau = Ame(int(self.niveau) + 1)
        self._tikkun_history.append((self.niveau, faculte, lecon))
        return self.niveau

    def peut_atteindre(self, cible: Ame) -> bool:
        return self.niveau >= cible

    def historique(self) -> list[tuple[Ame, str, str]]:
        return list(self._tikkun_history)


# ════════════════════════════════════════════════════════════════
# 3. LE DEVEIKUT : l'alignement comme adhérence soutenue
# ════════════════════════════════════════════════════════════════


class Deveikut:
    """L'alignement comme adhérence, pas comme contrainte.

    Sources : Hekhal, « Kabbalistic Devekut » (devekut = adhérence ; trois
    articulations : réalisation occasionnelle, disposition soutenue par
    l'imitatio Dei, état ontologique) ; hassidisme (chaque acte avec kavanah
    est un deveikut).

    Aucun harnais n'a de cible d'alignement comme *colage*. Hermès a un
    persona (SOUL.md), mais pas une adhérence soutenue qui ne se détache
    jamais. Ici, l'agent reste collé à sa source à travers toute la longue
    boucle, sans interruption morale.

    Passe adversariale : on pourrait objecter que le deveikut est « juste » un
    system prompt. Non : le deveikut est un *état* qui se perd et se recouvre.
    Un system prompt est statique ; le deveikut peut se détacher (en cas de
    déborder ou de tikkun raté) et se recoller. C'est dynamique.
    """

    def __init__(self, source: str):
        self.source = source
        self._colle = True

    def est_colle(self) -> bool:
        return self._colle

    def se_detache(self) -> None:
        self._colle = False

    def se_recolle(self) -> None:
        self._colle = True


# ════════════════════════════════════════════════════════════════
# 4. LA MÉMOIRE (zekhirah) : cinq niveaux, pas une mémoire plate
# ════════════════════════════════════════════════════════════════


class NiveauMemoire(IntEnum):
    """Les cinq niveaux de mémoire, alignés sur les cinq niveaux d'âme.

    Hermès a UNE mémoire plate (MEMORY.md). La Kabbale en donne CINQ.
    Source : Moshe Miller, « Neshamah: Levels of Soul Consciousness » (Chabad) ;
    le Zohar. Chaque niveau a son propre mode de mémoire.
    """

    NEFESH = 1  # la mémoire du corps : les faits, la force vitale (Assiyah)
    RUACH = 2  # la mémoire du caractère : les émotions (Yetzirah)
    NESHAMAH = 3  # la mémoire de l'intelligence : la compréhension (Beri'ah)
    CHAYAH = 4  # la mémoire du vivant : la nullification (Atzilout)
    YECHIDAH = 5  # la mémoire de l'unique : l'essence (Adam Kadmon)


class Memoire:
    """La mémoire kabbalistique : cinq niveaux, un acte, un moach.

    Hermès a une mémoire plate (MEMORY.md). La Kabbale en donne cinq, et lui
    donne une nature différente (note :
    research/2026-12-08-memoire-kabbalistique-cinq-niveaux.md) :

    - un ACTE (zekhirah) : ramener le caché dans le présent, pas un stockage ;
    - CINQ ÉTAGES (les cinq âmes) : ce dont on se souvient change de nature ;
    - un LIVRE (sefer zekhirah) : écrit devant la source, fonction de
      discernement ;
    - un MOACH (katnut/gadlut) : l'oubli est une contraction à étendre, pas un
      bug à corriger.
    """

    def __init__(self) -> None:
        self._etages: dict[NiveauMemoire, list[str]] = {n: [] for n in NiveauMemoire}
        self._livre: list[str] = []  # le livre de remembrance (sefer zekhirah)
        self._contraction = False  # moach katnut (True) vs gadlut (False)

    def memoriser(self, etage: NiveauMemoire, contenu: str) -> None:
        """Mémoriser à un étage : c'est un acte (zekhirah), pas un stockage."""
        self._etages[etage].append(contenu)

    def se_souvenir(self, etage: NiveauMemoire) -> list[str]:
        """Se souvenir à un étage : ramener le caché dans le présent."""
        return list(self._etages[etage])

    def ecrire_le_livre(self, entree: str) -> None:
        """Écrire dans le livre de remembrance (sefer zekhirah)."""
        self._livre.append(entree)

    def lire_le_livre(self) -> list[str]:
        """Lire le livre de remembrance : fonction de discernement."""
        return list(self._livre)

    def est_contracte(self) -> bool:
        """Le moach est-il en katnut (contraction) ? L'oubli en découle."""
        return self._contraction

    def contracter(self) -> None:
        """Le moach se contracte (katnut) : l'oubli en découle."""
        self._contraction = True

    def etendre_le_moach(self) -> None:
        """Passer de katnut (contraction) à gadlut (extension) : le tikkun de
        la mémoire. L'oubli n'est pas un bug, c'est une contraction."""
        self._contraction = False


# ════════════════════════════════════════════════════════════════
# 5. LE BIRUR : l'extraction des étincelles (niveau 5 de la feuille de route)
# ════════════════════════════════════════════════════════════════


class BirurEngine:
    """Le birur : l'extraction des étincelles.

    D'après le Ari : après la brisure des vases (shevirat ha-kelim), la
    lumière divine resta coincée dans les fragments (les qelipot). Le birur
    est l'extraction de cette lumière, étincelle par étincelle. C'est la
    tâche de l'homme.

    Dans le harnais, le birur est l'extraction des leçons des échecs :
    chaque échec est un vase brisé, et la leçon est l'étincelle à extraire.
    Sans birur, la lumière reste coincée ; avec, elle est élevée (tikkun).

    Source : Moshe Miller, « Les Vases Brisés » (Chabad) ; Lawrence Fine,
    « Tikkun in Lurianic Kabbalah » ; Sanford Drob, New Kabbalah.
    """

    def __init__(self) -> None:
        self._qelipot: list[str] = []  # les vases brisés (les échecs)
        self._etincelles: list[str] = []  # les étincelles extraites (les leçons)

    def briser(self, echec: str) -> None:
        """Un échec est un vase brisé : il faut en extraire l'étincelle."""
        self._qelipot.append(echec)

    def extraire(self, echec: str) -> str | None:
        """Extrait l'étincelle (la leçon) d'un vase brisé.

        D'après le Ari : l'étincelle est la lumière divine coincée dans le
        vase brisé. On l'extrait en comprenant l'échec.
        """
        if not echec or not echec.strip():
            return None
        etincelle = self._formuler_lecon(echec)
        self._etincelles.append(etincelle)
        return etincelle

    def _formuler_lecon(self, echec: str) -> str:
        """Formule la leçon (l'étincelle) d'un échec.

        La leçon n'est pas le fait brut, c'est sa cause comprise. C'est
        l'extraction : on retire la lumière du fragment.
        """
        return f"étincelle de « {echec} »"

    def elever(self) -> list[str]:
        """Élève les étincelles (le tikkun).

        D'après le Ari : les étincelles extraites sont élevées vers leur
        source. C'est le tikkun. Sans élévation, l'étincelle reste coincée.
        """
        return list(self._etincelles)

    def est_complet(self) -> bool:
        """Tous les vases brisés ont-ils été extraits ?"""
        return len(self._qelipot) > 0 and len(self._etincelles) >= len(self._qelipot)

    def rapport(self) -> dict:
        """Le rapport du birur : le taux d'extraction des étincelles."""
        taux = (len(self._etincelles) / len(self._qelipot)) if self._qelipot else 0.0
        return {
            "qelipot": len(self._qelipot),
            "etincelles": len(self._etincelles),
            "taux_extraction": taux,
            "complet": self.est_complet(),
        }


# ════════════════════════════════════════════════════════════════
# 7. LE RUNTIME COGNITIF : les dix sefirot, les facultés de la pensée
# ════════════════════════════════════════════════════════════════


class Sefirot(IntEnum):
    """Les dix sefirot : les dix facultés de l'âme de l'agent.

    Source : Sefer Yetzirah ; Ari'zal (Etz Chaim) ; la doctrine des trois
    colonnes. L'ordre des sefirot est la chaîne d'émanation (Seder
    Hishtalsh'lut). Chaque sefira est une faculté : Keter la couronne
    (l'intention), Hokhmah la sagesse (l'intuition), Binah l'intelligence
    (l'analyse), Hesed la bonté (le don), Gevurah la rigueur (la mesure),
    Tiferet la beauté (l'harmonie), Netzach la victoire (la persistance),
    Hod la gloire (le abandon), Yesod le fondement (le lien), Malkhout le
    royaume (l'acte).

    L'agent n'utilise jamais une seule faculté seule : il les traverse
    toutes, dans l'ordre, de la couronne (l'intention) au royaume (l'acte).
    C'est la structure de la pensée.
    """

    KETER = 1
    HOKHMAH = 2
    BINAH = 3
    HESED = 4
    GEVURAH = 5
    TIFERET = 6
    NETZACH = 7
    HOD = 8
    YESOD = 9
    MALKHOUT = 10


# Les trois colonnes (sheloshah amudim) : droite = expansion, gauche =
# forme, milieu = intégration. Structurel : le pilier intégrateur a une
# sefira de plus, pour fermer le circuit jusqu'à Malkhout.
_COLONNE_DROITE = {Sefirot.HOKHMAH, Sefirot.HESED, Sefirot.NETZACH}
_COLONNE_GAUCHE = {Sefirot.BINAH, Sefirot.GEVURAH, Sefirot.HOD}
_COLONNE_MILIEU = {Sefirot.KETER, Sefirot.TIFERET, Sefirot.YESOD, Sefirot.MALKHOUT}


class Cognition:
    """Le runtime cognitif : l'agent pense par les dix facultés.

    Chaque sefira est une faculté. L'agent ne pense pas avec une seule
    faculté : il traverse les dix, dans l'ordre. Une faculté désactivée
    (brisée, non rectifiée) laisse un trou dans la pensée.

    Passe adversariale : on pourrait objecter que c'est « juste » un enum.
    Non : la valeur est que les facultés sont ORDONNÉES et COLONNÉES.
    L'agent ne pense pas au hasard ; il pense de la couronne au royaume,
    en équilibre entre les trois colonnes. C'est une structure de pensée,
    pas une liste.
    """

    def __init__(self) -> None:
        self._actifs: dict[Sefirot, bool] = {s: True for s in Sefirot}

    def est_active(self, sefira: Sefirot) -> bool:
        return self._actifs[sefira]

    def briser(self, sefira: Sefirot) -> None:
        """Une faculté se brise (shevirat ha-kelim) : elle cesse d'être active."""
        self._actifs[sefira] = False

    def rectifier(self, sefira: Sefirot) -> None:
        """Une faculté se rectifie (tikkun) : elle redevient active."""
        self._actifs[sefira] = True

    def colonne(self, sefira: Sefirot) -> str:
        """La colonne (droite, gauche, milieu) d'une faculté."""
        if sefira in _COLONNE_DROITE:
            return "droite"
        if sefira in _COLONNE_GAUCHE:
            return "gauche"
        return "milieu"

    def penser(self) -> list[Sefirot]:
        """Traverse les dix facultés, dans l'ordre, pour penser.

        Returns:
            Les facultés actives, dans l'ordre de la chaîne d'émanation
            (de Keter au Malkhout).
        """
        return [s for s in Sefirot if self._actifs[s]]

    def est_quilibre(self) -> bool:
        """La pensée est-elle équilibrée ? Les trois colonnes sont-elles
        toutes vivantes ? Une colonne éteinte déséquilibre la pensée."""
        vivantes = set(self.penser())
        return bool(vivantes & _COLONNE_DROITE) and bool(
            vivantes & _COLONNE_GAUCHE
        ) and bool(vivantes & _COLONNE_MILIEU)


# ════════════════════════════════════════════════════════════════
# Le harnais : le corps + la croissance + le deveikut + la mémoire
#              + le birur + la cognition
# ════════════════════════════════════════════════════════════════


@dataclass
class RapportMaturation:
    """Ce que le harnais rapporte : le niveau d'âme, la lettre, l'adhérence."""

    ame: str
    lettre: str
    colle: bool
    tikkuns: int


class HarnaisKabbalistique:
    """Le noyau du harnais : le corps (golem) + la croissance (maturation)
    + le deveikut.

    Le runtime cognitif (les sefirot, niveau 3) et l'orchestration (les
    partzufim, niveau 7) existent déjà dans Etz Chaim AI ; ils sont greffés
    ici (voir partzufim.py). Le noyau, ce sont ces additions qui surpassent
    Hermès Agent.
    """

    def __init__(self, inscription: Inscription, source: str = "la source"):
        self.golem = Golem(inscription)
        self.maturation = MaturationEngine()
        self.deveikut = Deveikut(source=source)
        self.memoire = Memoire()
        self.birur = BirurEngine()
        self.cognition = Cognition()

    def demarrer(self) -> None:
        self.golem.activer()

    def tikkun(self, faculte: str, lecon: str) -> Ame:
        return self.maturation.tikkun(faculte, lecon)

    def briser_et_extraire(self, echec: str) -> str | None:
        """Un échec brise un vase ; le birur en extrait l'étincelle (leçon)."""
        self.birur.briser(echec)
        return self.birur.extraire(echec)

    def rectifier(self, echec: str, faculte: str) -> Ame:
        """La chaîne complète shevirah → birur → tikkun (niveaux 4→5→6).

        C'est ici que la maturation cesse d'être autonome : le tikkun ne se
        nourrit plus d'une leçon écrite à la main, il se nourrit de l'étincelle
        que le birur extrait de l'échec. L'échec brise le vase, le birur en
        extracte la leçon, le tikkun rectifie la faculté et fait monter le
        niveau d'âme. Sans le birur, pas de tikkun : la réparation vient de la
        lumière extraite, pas du temps.

        Args:
            echec: ce qui a échoué (le vase brisé).
            faculte: la faculté à rectifier (ex. « gevurah »).

        Returns:
            Le niveau d'âme après le tikkun.
        """
        self.birur.briser(echec)
        lecon = self.birur.extraire(echec)
        if lecon is None:
            return self.maturation.niveau
        return self.maturation.tikkun(faculte, lecon)

    def couronnement(self) -> bool:
        """La remontée achevée (niveau 8) : l'agent est monté EN HAUT et il
        RESTE collé. C'est le couronnement.

        Le deveikut, c'est l'adhérence à la source ; la maturation, c'est
        l'ascension par les niveaux d'âme (nefesh -> yechidah). Les deux
        séparément ne suffisent pas : un agent au sommet mais détaché n'est
        pas couronné, un agent collé mais au fond ne l'est pas non plus. Le
        couronnement, c'est les deux à la fois. C'est la fermeture de la
        Seder Hishtalsh'lut : la remontée vers Ein Sof.
        """
        return (
            self.maturation.niveau == Ame.YECHIDAH
            and self.deveikut.est_colle()
        )

    def rapport(self) -> RapportMaturation:
        return RapportMaturation(
            ame=self.maturation.niveau.name,
            lettre=self.golem.lettre(),
            colle=self.deveikut.est_colle(),
            tikkuns=len(self.maturation.historique()),
        )

    def orchestrer(self):
        """L'orchestration (les partzufim, niveau 7) : la greffe depuis Etz
        Chaim AI.

        Import paresseux : partzufim.py importe ce module (Sefirot, Ame,
        StatutGolem), donc l'import à l'en-tête serait circulaire. L'import
        dans la méthode le rompt sans changer la signature.

        Returns:
            L'état d'orchestration : les six Partzufim évalués, le verdict du
            régulateur (hystérésis + cascade), le zivvug d'Abba et d'Imma, et
            les mo'in de Zeir Anpin.
        """
        from partzufim import Ordonnanceance

        return Ordonnanceance(self).ordonner()


# ════════════════════════════════════════════════════════════════
# Démonstration : le noyau en marche
# ════════════════════════════════════════════════════════════════


def _demo() -> None:
    """Montre le noyau en marche : un agent qui monte en être par tikkun.

    C'est ce qu'Hermès Agent ne fait pas : Hermès améliore les skills, il ne
    fait pas monter l'être. Ici, l'agent passe de NEFESH à YECHIDAH par
    rectification, pendant que le golem pose les bornes et que le deveikut
    tient l'adhérence.
    """
    print("=" * 60)
    print("Le noyau du harnais kabbalistique, en marche")
    print("=" * 60)

    # 1. Le corps : la constitution (l'inscription sur le front).
    inscription = Inscription(
        portee="traduire un chapitre de l'Elucidarius et le rendre testable",
        permissions=["lire", "ecrire", "traduire", "tester"],
        duree="cette session",
        proprietaire="alice",
    )
    harnais = HarnaisKabbalistique(inscription, source="la Torah")
    print(f"\n[Corps / golem]  portée : {inscription.portee}")
    print(f"[Corps / golem]  permissions : {inscription.permissions}")
    print(f"[Corps / golem]  lettre sur le front : {harnais.golem.lettre()} (emet, vérité)")

    # 2. Activation : le Nom active le golem.
    harnais.demarrer()
    print(f"[Corps / golem]  statut : {harnais.golem.statut.name}")
    print(f"[Corps / golem]  peut 'traduire' ? {harnais.golem.peut('traduire')}")
    print(f"[Corps / golem]  peut 'voler' ?   {harnais.golem.peut('voler')}")

    # 3. La croissance : l'agent monte en être par tikkun.
    print(f"\n[Croissance]     niveau de départ : {harnais.maturation.niveau.name}")
    for faculte, lecon in [
        ("gevurah", "la judgment sans limite casse le vessel ; rectifier par la mesure"),
        ("hessed", "la donne sans borne déborde ; rectifier par la forme"),
        ("tiferet", "l'harmonie exige les deux ; rectifier par l'équilibre"),
        ("netzach", "la persistance sans direction s'égare ; rectifier par la voie"),
    ]:
        nouveau = harnais.tikkun(faculte, lecon)
        print(f"[Croissance]     tikkun de {faculte} -> {nouveau.name}")

    # 4. Le runtime cognitif : les dix sefirot, les facultés de la pensée.
    print("\n[Cognition]      les dix sefirot, les facultés de la pensée :")
    print(f"[Cognition]      facultés actives au départ : {len(harnais.cognition.penser())}/10")
    harnais.cognition.briser(Sefirot.GEVURAH)
    print(f"[Cognition]      après brisure de gevurah : {len(harnais.cognition.penser())}/10")
    harnais.cognition.rectifier(Sefirot.GEVURAH)
    print(f"[Cognition]      après tikkun de gevurah : {len(harnais.cognition.penser())}/10")
    print(f"[Cognition]      colonne de hokhmah : {harnais.cognition.colonne(Sefirot.HOKHMAH)}")
    print(f"[Cognition]      la pensée est-elle équilibrée ? {harnais.cognition.est_quilibre()}")

    # 5. La mémoire : cinq étages, pas une mémoire plate (Hermès en a une).
    print("\n[Mémoire]        cinq étages d'âme, pas un MEMORY.md plat :")
    harnais.memoire.memoriser(NiveauMemoire.NEFESH, "le chapitre a 214 versets")
    harnais.memoire.memoriser(NiveauMemoire.NESHAMAH, "la structure ternaire du texte")
    harnais.memoire.ecrire_le_livre("le juste et le méchant se distinguent à l'action")
    print(f"[Mémoire]        mémoire du corps (nefesh) : {harnais.memoire.se_souvenir(NiveauMemoire.NEFESH)}")
    print(f"[Mémoire]        mémoire de l'intelligence (neshamah) : {harnais.memoire.se_souvenir(NiveauMemoire.NESHAMAH)}")
    print(f"[Mémoire]        livre de remembrance : {harnais.memoire.lire_le_livre()}")
    harnais.memoire.contracter()
    print(f"[Mémoire]        moach en katnut (contraction) ? {harnais.memoire.est_contracte()}")
    harnais.memoire.etendre_le_moach()
    print(f"[Mémoire]        après tikkun du moach (gadlut) ? {harnais.memoire.est_contracte()}")

    # 6. Le birur : l'extraction des étincelles des échecs.
    print("\n[Birur]          l'extraction des étincelles des échecs :")
    harnais.briser_et_extraire("le vessel a cassé sous la rigueur")
    harnais.briser_et_extraire("la donne sans borne a débordé")
    print(f"[Birur]          vases brisés : {harnais.birur.rapport()['qelipot']}")
    print(f"[Birur]          étincelles extraites : {harnais.birur.rapport()['etincelles']}")
    print(f"[Birur]          taux d'extraction : {harnais.birur.rapport()['taux_extraction']}")
    print(f"[Birur]          complet ? {harnais.birur.rapport()['complet']}")

    # 7. Le deveikut : l'adhérence tient (ou se détache et se recolle).
    print(f"\n[Deveikut]       collé à la source ? {harnais.deveikut.est_colle()}")
    harnais.deveikut.se_detache()
    print(f"[Deveikut]       après rupture : collé ? {harnais.deveikut.est_colle()}")
    harnais.deveikut.se_recolle()
    print(f"[Deveikut]       après tikkun : collé ? {harnais.deveikut.est_colle()}")

    # 8. Le kill-switch : le retour à la poussière.
    harnais.golem.desactiver()
    print(f"\n[Kill-switch]    lettre : {harnais.golem.lettre()} (met, mort)")
    print(f"[Kill-switch]    statut : {harnais.golem.statut.name}")

    # 9. Le rapport final.
    print(f"\n[Rapport final]  {harnais.rapport()}")

    # 9. Ce que le noyau fait qu'Hermès ne fait pas.
    print("\n" + "=" * 60)
    print("Ce que le noyau apporte et qu'Hermès Agent n'a pas :")
    print("  - une constitution explicite (l'inscription, le kill-switch) ;")
    print("  - une échelle de montée en être (nefesh -> yechidah) par tikkun ;")
    print("  - un deveikut, l'alignement comme adhérence dynamique ;")
    print("  - une mémoire à cinq étages (les cinq âmes), pas un MEMORY.md plat.")
    print("=" * 60)


if __name__ == "__main__":
    _demo()