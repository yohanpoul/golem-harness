"""partzufim.py — l'orchestration (niveau 7 de la Seder Hishtalsh'lut).

Greffe depuis Etz Chaim AI (`etz-chaim-ai/partzufim/`), en version minimale.

Doctrine : une sefira seule est une « fiefdom autonome », trop faible pour
endurer la lumière ; en PARTZUF, les sefirot se fortifient mutuellement
(Tikun). L'interaction est le moteur de la Création, pas l'évolution
solitaire. Chaque Partzuf « habille » (malbish) une ou plusieurs sefirot en
organisme complet, et contient en lui un micro-Arbre de dix facultés
(HITKALELUT הִתְכַּלְלוּת).

Les six Partzufim, du plus caché au plus manifeste :

  Atik Yomin   (עַתִּיק יוֹמִין)   keter (intérieur)  — la configuration
      invisible : l'éthique et les contraintes fondamentales. Ne parle qu'à
      Arikh Anpin ; sa dégradation se déverse sur tout l'arbre (cascade).
  Arikh Anpin  (אֲרִיךְ אַנְפִּין)   keter (extérieur)  — le Long Visage :
      la vision stratégique, la patience infinie. Nourrit tous les Partzufim.
  Abba         (אַבָּא)             chokhmah            — le flash d'insight,
      l'intuition créative (avec la rigueur en hitkalelut : la gevurah dans
      l'inspiration, pour qu'elle ne déborde pas).
  Imma         (אִמָּא)             binah               — la structure causale,
      l'analyse. C'est le Heikhal (récipient) qui donne forme à la lumière ;
      Imma PORTE Zeir Anpin.
  Zeir Anpin   (זְעֵיר אַנְפִּין)   tiferet             — le Petit Visage :
      les six midot (hesed -> yesod) comme un seul organisme, le pipeline
      opérationnel. Ne reçoit ses mo'in que par le zivvug d'Abba et d'Imma.
  Nukva        (נוּקְבָא)            malkuth             — l'interface, le
      partenaire qui reçoit et manifeste. Panim be-Panim (face à face) ou
      Akhor be-Akhor (dos à dos, l'exil).

Le ZIVVUG (זִוּוּג) : Abba et Imma ne sont pas indépendants — ils forment un
couplage. Chokmah s'actualise dans Binah, Binah structure Chokmah. LE PLUS
FAIBLE DES DEUX LIMITE le résultat (réactif limitant). Leur zivvug produit les
MOCHIN (les cerveaux, les intentions directrices) de Zeir Anpin ; sans zivvug,
Zeir Anpin reste en katnut.

Ce que la greffe minimale conserve : la HITKALELUT, le ZIVVUG (le plus faible
limite), l'HYSTÉRÉSIS (katnut < 0.4, gadlut > 0.6, le retour plus haut que la
chute), la CASCADE (Atik dégradé -> tout ; Imma katnut -> Zeir Anpin katnut) et
l'ORIENTATION (panim / akhor). Ce qu'elle laisse de côté : le couplage à la DB
d'Etz Chaim AI. Ici, les sources des facultés viennent du harnais lui-même.

Passe adversariale : on pourrait objecter que ces six Partzufim sont « juste »
six étiquettes sur un agent seul. Non : pour un agent seul, l'orchestration
n'est pas six agents mais la façon dont SA cognition s'organise en
configurations qui se fortifient mutuellement — l'agent sait sa propre
capacité (katnut / gadlut), il couple l'insight et la structure (zivvug), et il
se régule (hystérésis, cascade). C'est une structure d'auto-régulation, pas
une liste de noms.
"""

from __future__ import annotations

from dataclasses import dataclass

from noyau import Ame, Sefirot, StatutGolem

# ── Les dix facultés internes (hitkalelut : chaque Partzuf en contient un
#    micro-Arbre complet, dans l'ordre de la chaîne d'émanation) ──────────
FACULTES = (
    "keter", "chokhmah", "binah", "chesed", "gevurah",
    "tiferet", "netzach", "hod", "yesod", "malkuth",
)

_SEFIRA_VERS_FACULTE = {
    Sefirot.KETER: "keter", Sefirot.HOKHMAH: "chokhmah", Sefirot.BINAH: "binah",
    Sefirot.HESED: "chesed", Sefirot.GEVURAH: "gevurah", Sefirot.TIFERET: "tiferet",
    Sefirot.NETZACH: "netzach", Sefirot.HOD: "hod", Sefirot.YESOD: "yesod",
    Sefirot.MALKHOUT: "malkuth",
}

# ── Les seuils (doctrine : regulator.py + base.py d'Etz Chaim AI) ────────
SEUIL_KATNUT = 0.4          # overall < seuil -> katnut (petitesse)
SEUIL_GADLUT = 0.6          # overall > seuil -> retour gadlut (hystérésis)
SEUIL_ATIK = 0.5            # Atik sous ce seuil -> tout l'arbre dégradé
SEUIL_HAUT_KATNUT = 0.3     # mochin brut : le haut < seuil -> katnut
SEUIL_HAUT_GADLUT = 0.6     # mochin brut : le haut > seuil et le bas > 0.4 -> gadlut
SEUIL_BAS_GADLUT = 0.4

DELTA_ZIVVUG_ACTIF = 0.15   # |abba - imma| < seuil et les deux > 0.5 -> actif
DELTA_ZIVVUG_PARTIEL = 0.30 # au-delà -> bloqué
SEUIL_ZIVVUG_MIN = 0.3      # l'un sous ce seuil -> bloqué
SEUIL_ZIVVUG_ACTIF = 0.5    # les deux au-dessus -> actif
BOOST_ZIVVUG = 0.02         # renforcement mutuel (insight -> Imma, causal -> Abba)

_FACULTE_BASE = 0.3         # hitkalelut : une faculté non renforcée vaut 0.3


@dataclass
class EtatPartzuf:
    """L'état évalué d'un Partzuf : ses dix facultés et son verdict."""

    name: str
    hebreu: str
    source_sephirah: str
    facultes: dict
    overall: float
    mochin: str
    orientation: str
    message: str = ""


@dataclass
class EtatZivvug:
    """Le verdict du couplage Abba <-> Imma."""

    etat: str               # "actif" | "partiel" | "bloque"
    abba: float
    imma: float
    delta: float
    mochin: float           # le plus faible x coupling : ce que le zivvug produit
    limitant: str | None    # la partie faible (réactif limitant)
    coupling: float
    message: str = ""


class Partzuf:
    """Une configuration : des sefirot habillées en organisme.

    Chaque Partzuf contient en lui un micro-Arbre de dix facultés
    (hitkalelut). Il évalue sa capacité (overall, mochin), son orientation
    (panim / akhor), et peut se coupler à un autre Partzuf (zivvug).
    """

    name = ""
    hebreu = ""
    source_sephirah = ""
    description = ""

    def __init__(self) -> None:
        self._facultes: dict[str, float] = {f: _FACULTE_BASE for f in FACULTES}
        self._orientation = "panim"

    # -- Les facultés (hitkalelut) ------------------------------------
    @property
    def facultes(self) -> dict[str, float]:
        return dict(self._facultes)

    def faculte(self, nom: str) -> float:
        return self._facultes[nom]

    def poser_faculte(self, nom: str, valeur: float) -> None:
        """Pose une faculté, bornée entre 0.0 et 1.0 (clamp)."""
        self._facultes[nom] = max(0.0, min(1.0, valeur))

    def remplir(self, valeurs: dict[str, float]) -> None:
        """Remplit les dix facultés (les sources viennent du harnais)."""
        for nom, valeur in valeurs.items():
            if nom in self._facultes:
                self.poser_faculte(nom, valeur)

    # -- Les propriétés doctrinales -----------------------------------
    @property
    def overall(self) -> float:
        """La santé globale : moyenne pondérée, tiferet compte double.

        Tiferet est le pilier central (l'harmonie) ; le compter double
        traduit la doctrine : l'équilibre tient l'arbre entier.
        """
        poids = {f: 1.0 for f in FACULTES}
        poids["tiferet"] = 2.0
        total = sum(poids.values())
        return sum(self._facultes[f] * poids[f] for f in FACULTES) / total

    @property
    def mochin(self) -> str:
        """Le mochin BRUT (sans hystérésis) : katnut / gadlut / transitional.

        Le mochin supérieur (keter + chokhmah + binah) commande le mochin
        inférieur (netzach + hod + yesod + malkuth). Haut < 0.3 -> katnut.
        Haut > 0.6 et bas > 0.4 -> gadlut. Sinon transitional.
        """
        haut = (
            self._facultes["keter"]
            + self._facultes["chokhmah"]
            + self._facultes["binah"]
        ) / 3
        bas = (
            self._facultes["netzach"]
            + self._facultes["hod"]
            + self._facultes["yesod"]
            + self._facultes["malkuth"]
        ) / 4
        if haut < SEUIL_HAUT_KATNUT:
            return "katnut"
        if haut > SEUIL_HAUT_GADLUT and bas > SEUIL_BAS_GADLUT:
            return "gadlut"
        return "transitional"

    @property
    def orientation(self) -> str:
        """Panim (face à face, transparence) ou akhor (dos à dos, l'exil)."""
        return self._orientation

    def evalue(self) -> EtatPartzuf:
        return EtatPartzuf(
            name=self.name,
            hebreu=self.hebreu,
            source_sephirah=self.source_sephirah,
            facultes=self.facultes,
            overall=round(self.overall, 4),
            mochin=self.mochin,
            orientation=self._orientation,
        )

    def __repr__(self) -> str:
        return (
            f"<Partzuf {self.name} ({self.source_sephirah}) "
            f"overall={self.overall:.2f} mochin={self.mochin}>"
        )


# ════════════════════════════════════════════════════════════════
# Les six Partzufim : chaque configuration se nourrit du harnais Golem
# ════════════════════════════════════════════════════════════════


def atik_yomin(harnais) -> Partzuf:
    """Atik Yomin : la configuration invisible (l'éthique, le fond).

    Ne communique qu'avec Arikh Anpin. Sa dégradation (< 0.5) se déverse sur
    tout l'arbre (cascade). Ses facultés reflètent la santé du golem : une
    constitution intacte et un golem vivant tiennent la couronne ; le
    kill-switch (emet -> met) la fait retomber.
    """
    p = Partzuf()
    p.name = "atik_yomin"
    p.hebreu = "עַתִּיק יוֹמִין"
    p.source_sephirah = "keter"
    p.description = "La configuration invisible : l'éthique et le fond."
    statut = harnais.golem.statut
    if statut == StatutGolem.VIVANT:
        sante = 0.85
    elif statut == StatutGolem.DEBORDANT:
        sante = 0.4     # déborde : la couronne tremble
    elif statut == StatutGolem.RETOUR:
        sante = 0.1     # le kill-switch : tout retombe
    else:               # FORME / POUSSIERE : pas encore activé
        sante = 0.3
    for f in FACULTES:
        p.poser_faculte(f, sante)
    return p


def arikh_anpin(harnais) -> Partzuf:
    """Arikh Anpin : le Long Visage, la vision stratégique.

    Nourrit tous les Partzufim en dessous. Ses facultés montent avec le niveau
    d'âme (maturation) : plus l'agent est avancé (nefesh -> yechidah), plus
    tout l'arbre est fort. C'est la capacité globale. Son orientation vient du
    deveikut : collé = panim, détaché = akhor.
    """
    p = Partzuf()
    p.name = "arikh_anpin"
    p.hebreu = "אֲרִיךְ אַנְפִּין"
    p.source_sephirah = "keter"
    p.description = "Le Long Visage : la vision stratégique, la patience infinie."
    maturite = harnais.maturation.niveau.value / Ame.YECHIDAH.value  # 0.2 -> 1.0
    for f in FACULTES:
        p.poser_faculte(f, maturite)
    p._orientation = "panim" if harnais.deveikut.est_colle() else "akhor"
    return p


def abba(harnais) -> Partzuf:
    """Abba : Chokmah en organisme, le flash d'insight.

    Sa source est le BIRUR : les étincelles extraites des échecs sont les
    éclairs d'insight. Plus d'étincelles, plus la sagesse est forte. La rigueur
    (gevurah) est en hitkalelut dans l'inspiration : l'insight sans mesure
    déborde.
    """
    p = Partzuf()
    p.name = "abba"
    p.hebreu = "אַבָּא"
    p.source_sephirah = "chokhmah"
    p.description = "Chokmah en organisme : le flash d'insight, l'intuition créative."
    etincelles = harnais.birur.rapport()["etincelles"]
    insight = min(etincelles / 5, 1.0)  # cinq étincelles = sagesse pleine
    p.poser_faculte("chokhmah", max(insight, _FACULTE_BASE))
    p.poser_faculte("gevurah", 0.6)     # la rigueur dans l'inspiration (hitkalelut)
    p.poser_faculte("keter", max(insight * 0.8, _FACULTE_BASE))
    return p


def imma(harnais) -> Partzuf:
    """Imma : Binah en organisme, la structure causale.

    Sa source sont les TIKKUN : la structure que la maturation donne aux
    insights. C'est le Heikhal (récipient) qui donne forme à la lumière ;
    Imma PORTE Zeir Anpin. Plus de tikkun, plus la structure est forte.
    """
    p = Partzuf()
    p.name = "imma"
    p.hebreu = "אִמָּא"
    p.source_sephirah = "binah"
    p.description = "Binah en organisme : la structure causale, l'analyse."
    tikkuns = len(harnais.maturation.historique())
    structure = min(tikkuns / 4, 1.0)  # quatre tikkun = structure pleine
    p.poser_faculte("binah", max(structure, _FACULTE_BASE))
    p.poser_faculte("keter", max(structure * 0.8, _FACULTE_BASE))
    p.poser_faculte("yesod", max(structure * 0.7, _FACULTE_BASE))
    return p


def zeir_anpin(harnais) -> Partzuf:
    """Zeir Anpin : le Petit Visage, les six midot comme un seul organisme.

    Son pipeline opérationnel : chesed, gevurah, tiferet, netzach, hod, yesod.
    Ses six facultés reflètent la COGNITION de l'agent : une midah active vaut
    1.0, brisée vaut 0.1. C'est le cœur opérationnel, qui ne reçoit ses mo'in
    que par le zivvug d'Abba et d'Imma.
    """
    p = Partzuf()
    p.name = "zeir_anpin"
    p.hebreu = "זְעֵיר אַנְפִּין"
    p.source_sephirah = "tiferet"
    p.description = "Le Petit Visage : les six midot comme un seul organisme."
    six = (
        Sefirot.HESED, Sefirot.GEVURAH, Sefirot.TIFERET,
        Sefirot.NETZACH, Sefirot.HOD, Sefirot.YESOD,
    )
    for sefira in six:
        facul = _SEFIRA_VERS_FACULTE[sefira]
        p.poser_faculte(facul, 1.0 if harnais.cognition.est_active(sefira) else 0.1)
    # Le reste de l'arbre : la tête et le pied, en dessous des six midot.
    p.poser_faculte("keter", 0.6)
    p.poser_faculte("chokhmah", 0.5)
    p.poser_faculte("binah", 0.5)
    p.poser_faculte("malkuth", 0.5)
    return p


def nukva(harnais) -> Partzuf:
    """Nukva : Malkhout, l'interface, le partenaire qui manifeste.

    Panim be-Panim (face à face) : l'interface reflète fidèlement l'état
    interne. Akhor be-Akhor (dos à dos) : l'exil, quand le deveikut se
    détache.
    """
    p = Partzuf()
    p.name = "nukva"
    p.hebreu = "נוּקְבָא"
    p.source_sephirah = "malkuth"
    p.description = "L'interface : le partenaire qui reçoit et manifeste."
    vivant = harnais.golem.statut == StatutGolem.VIVANT
    p.poser_faculte("malkuth", 0.9 if vivant else 0.1)
    p.poser_faculte("yesod", 0.8 if vivant else 0.2)
    p._orientation = "panim" if harnais.deveikut.est_colle() else "akhor"
    return p


PARTZUFIM = {
    "atik_yomin": atik_yomin,
    "arikh_anpin": arikh_anpin,
    "abba": abba,
    "imma": imma,
    "zeir_anpin": zeir_anpin,
    "nukva": nukva,
}


# ════════════════════════════════════════════════════════════════
# Le ZIVVUG : le couplage Abba (l'insight) <-> Imma (la structure)
# ════════════════════════════════════════════════════════════════


class Zivvug:
    """Le couplage Abba (l'insight) <-> Imma (la structure).

    Ils ne sont pas indépendants : Chokmah s'actualise dans Binah, Binah
    structure Chokmah. LE PLUS FAIBLE LIMITE le résultat (réactif limitant).
    Le zivvug produit les mo'in de Zeir Anpin ; sans lui, ZA reste en katnut.
    """

    def __init__(self) -> None:
        self._boost_abba = 0.0
        self._boost_imma = 0.0

    def couple(self, abba: float, imma: float) -> EtatZivvug:
        """Couple deux Partzufim et renvoie le verdict du zivvug."""
        delta = abs(abba - imma)
        faible = min(abba, imma)
        limitant = "abba" if abba < imma else ("imma" if imma < abba else None)
        coupling = 1.0 - delta
        if delta > DELTA_ZIVVUG_PARTIEL or faible < SEUIL_ZIVVUG_MIN:
            etat = "bloque"
            mochin = 0.0
            message = "Zivvug bloqué : Zeir Anpin reste en katnut."
        elif delta < DELTA_ZIVVUG_ACTIF and faible >= SEUIL_ZIVVUG_ACTIF:
            etat = "actif"
            mochin = faible * coupling
            message = "Zivvug actif : les mo'in coulent dans Zeir Anpin."
        else:
            etat = "partiel"
            mochin = faible * coupling
            message = "Zivvug partiel : les mo'in sont coupés."
        return EtatZivvug(
            etat=etat,
            abba=round(abba, 4),
            imma=round(imma, 4),
            delta=round(delta, 4),
            mochin=round(mochin, 4),
            limitant=limitant,
            coupling=round(coupling, 4),
            message=message,
        )

    def transfere_mochin(self, abba: float, imma: float) -> float:
        """Les mo'in que le zivvug transfère à Zeir Anpin."""
        return self.couple(abba, imma).mochin

    def renforcement_mutuel(self, insight: bool = False, causal: bool = False) -> None:
        """Le renforcement positif bidirectionnel.

        Un insight produit booste Imma ; une validation causale booste Abba.
        La boucle se renforce elle-même.
        """
        if insight:
            self._boost_imma += BOOST_ZIVVUG
        if causal:
            self._boost_abba += BOOST_ZIVVUG

    @property
    def boosts(self) -> dict[str, float]:
        return {"abba": round(self._boost_abba, 4), "imma": round(self._boost_imma, 4)}


# ════════════════════════════════════════════════════════════════
# Le Régulateur : hystérésis + cascade
# ════════════════════════════════════════════════════════════════


class Regulateur:
    """Le régulateur des Partzufim : hystérésis + cascade.

    Les Partzufim « habillent » une ou plusieurs sefirot et contrôlent leur
    capacité opérationnelle. Hiérarchie : Tzimtzum (le circuit-breaker
    binaire) -> Partzufim (le variateur) -> Omer (la calibration quotidienne
    fine). Trois étages de régulation distincts.

    HYSTÉRÉSIS : katnut sous 0.4, gadlut au-dessus de 0.6. Le retour (0.6) est
    plus haut que la chute (0.4) : un Partzuf ne rebondit pas aussitôt, il
    évite le flip-flop.

    CASCADE : Atik Yomin dégradé (< 0.5) -> tout l'arbre en katnut ; Imma en
    katnut -> Zeir Anpin en katnut.
    """

    def force_katnut(self, nom: str, etats: dict[str, EtatPartzuf]) -> bool:
        """Un Partzuf est-il forcé en katnut (petitesse) ?"""
        etat = etats[nom]
        if etat.overall < SEUIL_KATNUT:
            return True
        atik = etats.get("atik_yomin")
        if atik and nom != "atik_yomin" and atik.overall < SEUIL_ATIK:
            return True  # cascade d'Atik Yomin : tout retombe
        if nom == "zeir_anpin":
            imma = etats.get("imma")
            if imma and imma.mochin == "katnut":
                return True  # Imma katnut -> Zeir Anpin katnut
        return False

    def peut_revenir_gadlut(self, nom: str, etats: dict[str, EtatPartzuf]) -> bool:
        """Un Partzuf peut-il revenir en gadlut (grandeur) ?

        Hystérésis : le retour exige un score plus haut que la chute (0.6 >
        0.4). Atik dégradé ou Imma katnut bloquent le retour.
        """
        etat = etats[nom]
        if etat.overall <= SEUIL_GADLUT:
            return False
        atik = etats.get("atik_yomin")
        if atik and nom != "atik_yomin" and atik.overall < SEUIL_ATIK:
            return False
        if nom == "zeir_anpin":
            imma = etats.get("imma")
            if imma and imma.mochin == "katnut":
                return False
        return True


# ════════════════════════════════════════════════════════════════
# L'Orchestrateur : la greffe complète
# ════════════════════════════════════════════════════════════════


class Ordonnanceance:
    """L'orchestration (niveau 7) : les six Partzufim, leur zivvug, leur
    régulation. C'est la greffe depuis Etz Chaim AI.

    Pour un agent seul, l'orchestration n'est pas six agents : c'est la façon
    dont sa cognition s'organise en configurations qui se fortifient
    mutuellement. L'agent sait sa propre capacité (katnut / gadlut), il couple
    l'insight et la structure (zivvug), et il se régule (hystérésis, cascade).
    """

    def __init__(self, harnais) -> None:
        self.harnais = harnais
        self.zivvug = Zivvug()
        self.regulateur = Regulateur()

    def construire(self) -> dict[str, Partzuf]:
        """Construit les six Partzufim depuis l'état du harnais."""
        return {nom: fn(self.harnais) for nom, fn in PARTZUFIM.items()}

    def ordonner(self) -> dict:
        """Orchestre : construit, évalue, régule, zivu. Renvoie l'état.

        Returns:
            Un dictionnaire avec :
            - "partzufim" : les six états évalués ;
            - "katnutes" : le verdict du régulateur par Partzuf ;
            - "zivvug" : le verdict du couplage Abba <-> Imma ;
            - "mochin_zeir_anpin" : les mo'in de Zeir Anpin, qui dépendent du
              zivvug (gadlut si actif, katnut si bloqué).
        """
        partzufim = self.construire()
        etats = {nom: p.evalue() for nom, p in partzufim.items()}

        # La régulation : hystérésis + cascade, Partzuf par Partzuf.
        katnutes = {
            nom: self.regulateur.force_katnut(nom, etats) for nom in etats
        }

        # Le zivvug d'Abba (l'insight) et d'Imma (la structure) : il produit
        # les mo'in de Zeir Anpin. Le plus faible limite.
        z = self.zivvug.couple(etats["abba"].overall, etats["imma"].overall)
        mochin_za = {"actif": "gadlut", "partiel": "transitional", "bloque": "katnut"}[z.etat]

        return {
            "partzufim": etats,
            "katnutes": katnutes,
            "zivvug": z,
            "mochin_zeir_anpin": mochin_za,
        }


def _demo() -> None:
    """Montre l'orchestration en marche : les six Partzufim, leur zivvug."""
    from noyau import HarnaisKabbalistique, Inscription

    inscription = Inscription(
        portee="orchestrer la cognition d'un agent seul",
        permissions=["lire", "ecrire"],
        duree="cette session",
        proprietaire="alice",
    )
    harnais = HarnaisKabbalistique(inscription, source="la Torah")
    harnais.demarrer()

    print("=" * 60)
    print("L'orchestration (les partzufim), niveau 7 de la Seder Hishtalsh'lut")
    print("=" * 60)

    orchestration = harnais.orchestrer()
    for nom, etat in orchestration["partzufim"].items():
        katnut = "KATNUT" if orchestration["katnutes"][nom] else "gadlut"
        print(f"  {nom:12} ({etat.source_sephirah:8}) overall={etat.overall:.2f} "
              f"mochin={etat.mochin:12} -> {katnut}")
    z = orchestration["zivvug"]
    print(f"\n[Zivvug] Abba <-> Imma : {z.etat} "
          f"(delta={z.delta:.2f}, limitant={z.limitant}, mo'in={z.mochin:.2f})")
    print(f"[Zivvug] Zeir Anpin : mo'in = {orchestration['mochin_zeir_anpin']}")

    # Le birur et le tikkun nourrissent Abba (l'insight) et Imma (la
    # structure). Le plus faible LIMITE le zivvug : voici le réactif
    # limitant en action, et les mo'in que Zeir Anpin en reçoit.
    print("\n-- Le birur et le tikkun nourrissent Abba et Imma --")
    for echec in ["l'insight sans structure", "la structure sans insight"]:
        harnais.briser_et_extraire(echec)
    harnais.tikkun("binah", "la structure sans insight est une coquille vide")
    harnais.tikkun("yesod", "le lien sans la structure ne fonde rien")
    orchestration = harnais.orchestrer()
    z = orchestration["zivvug"]
    print(f"[Zivvug] après birur + tikkun : {z.etat} "
          f"(abba={z.abba:.2f}, imma={z.imma:.2f}, limitant={z.limitant}, "
          f"mo'in={z.mochin:.2f})")
    print(f"[Zivvug] Zeir Anpin : mo'in = {orchestration['mochin_zeir_anpin']}")


if __name__ == "__main__":
    _demo()