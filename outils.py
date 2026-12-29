"""Les cinq vases (kelim) : la surface d'outils du harnais, un vase par âme.

Piochés dans le dépôt **officiel** d'Hermès Agent (`NousResearch/hermes-agent`,
installé sur la machine dans `.hors-coffre/hermes/hermes-agent`) : rien
d'inventé, les signatures suivent le dépôt officiel, réduites à ce dont la V1
a besoin (pas de `background`, pas de backends docker/ssh/modal, pas de
déferral).

| Vase | Âme      | Outil      | Source officielle                                    |
|------|----------|------------|------------------------------------------------------|
| 1    | nefesh   | `lire`     | `tools/file_tools.py` (`read_file`)                  |
| 2    | ruach    | `ecrire`   | `tools/file_tools.py` (`write_file`)                 |
| 3    | neshamah | `chercher` | `tools/file_tools.py` (`search_files`)               |
| 4    | chayah   | `executer` | `tools/terminal_tool.py` (`terminal`)                |
| 5    | yechidah | `deleguer` | `tools/delegate_task_tool.py` (`delegate_task`)      |

Pourquoi cinq : la mémoire du harnais (`noyau.py`) a déjà cinq étages d'âme.
Chaque vase habite un étage ; passer un étage sans vase serait un mensonge de
configuration. C'est la même logique que les trois choses exposées dans la
constitution : on n'expose que ce qui est habité.

La boucle ne sait pas quels vases elle a : `BoucleAgent` reçoit un `Outils`,
pas une liste de noms. Ajouter un vase ne change pas la boucle, seulement ce
qu'elle peut faire. C'est la leçon du 09/12/2026 : le défaut de chemin mesuré
entre les deux harnais n'était pas un caractère de harnais, c'était un détail
de résolution ; la surface d'outils est le même genre de détail, et il se
pioche.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path

from noyau import HarnaisKabbalistique, Inscription
from capacite import RefusContexte
from runtime import (AVIS_DOUBLON, AVIS_RECHERCHE, AVIS_RECHERCHE_COURT,
                     LIMITE_APERCU, LIMITE_OBSERVATION, BoucleAgent, EnvoiIncertain,
                     Outils, RetourOutil, ecrire_texte)

# Le plafond par défaut de `terminal`, repris du dépôt officiel
# (`TERMINAL_SCHEMA` : « Max seconds (default 180, foreground max …) »).
DELAI_PAR_DEFAUT = 180

# Le nombre de lignes rendues par `chercher` : assez pour guider le modèle,
# assez peu pour ne pas noyer l'observation (même esprit que
# LIMITE_OBSERVATION, appliqué ici ligne à ligne).
LIMITE_RESULTATS = 40
LIMITE_EXTRAIT = 160

# Les tours accordés à un enfant délégué : moins que le parent, car l'enfant
# reçoit une tâche déjà découpée (comme `max_iterations` chez Hermès).
TOURS_ENFANT_PAR_DEFAUT = 6
# Le nombre de fichiers qu'un inventaire de bac à sable peut suivre. Au-delà,
# la trace s'arrête : elle guide le modèle, elle ne doit pas engloutir
# l'observation (même logique que LIMITE_RESULTATS).
LIMITE_INVENTAIRE = 200


def _extrait(texte: str, debut: int, largeur: int, limite: int) -> tuple[str, int]:
    """Centrer sur la première occurrence. Le motif prime sur les marques de coupe."""
    if len(texte) <= limite:
        return texte, debut
    if largeur > limite:
        return texte[debut:debut + limite - 1] + "…", 0
    gauche = max(0, min(debut - (limite - largeur) // 2, len(texte) - limite))
    droite = gauche + limite
    extrait = texte[gauche:droite]
    if 0 < gauche < debut:
        extrait = "…" + extrait[1:]
    if debut + largeur < droite < len(texte):
        extrait = extrait[:-1] + "…"
    return extrait, debut - gauche


def _ligne_trouvee(ligne: str, debut: int, largeur: int) -> tuple[str, int]:
    """Conserver les blancs du motif et borner aussi le coût du voisinage."""
    if not largeur:
        return ligne.strip()[:LIMITE_EXTRAIT], 0
    gauche = min(debut, len(ligne) - len(ligne.lstrip()))
    droite = max(debut + largeur, len(ligne.rstrip()))
    texte = ligne[gauche:droite]
    debut -= gauche
    if len(texte) <= LIMITE_EXTRAIT:
        return texte, debut

    # Dans les requêtes JSON, « … » coûte six octets. Resserrer le voisinage
    # pour tenir dans le volume de l'ancien début de ligne, sans sacrifier
    # le motif. La requête entière reste contrôlée juste avant l'envoi.
    budget = len(json.dumps(ligne.strip()[:LIMITE_EXTRAIT]))
    entier, position = _extrait(texte, debut, largeur, LIMITE_EXTRAIT)
    if len(json.dumps(entier)) <= budget or largeur >= LIMITE_EXTRAIT:
        return entier, position
    bas, haut = largeur, LIMITE_EXTRAIT - 1
    while bas < haut:
        milieu = (bas + haut + 1) // 2
        extrait, _ = _extrait(texte, debut, largeur, milieu)
        if len(json.dumps(extrait)) <= budget:
            bas = milieu
        else:
            haut = milieu - 1
    return _extrait(texte, debut, largeur, bas)


def _apercu_recherche(adresse: str, extrait: str, debut: int, largeur: int,
                      incomplet: bool) -> str | None:
    """Recadrer le premier résultat si le journal en perdrait la fin."""
    avis = AVIS_RECHERCHE + " " if incomplet else ""
    premier = avis + adresse + extrait
    if len(premier) < LIMITE_APERCU:
        return None
    if len(premier) == LIMITE_APERCU:
        return premier
    if incomplet:
        avis = AVIS_RECHERCHE_COURT + " "
    place = LIMITE_APERCU - len(avis)
    # Laisser si possible huit caractères de chaque côté du motif, même
    # après l’avis. Abréger le chemin par la gauche pour garder le numéro.
    contexte = min(len(extrait), max(place // 2, largeur + 16))
    disponible = max(8, place - contexte)
    if len(adresse) > disponible:
        adresse = "…" + adresse[-(disponible - 1):]
    # La position vient du fichier. Le chemin ou un signe de coupe ajouté
    # par Golem pourrait lui-même contenir le motif.
    texte, _ = _extrait(extrait, debut, largeur, place - len(adresse))
    return avis + adresse + texte


def _relatif(fichier: Path, racines: list[Path]) -> str:
    """Le chemin d'un fichier trouvé, relatif à la racine où il a été vu.

    Sans cette fonction, un fichier lu dans la source s'affichierait avec un
    chemin relatif à la racine du golem et semblerait introuvable.
    """
    for une_racine in racines:
        try:
            return str(fichier.relative_to(une_racine))
        except ValueError:
            continue
    return str(fichier)


def construire_vases(
    racine: Path | str,
    fabrique_modele=None,
    tours_enfant: int = TOURS_ENFANT_PAR_DEFAUT,
    timeout: int = DELAI_PAR_DEFAUT,
    noms: list[str] | None = None,
    coffre: Path | str | None = None,
) -> Outils:
    """Monte les cinq vases dans `racine`, qui devient la racine de tous les outils.

    `fabrique_modele` est appelable sans argument et rend le modèle d'un enfant
    délégué. Sans elle, `deleguer` refuse bruyamment au lieu de mentir : un
    vase nommé est une promesse, jamais un repli silencieux.

    `coffre` est une racine de LECTURE supplémentaire (le coffre (ta source du monde),
    sa source) : `lire` et `chercher` l'interrogent, `ecrire` n'y écrit pas.
    Le golem lit la source du monde, il écrit dans son propre dossier. Une
    source, un être, un corps privé : pas de deuxième système de mémoire.
    """
    base = Path(racine).resolve()
    racines = [base]
    if coffre is not None:
        racine_coffre = Path(coffre).resolve()
        if racine_coffre != base:
            racines.append(racine_coffre)
    outils = Outils()

    def _resoudre(chemin: str) -> Path:
        """Résout un chemin dans la racine du golem, puis dans la source."""
        for une_racine in racines:
            candidat = (une_racine / chemin).resolve()
            if candidat.is_file():
                return candidat
        return (base / chemin).resolve()

    def _racines_de(chemin: str) -> list[Path]:
        """Les dossiers à fouiller pour `chercher`."""
        if chemin:
            for une_racine in racines:
                candidat = (une_racine / chemin).resolve()
                if candidat.is_dir():
                    return [candidat]
            return [(base / chemin).resolve()]
        return list(racines)

    # ── Le bac à sable : la racine du golem est la seule aire de jeu
    #
    # Une commande ne sort pas du projet. Un `workdir` qui en sort rend une
    # phrase, jamais un silence : le modèle doit savoir que son geste a été
    # retenu. C'est le même geste que la constitution (`golem.peut`), appliqué
    # aux chemins. Et quand la commande tourne dans un sous-dossier déclaré,
    # l'observation dit ce que ce dossier a vu être touché.
    def _aire_de_jeu(dossier: Path) -> bool:
        """Est-ce que ce dossier appartient au projet du golem ?"""
        try:
            dossier.relative_to(base)
        except ValueError:
            return False
        return True

    def _inventaire(dossier: Path) -> dict:
        """Le contenu d'un dossier : chemin -> taille, borné à LIMITE_INVENTAIRE."""
        etat: dict = {}
        for fichier in sorted(dossier.rglob("*")):
            if not fichier.is_file():
                continue
            try:
                etat[str(fichier)] = fichier.stat().st_size
            except OSError:
                continue
            if len(etat) >= LIMITE_INVENTAIRE:
                break
        return etat

    def _trace_des_ecrits(dossier: Path, avant: dict) -> str:
        """La phrase qui dit ce que son dossier de travail a été touché."""
        apres = _inventaire(dossier)
        ecrits = sorted(
            _relatif(Path(fichier), [dossier])
            for fichier in apres
            if apres[fichier] != avant.get(fichier)
        )
        disparus = sorted(
            _relatif(Path(fichier), racines)
            for fichier in avant
            if fichier not in apres
        )
        if not ecrits and not disparus:
            return ""
        morceaux = []
        if ecrits:
            morceaux.append("écrit : " + ", ".join(ecrits))
        if disparus:
            morceaux.append("disparu : " + ", ".join(disparus))
        return "\n[dans le dossier de travail] " + " · ".join(morceaux)

    # ── Vase 1, nefesh : lire ──────────────────────────────
    def lire(chemin: str) -> str:
        fichier = _resoudre(chemin)
        if not fichier.is_file():
            return RetourOutil(f"introuvable : {chemin}", absent=chemin)
        contenu = fichier.read_text(encoding="utf-8", errors="replace")
        if len(contenu) > LIMITE_OBSERVATION:
            contenu = contenu[:LIMITE_OBSERVATION] + "\n… (tronqué)"
        return RetourOutil(contenu)

    # ── Vase 2, ruach : écrire ─────────────────────────────────────
    def ecrire(chemin: str, contenu: str) -> str:
        return ecrire_texte(base, chemin, contenu)

    # ── Vase 3, neshamah : chercher ────────────────────────────────
    def chercher(motif: str, chemin: str = "") -> str:
        """Cherche un motif dans le projet, comme `search_files` chez Hermès.

        Rend « fichier:ligne: texte » pour chaque ligne trouvée, jusqu'à
        LIMITE_RESULTATS. Les fichiers cachés et le dossier `.git` sont écartés :
        une recherche qui rend le dépôt entier ne guide personne.
        """
        dossiers = _racines_de(chemin)
        if chemin and not any(d.is_dir() for d in dossiers):
            return RetourOutil(f"introuvable : {chemin}", absent=chemin)
        trouve: list[str] = []
        premier = None
        incomplet = False

        def noter_panne(_erreur: OSError) -> None:
            nonlocal incomplet
            incomplet = True

        for dossier in dossiers:
            if len(trouve) >= LIMITE_RESULTATS:
                break
            if any(p.startswith(".") for p in dossier.parts):
                continue
            # rglob peut passer silencieusement sur un dossier inaccessible.
            # Garder le même ordre de chemins avant de prendre les premières lignes.
            fichiers: list[Path] = []
            for chemin_base, sous_dossiers, noms in os.walk(dossier, onerror=noter_panne):
                sous_dossiers[:] = [n for n in sous_dossiers if not n.startswith(".")]
                fichiers.extend(Path(chemin_base) / n for n in noms if not n.startswith("."))
            for fichier in sorted(fichiers):
                try:
                    if not stat.S_ISREG(fichier.stat().st_mode):
                        continue
                    lignes = fichier.read_text(encoding="utf-8", errors="replace").splitlines()
                except OSError as exc:
                    noter_panne(exc)
                    continue
                for numero, ligne in enumerate(lignes, start=1):
                    debut = ligne.find(motif)
                    if debut >= 0:
                        montre = _relatif(fichier, racines)
                        adresse = f"{montre}:{numero}: "
                        extrait, position = _ligne_trouvee(ligne, debut, len(motif))
                        if motif and not trouve:
                            premier = (adresse, extrait, position)
                        trouve.append(adresse + extrait)
                        if len(trouve) >= LIMITE_RESULTATS:
                            break
                if len(trouve) >= LIMITE_RESULTATS:
                    break
        if not trouve and not incomplet:
            return RetourOutil(f"aucune occurrence de « {motif} »")

        suffixe = f"\n… ({len(trouve)} lignes, premières seulement)" if len(trouve) >= LIMITE_RESULTATS else ""
        if incomplet:
            trouve.insert(0, AVIS_RECHERCHE)
        apercu = _apercu_recherche(*premier, len(motif), incomplet) if premier else None
        return RetourOutil("\n".join(trouve) + suffixe, echec=incomplet, apercu=apercu)

    # ── Vase 4, chayah : exécuter ──────────────────────────────────
    def executer(commande: str, workdir: str = "") -> str:
        """Exécute une commande dans le projet, à la façon de la `terminal` d'Hermès Agent.

        Le bac à sable, c'est la racine du golem : un `workdir` qui en sort rend
        une phrase, jamais un silence. Et quand un dossier est déclaré,
        l'observation dit ce qu'il a vu écrire, pour que le modèle sache ce
        qu'il a touché. Le délai par défaut vient du dépôt officiel (180 s), et
        un délai dépassé est rendu comme une réponse, jamais levé en exception.
        """
        cible = (base / workdir).resolve() if workdir else base
        if not _aire_de_jeu(cible):
            return RetourOutil(
                f"hors du bac à sable : « {workdir} » n'est pas dans le projet ({base})",
                echec=True)
        avant = _inventaire(cible) if workdir else {}
        dossier = str(cible)
        try:
            resultat = subprocess.run(
                commande, shell=True, cwd=dossier,
                capture_output=True, text=True, timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return RetourOutil(f"timeout après {timeout} s : {commande}", echec=True)
        except OSError as exc:
            return RetourOutil(f"impossible d'exécuter : {exc}", echec=True)
        sortie = (resultat.stdout or "").rstrip()
        if resultat.stderr and resultat.stderr.strip():
            sortie = f"{sortie}\n{resultat.stderr.strip()}".strip()
        if not sortie:
            sortie = f"(aucune sortie) code {resultat.returncode}".replace("{resultat.returncode}", str(resultat.returncode))
        elif len(sortie) > LIMITE_OBSERVATION:
            sortie = sortie[:LIMITE_OBSERVATION]
            sortie += "\n… (troncé)"
        if workdir:
            sortie = sortie + _trace_des_ecrits(cible, avant)
        return RetourOutil(sortie, echec=resultat.returncode != 0)

    # ── Vase 5, yechidah : déléguer ──────────────────────────────
    def deleguer(tache: str, contexte: str = "") -> str:
        """Confie la tâche à un enfant du harnais, comme `delegate_task`.

        La délégation dispose au plus de la lecture et de l'écriture. Elle
        conserve les limites et les confirmations de la demande d'origine.
        Elle a ses propres tours et ne partage pas le fil du modèle.
        """
        if fabrique_modele is None:
            return RetourOutil("déléguer indisponible : aucun modèle n'a été fourni à la construction des vases",
                               echec=True)
        parent = outils.appelant
        permis = [nom for nom in ("lire", "ecrire") if nom in outils.noms()
                  and (parent is None or parent.autorise_delegation(nom))]
        outils_enfant = construire_vases(
            base, fabrique_modele=None, tours_enfant=tours_enfant,
            noms=permis,
        )
        harnais_enfant = HarnaisKabbalistique(Inscription(
            portee=f"enfant délégué : {tache[:80]}",
            permissions=permis,
            duree="cette délégation",
            proprietaire="le parent du harnais",
        ))
        prompt = f"{contexte}\n\nTâche : {tache}" if contexte else tache
        enfant = BoucleAgent(
            harnais_enfant, fabrique_modele(), outils_enfant, max_tours=tours_enfant,
            seuil_debordement=parent.seuil_debordement if parent is not None else 20000,
            capteur=parent.capteur if parent is not None else None,
        )
        if parent is not None:
            parent.encadrer_delegation(enfant)
        # Le client persistant du parent peut être en cours d'utilisation.
        # Transmettre chaque fois le fil complet de l'enfant sur la voie isolée.
        rapport = enfant.tourner(prompt, ephemere=True, conserver_demande=True, _parent=parent)
        if rapport.termine:
            return RetourOutil(f"[délégué, {rapport.tours} tour(s)] {rapport.reponse}")
        if rapport.envoi_incertain:
            raise EnvoiIncertain(AVIS_DOUBLON)
        if rapport.debordement and rapport.avis:
            raise RefusContexte("Délégation suspendue. " + rapport.avis)
        return RetourOutil(f"[délégué, échec en {rapport.tours} tour(s)] {rapport.echec or 'pas de FIN'}",
                           echec=True)

    # La description porte la signature, sinon le modèle devine les noms
    # d'arguments (la course réelle du 09/12 l'a montré : trois essais avant
    # de tomber sur « chemin »). On donne la forme JSON attendue.
    vases = [
        (
            "lire",
            'lire un fichier texte du projet — arguments : {"chemin": "..."}',
            lire,
        ),
        (
            "ecrire",
            'écrire un fichier texte du projet — arguments : '
            '{"chemin": "...", "contenu": "..."}',
            ecrire,
        ),
        (
            "chercher",
            'chercher un motif dans les fichiers du projet, rend « fichier:ligne: texte » '
            '— arguments : {"motif": "...", "chemin": "facultatif, sous-dossier"}',
            chercher,
        ),
        (
            "executer",
            'exécuter une commande shell dans le projet, rend sa sortie '
            f'(défaut {timeout} s) — arguments : '
            '{"commande": "...", "workdir": "facultatif, sous-dossier"}',
            executer,
        ),
        (
            "deleguer",
            'confier une tâche à un enfant du harnais et rend sa réponse '
            '— arguments : {"tache": "...", "contexte": "facultatif"}',
            deleguer,
        ),
    ]
    retenus = noms if noms is not None else [nom for nom, _, _ in vases]
    for nom, description, fonction in vases:
        if nom in retenus:
            outils.enregistrer(nom, description, fonction,
                               racine_ecriture=base if nom == "ecrire" else None)
    return outils
