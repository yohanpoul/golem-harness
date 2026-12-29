#!/usr/bin/env python3
"""
Golem : le point d'entr®e CLI de l'agent autonome.
========================================================

C'est le geste qui fait de Golem un harnais installable plutôt qu'une
bibliothèque (Option A, 09/12/2026) : on l'installe, on le lance, il tourne.

    python3 golem.py --install     # poser le dossier dédié (data/) prêt à vivre
    python3 golem.py --demo        # démonstration hors ligne (modèle simulé)
    python3 golem.py "ma tâche"    # boucle d'agent avec un modèle API
    python3 golem.py --version     # V1

Sans --modele, le CLI prend un modèle API si une clé est présente
(GOLEM_API_KEY ou OPENROUTER_API_KEY), sinon il tombe en simulé.

L'état du golem est persisté dans un espace de données privé (`data/`, jamais
commité) : la première course crée `data/etat.json`, les suivantes le
reprennent. L'agent monte d'une session à l'autre.

Compartimentation (la règle de tous les harnais étudiés, Hermès Agent compris) :
le dépôt ne contient que le **code** (le harnais public installable) ; les
données de chaque installation (état, mémoire, conversations) vivent dans
`data/`, chez elle, et ne partent jamais sur Internet. Seule la requête au
modèle (Claude, OpenRouter…) traverse le réseau, aller-retour.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

import config as _config
import providers
import lexique
from capacite import charger_fenetre
from usage import decrire_appels
from noyau import NOMBRE_ETINCELLES, HarnaisKabbalistique, Inscription
from outils import construire_vases
from runtime import (
    VERSION,
    BoucleAgent,
    Capteur,
    EtatAgent,
    Modele,
    ModeleAPI,
    ModeleCLI,
    ModeleError,
    ModeleSimule,
    etat_du_harnais,
    restaurer_harnais,
)

ICI = Path(__file__).resolve().parent
# L'espace de données privé de l'installation : état, mémoire, conversations.
# Jamais commité (voir .gitignore) ; le dépôt public ne contient que le code.
DATA = ICI / "data"
ETAT_DEFAUT = DATA / "etat.json"

# Source officielle du code public pour la mise à jour plug-and-play (même sans .git).
ARCHIVE_PUBLIC_URL = (
    "https://github.com/yohanpoul/golem-harness/archive/refs/heads/main.tar.gz"
)
EXTENSIONS_CODE = frozenset({".py", ".sh", ".md", ".html"})
DOSSIERS_PRESERVES = frozenset(
    {"data", ".git", ".env", ".venv", "venv", "__pycache__"}
)


def est_commande_update(texte: str) -> bool:
    """Reconnaît les commandes de mise à jour tapées dans la conversation."""
    normalise = " ".join(texte.strip().lower().split())
    return normalise in {"golem update", "/update", "golem --update"}

# Script de démonstration hors ligne : écrire un fichier, puis clore.
DEMO_REPONSES = [
    'OUTIL: ecrire {"chemin": "prague.txt", "contenu": "Prague, ville de ponts."}',
    "FIN: le fichier prague.txt est écrit ; la démonstration est terminée.",
]


def proprietaire_par_defaut() -> str:
    """Le propriétaire par défaut : l'utilisateur de la machine.

    Le dépôt public ne porte aucun nom : chaque installation pose le sien.
    C'est la règle de compartimentation d'Hermès Agent, appliquée au nom.
    """
    return getpass.getuser()


# La constitution par défaut, semée à l'installation : le Nom sur le front du
# golem (portée, permissions, durée, propriétaire). C'est la configuration, un
# objet de première classe, comme chez aucun harnais connu.
CONSTITUTION_PAR_DEFAUT = {
    "portee": "exécuter la tâche demandée dans la limite de la portée",
    "permissions": ["lire", "ecrire"],
    "duree": None,
    "proprietaire": proprietaire_par_defaut(),
}

# L'index de la mémoire à cinq étages : le dossier dédié memoire/ et son mode
# d'emploi. La mémoire est un acte (zekhirah), pas un stockage ; les cinq
# étages suivent les cinq niveaux d'âme (Zohar ; Moshe Miller, « Neshamah »).
INDEX_MEMOIRE = """# La mémoire à cinq étages

1. Les faits observés
2. Les habitudes et le caractère
3. La compréhension
4. L’identité
5. L’essentiel
"""

LIVRE_ENTETE = """# Journal de mémoire

Golem consigne ici les informations utiles d’une session à l’autre.
"""


def installer(dossier: Path = DATA, inscription: Inscription | None = None) -> Path:
    """Le geste d'installation : poser le dossier dédié du golem.

    C'est le plug and play : le client installe Golem, et l'installation pose
    `data/` avec toute la configuration par défaut, dictée par le système
    kabbalistique :

    - `constitution.json` — le Nom sur le front (portée, permissions, durée,
      propriétaire) ;
    - `memoire/MEMORY.md` — la mémoire à cinq étages, son dossier et son index ;
    - `livre.md` — le livre de remembrance (sefer zekhirah).

    Idempotent : aucune donnée existante n'est écrasée. Le dépôt public ne
    contient que le code ; ce dossier-ci est privé (jamais commité).
    """
    dossier.mkdir(parents=True, exist_ok=True)

    # 1. Le Nom sur le front : la constitution (portée, permissions, durée,
    #    propriétaire). Objet de première classe.
    constitution = dossier / "constitution.json"
    if not constitution.exists():
        donnees = dict(CONSTITUTION_PAR_DEFAUT)
        if inscription is not None:
            donnees = {
                "portee": inscription.portee,
                "permissions": list(inscription.permissions),
                "duree": inscription.duree,
                "proprietaire": inscription.proprietaire,
            }
        constitution.write_text(
            json.dumps(donnees, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    # 2. La mémoire à cinq étages : son dossier dédié et son index.
    memoire = dossier / "memoire"
    memoire.mkdir(exist_ok=True)
    index = memoire / "MEMORY.md"
    if not index.exists():
        index.write_text(INDEX_MEMOIRE, encoding="utf-8")

    # 3. Le livre de remembrance (sefer zekhirah).
    livre = dossier / "livre.md"
    if not livre.exists():
        livre.write_text(LIVRE_ENTETE, encoding="utf-8")

    return dossier


def constitution_par_defaut(args: argparse.Namespace) -> Inscription:
    return Inscription(
        portee=args.portee or "exécuter la tâche demandée dans la limite de la portée",
        # Les cinq vases (outils.py) : un par âme. La constitution autorise ce
        # que les vases contiennent ; sans elle, la boucle refuse les trois
        # derniers vases au milieu d'une course réelle (mesuré le 09/12/2026).
        permissions=["lire", "ecrire", "chercher", "executer", "deleguer"],
        duree=args.duree,
        proprietaire=args.proprietaire or proprietaire_par_defaut(),
    )


def construire_modele(args: argparse.Namespace):
    """Le modèle de la course : un fournisseur du registre, ou un simulé.

    Interchangeable par construction : la connexion est un contrat
    (`Modele.prier`), pas un fournisseur. Le registre (`providers.py`) déclare
    pour chaque fournisseur son `auth`, comme le fait Hermès Agent :
    clé d'API (`openrouter`, `google-ai-studio`) ou **abonnement**
    (`google-abonnement`, dont le jeton se lit dans le fichier d'`agy`).

    Sans `--fournisseur`, le comportement d'avant subsiste : clé dans
    l'environnement, OpenRouter par défaut.
    """
    if args.modele == "simule":
        return ModeleSimule(list(DEMO_REPONSES))

    if args.fournisseur:
        return _modele_du_fournisseur(args)

    cle = (
        args.cle
        or os.environ.get("GOLEM_API_KEY")
        or os.environ.get("OPENROUTER_API_KEY")
        or ""
    )
    base = args.base_url
    if not base:
        base = (
            "https://openrouter.ai/api/v1"
            if os.environ.get("OPENROUTER_API_KEY")
            else "https://api.openai.com/v1"
        )
    modele_nom = args.modele_nom or os.environ.get("GOLEM_MODELE") or "openrouter/auto"
    if not cle:
        raise SystemExit(
            "aucune clé API : fournir --cle, ou GOLEM_API_KEY / OPENROUTER_API_KEY, "
            "ou lancer avec --modele simule"
        )
    return ModeleAPI(base_url=base, model=modele_nom, api_key=cle,
                     max_tokens=args.max_tokens, fenetre=getattr(args, "fenetre", None))


def _modele_du_fournisseur(args: argparse.Namespace) -> Modele:
    """Construit le modèle d'un fournisseur du registre (`providers.py`).

    Le secret vient, dans l'ordre : de `--cle`, des variables d'environnement
    déclarées par le fournisseur, puis du fichier de jeton pour un abonnement.
    Rien n'est deviné : un fournisseur sans secret lève une erreur qui dit
    quoi créer. Un fournisseur dont la route est portée par un client
    (`commande`) se prie par `ModeleCLI` : le client a son propre jeton.
    """
    try:
        fournisseur = providers.resoudre(args.fournisseur)
    except KeyError:
        raise SystemExit(
            f"fournisseur inconnu : {args.fournisseur!r} ; "
            f"connus : {', '.join(providers.noms())}"
        )
    if fournisseur.id == "simule":
        return ModeleSimule(list(DEMO_REPONSES))
    if fournisseur.commande:
        modele_nom = args.modele_nom or os.environ.get("GOLEM_MODELE") or ""
        if not modele_nom:
            raise SystemExit(
                f"{fournisseur.etiquette} : nommer un modèle avec --modele-nom. "
                "Ceux de l'abonnement se lisent dans `agy models` "
                "(gemini-4-neon-high, gemini-4-carbon-high, gemini-4-hydrogen-high, "
                "claude-opus-5-5-high…) ; `gemini-4-neon` seul n'existe pas."
            )
        return ModeleCLI(commande=[fournisseur.commande], model=modele_nom,
                         effort=args.effort, max_tokens=args.max_tokens,
                         fenetre=getattr(args, "fenetre", None))
    secret = args.cle or providers.cle(fournisseur) or providers.jeton(fournisseur)
    if not secret and not fournisseur.cle_optionnelle:
        manquant = (
            f"jeton absent de {fournisseur.jeton} : lancer `agy` une fois pour le créer"
            if fournisseur.auth == "oauth"
            else f"aucune clé dans {', '.join(fournisseur.envs) or 'aucune variable déclarée'}"
        )
        raise SystemExit(f"{fournisseur.etiquette} : {manquant} (ou --modele simule)")
    if not secret and fournisseur.cle_optionnelle:
        secret = "local"
    modele_nom = args.modele_nom or os.environ.get("GOLEM_MODELE") or ""
    if not modele_nom:
        raise SystemExit(
            f"{fournisseur.etiquette} : nommer un modèle avec --modele-nom. "
            "Ceux de l'abonnement se lisent dans la réponse de "
            "`v1internal:fetchAvailableModels` (gemini-3-flash, "
            "gemini-4-hydrogen-sonar, claude-opus-5-5-high…) ; `gemini-4-neon` "
            "n'existe pas de ce côté."
        )
    return ModeleAPI(
        base_url=args.base_url or fournisseur.base_url,
        model=modele_nom,
        api_key=secret,
        max_tokens=args.max_tokens,
        fenetre=getattr(args, "fenetre", None),
        protocole=fournisseur.protocole,
        agent=fournisseur.agent,
        effort=args.effort,
    )


def _afficher_fournisseurs() -> None:
    """Le registre, tel qu'Hermès le tient : id, auth, point d'entrée."""
    print("Registre des fournisseurs (providers.py) :")
    for fournisseur in providers.REGISTRE.values():
        print(f"\n  {fournisseur.id} — {fournisseur.etiquette}")
        print(f"    auth     : {fournisseur.auth}")
        print(f"    protocole: {fournisseur.protocole}")
        if fournisseur.base_url:
            print(f"    entrée   : {fournisseur.base_url}")
        if fournisseur.envs:
            print(f"    clés     : {', '.join(fournisseur.envs)}")
        if fournisseur.jeton:
            presente = "présent" if providers.jeton(fournisseur) else "absent"
            print(f"    jeton    : {fournisseur.jeton} ({presente})")
        if fournisseur.note:
            print(f"    note     : {fournisseur.note}")


def _secret_present(args: argparse.Namespace) -> bool:
    """Y a-t-il une clé d'API dans l'environnement, sans `--fournisseur` ?"""
    return bool(args.cle or os.environ.get("GOLEM_API_KEY")
                or os.environ.get("OPENROUTER_API_KEY"))


def _coffre_auto(dossier: Path) -> Path | None:
    """Le coffre (ta source du monde), reconnu par sa signature (brain/memoire/ + AGENTS.md).

    Le golem qui vit dans le coffre lit le coffre comme sa source. Le clone
    public, installé ailleurs, n'a pas de coffre et lit son propre dossier :
    une source, un être, un corps privé, et pas de deuxième système de mémoire.
    """
    for parent in Path(dossier).resolve().parents:
        if (parent / "brain" / "memoire").is_dir() and (parent / "AGENTS.md").is_file():
            return parent
    return None


def _discuter(
    boucle: "BoucleAgent",
    harnais,
    chemin_etat: Path,
    sur_update=None,
) -> int:
    """Discuter avec le golem : un message par tour de la boucle.

    L'expérience d'usage (le sixième point de la barre V1). Le golem garde son
    état entre les messages : la conversation continue, l'être monte par
    tikkun, et chaque message est persisté dans `etat.json`. `quit` sort ;
    `golem update` met le code à jour sans toucher aux données privées.
    """
    print("Golem, agent autonome. Écris ta tâche ;")
    print("'golem update' pour mettre à jour, 'quit' pour sortir.\n")
    while True:
        try:
            texte = input("toi> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not texte:
            continue
        if texte.lower() in {"quit", "exit", ":q"}:
            break
        if est_commande_update(texte) and sur_update is not None:
            print("[mise à jour] récupération de la dernière version publique…")
            ok, message = sur_update()
            print(f"[mise à jour] {message}\n")
            if ok:
                etat_du_harnais(harnais).sauvegarder(chemin_etat)
                print("[mise à jour] redémarrage sur la nouvelle version…\n")
                os.execv(sys.executable, [sys.executable, *sys.argv])
            continue
        try:
            rapport = boucle.tourner(texte, conserver_demande=True)
        except ModeleError as exc:
            print(f"[échec] le modèle n'a pas répondu : {exc}\n")
            continue
        _afficher_rapport(rapport)
        _afficher_econs(harnais)
        chemin = etat_du_harnais(harnais).sauvegarder(chemin_etat)
        print(f"[état] persisté : {chemin}\n")
    return 0


def _ouvrir_conversation(
    boucle,
    harnais,
    chemin_etat: Path,
    modele_nom: str,
    sur_update=None,
    fournisseur_id: str = "",
    effort: str = "",
    base_url: str = "",
) -> int:
    """La conversation, à la hauteur des grands harnais.

    L'écran plein cadre (ui.py) d'abord : salon rendu, cartes
    d'outils, barre d'état, thèmes. Sans Textual, le REPL sobre
    reprend la main : rien n'est perdu, personne n'est bloqué.
    """
    from ui import TEXTUAL, discuter_tui
    if not TEXTUAL:
        return _discuter(boucle, harnais, chemin_etat, sur_update=sur_update)
    return discuter_tui(
        boucle,
        harnais,
        chemin_etat,
        modele_nom,
        sur_update=sur_update,
        fournisseur_id=fournisseur_id,
        effort=effort,
        base_url=base_url,
    )


def _afficher_econs(harnais) -> None:
    """Le bilan des leçons :  ce que les échecs ont rendu."""
    rapport = harnais.birur.rapport()
    if rapport["qelipot"] == 0:
        return
    print("  " + lexique.lecons(rapport))

def _afficher_rapport(rapport, titre: str = "rapport") -> None:
    print(f"\n[{titre}]")
    if rapport.termine:
        print(f"  terminé en {rapport.tours} tour(s) ; réponse : {rapport.reponse}")
    elif getattr(rapport, "avis", None):
        print(f"  {rapport.avis}")
    else:
        print(f"  non terminé ({rapport.tours} tours) ; échec : {rapport.echec}")
        if rapport.debordement:
            print("  le contexte a débordé, l’alignement a été interrompu ; "
          "à réparer avant la course suivante.")
    print(
        f"  maturation : {lexique.niveau(rapport.ame)} · " 
        f"état : {lexique.etat_du_golem(rapport.lettre)} · "
        f"alignement : {lexique.alignement(rapport.colle)} · "
        f"réparations : {rapport.tikkuns}"
    )
    if getattr(rapport, "appels", ()):
        print(decrire_appels(rapport.appels))
    if rapport.orchestration:
        orch = rapport.orchestration
        valeur = list(orch.values())[0] if orch else ""
        reglage = orch.get("zivvug", "?")
        print("  capacité cognitive : " + lexique.capacite(valeur) +
" · auto-réglage : " + reglage)

def demo() -> int:
    """La démonstration hors ligne : la boucle d'agent en marche, sans réseau.

    Un modèle simulé écrit prague.txt puis clos. C'est la preuve que le
    plumbing tourne seul : point d'entrée, boucle, outils, constitution,
    persistance.
    """
    dossier = Path(tempfile.mkdtemp(prefix="golem-demo-"))
    harnais = HarnaisKabbalistique(
        Inscription(
            portee="démonstration hors ligne du harnais Golem",
            permissions=["lire", "ecrire", "chercher", "executer", "deleguer"],
            duree="cette démonstration",
            proprietaire=proprietaire_par_defaut(),
        ),
        source="la Torah",
    )
    simule = ModeleSimule(list(DEMO_REPONSES))
    boucle = BoucleAgent(
        harnais,
        simule,
        construire_vases(dossier, lambda: simule),
        journal=print,
        capteur=Capteur(dossier),
    )
    rapport = boucle.tourner(
        "Écris un fichier prague.txt avec une phrase sur le golem de Prague, "
        "puis clos la tâche."
    )
    _afficher_rapport(rapport, "démonstration")
    _afficher_econs(harnais)
    print(f"\n[dossier de démonstration] {dossier}")
    return 0 if rapport.termine else 1


def _inventaire(dossier: Path) -> dict[str, int]:
    """L'inventaire des données privées d'une installation : fichier → taille."""
    if not dossier.is_dir():
        return {}
    return {
        str(f.relative_to(dossier)): f.stat().st_size
        for f in sorted(dossier.rglob("*")) if f.is_file()
    }


def _remplacer_fichier_atomique(source: Path, destination: Path) -> None:
    """Remplace destination par source sans fenêtre de fichier à moitié écrit."""
    tmp = destination.with_name(f".{destination.name}.update.tmp")
    shutil.copy2(source, tmp)
    os.replace(tmp, destination)


def _mettre_a_jour_par_archive(racine: Path, archive_url: str) -> tuple[bool, str]:
    """Télécharge l'archive officielle du code public et met à jour les fichiers de code.

    Inspiré de `update_cmd_zip.py` d'Hermès Agent : extraction isolée, contrôle
    anti-traversée de chemin, remplacement atomique des seuls fichiers de code
    à la racine, préservation stricte de `data/` et des dossiers privés.
    """
    with tempfile.TemporaryDirectory(prefix="golem-update-") as zone:
        dossier_tmp = Path(zone)
        archive_locale = dossier_tmp / "golem-public.tar.gz"
        try:
            if archive_url.startswith(("http://", "https://", "file://")):
                req = urllib.request.Request(
                    archive_url, headers={"User-Agent": "Golem-Updater/1.0"}
                )
                with urllib.request.urlopen(req, timeout=45) as rep:
                    archive_locale.write_bytes(rep.read())
            else:
                shutil.copy2(Path(archive_url), archive_locale)
        except Exception as exc:
            return False, f"impossible de télécharger la mise à jour : {exc}"

        extrait = dossier_tmp / "extrait"
        extrait.mkdir()
        try:
            with tarfile.open(archive_locale, "r:gz") as tar:
                membres_surs = []
                for membre in tar.getmembers():
                    if membre.issym() or membre.islnk():
                        continue
                    cible = (extrait / membre.name).resolve()
                    if not str(cible).startswith(str(extrait.resolve())):
                        return False, f"chemin interdit dans l'archive : {membre.name}"
                    membres_surs.append(membre)
                tar.extractall(extrait, members=membres_surs)
        except Exception as exc:
            return False, f"archive de mise à jour invalide : {exc}"

        candidats = list(extrait.rglob("golem.py"))
        if not candidats:
            return False, "l'archive téléchargée ne contient pas golem.py"
        source_racine = candidats[0].parent

        copies = 0
        for fichier in sorted(source_racine.iterdir()):
            if not fichier.is_file():
                continue
            if fichier.name in DOSSIERS_PRESERVES or fichier.name.startswith("."):
                continue
            if fichier.suffix not in EXTENSIONS_CODE:
                continue
            _remplacer_fichier_atomique(fichier, racine / fichier.name)
            copies += 1

        if copies == 0:
            return False, "aucun fichier de code trouvé dans l'archive"
        return True, f"{copies} fichiers de code mis à jour depuis le dépôt public"


def executer_mise_a_jour(
    dossier: Path,
    inscription: Inscription,
    racine: Path | None = None,
    archive_url: str | None = None,
) -> tuple[bool, str]:
    """Met à jour le CODE d'une installation sans toucher à SES DONNÉES.

    Deux voies (comme Hermès Agent) :
    1. si le dossier est un dépôt Git avec un distant : `git pull --ff-only` ;
    2. sinon : téléchargement de l'archive officielle du dépôt public GitHub
       et remplacement atomique des fichiers de code uniquement.

    Dans tous les cas, l'inventaire des données privées (`data/`) est comparé
    avant et après : si un fichier a disparu, la mise à jour échoue.
    """
    avant = _inventaire(dossier)
    racine_eff = Path(racine) if racine is not None else Path(__file__).resolve().parent
    distants = (
        subprocess.run(
            ["git", "-C", str(racine_eff), "remote"],
            capture_output=True,
            text=True,
            timeout=30,
        ).stdout.split()
        if (racine_eff / ".git").is_dir()
        else []
    )

    detail_code = ""
    if (racine_eff / ".git").is_dir() and not distants:
        detail_code = "ce code est déjà la version de référence locale"
    elif (racine_eff / ".git").is_dir() and distants:
        ancien = subprocess.run(
            ["git", "-C", str(racine_eff), "describe", "--tags", "--always"],
            capture_output=True,
            text=True,
            timeout=30,
        ).stdout.strip()
        pull = subprocess.run(
            ["git", "-C", str(racine_eff), "pull", "--ff-only"],
            capture_output=True,
            text=True,
            timeout=120,
        )
        nouveau = subprocess.run(
            ["git", "-C", str(racine_eff), "describe", "--tags", "--always"],
            capture_output=True,
            text=True,
            timeout=30,
        ).stdout.strip()
        if pull.returncode != 0:
            detail = (pull.stdout + pull.stderr).strip()
            return False, f"le pull git a échoué ({ancien}) : {detail}"
        detail_code = f"version {ancien} → {nouveau}"
    else:
        url = archive_url or os.environ.get("GOLEM_ARCHIVE_URL") or ARCHIVE_PUBLIC_URL
        ok_arch, detail_code = _mettre_a_jour_par_archive(racine_eff, url)
        if not ok_arch:
            return False, detail_code

    installer(dossier, inscription)
    apres = _inventaire(dossier)
    perdus = sorted(n for n in avant if n not in apres)
    garde = f"{len(apres)} fichier(s), {sum(apres.values())} octets"
    if perdus:
        return False, f"données gardées : {garde} ; PERDUS : {perdus}"
    return True, f"{detail_code} ; données gardées à 100 % ({garde})"


def _mettre_a_jour(dossier: Path, inscription: Inscription) -> int:
    """Point d'entrée CLI de `--update` et `golem update`."""
    ok, message = executer_mise_a_jour(dossier, inscription)
    print(f"[mise à jour] {message}")
    return 0 if ok else 1


def servir(args: argparse.Namespace, dossier: Path,
          coffre: Path | None = None) -> int:
    """Ouvrir le harnais à UN CLIENT : `golem serve`, le protocole ACP.

    Le golem cesse d'être un programme qu'on parle : il devient un service que
    d'autres programmes conduisent (Zed, le bouton Golem, Orca). stdout est le
    canal du client, si bien que tout diagnostic part à stderr.

    Chaque session monte sa propre boucle avec son modèle et ses outils.
    Une nouvelle conversation peut reprendre l’état du dossier. Son fil et
    les choix de confirmation repartent à zéro à chaque ouverture.
    """
    import acp

    if args.modele is None:
        # Un fournisseur nommé est une promesse : on l'honore ou on l'erreur.
        args.modele = ("api" if args.fournisseur or _secret_present(args)
                       else "simule")

    def diagnostic(texte: str) -> None:
        sys.stderr.write(texte.replace("\n", " ") + "\n")

    def construire(cible: Path) -> "BoucleAgent":
        inscription = constitution_par_defaut(args)
        installer(cible, inscription)
        chemin_etat = cible / "etat.json"
        etat = EtatAgent.charger(chemin_etat)
        harnais = (restaurer_harnais(etat) if etat is not None else
                   HarnaisKabbalistique(
                       inscription, source=args.source, kavanah=args.kavanah))
        modele = construire_modele(args)
        return BoucleAgent(
            harnais,
            modele,
            construire_vases(cible, lambda: modele, coffre=coffre),
            max_tours=args.max_tours,
            max_tokens=args.max_tokens,
            capteur=Capteur(cible),
            seuil_debordement=args.seuil_debordement,
        )

    diagnostic(f"[client] Golem {VERSION}, protocole client-agent ; "
               "Ctrl-D ferme le canal.")
    return acp.servir(construire, diagnostic=diagnostic)


def principal(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="golem",
        description="Golem, un agent autonome : boucle, outils, "
        "mémoire persistante, réparation automatique des écs (V1).",
    )
    parser.add_argument("tache", nargs="?", help="la tâche à confier au golem")
    parser.add_argument("--demo", action="store_true",
                        help="démonstration hors ligne avec un modèle simulé")
    parser.add_argument("--install", action="store_true",
                        help="poser le dossier dédié (data/) avec toute la "
                             "configuration par défaut, prêt à vivre")
    parser.add_argument("--update", action="store_true",
                        help="mettre à jour le code de CETTE installation sans "
                             "toucher à ses données : git pull puis ré-installation "
                             "idempotente ; l'inventaire des données est fait avant "
                             "et après pour prouver qu'aucune n'a disparu")
    parser.add_argument("--version", action="store_true", help="afficher la version")
    parser.add_argument("--modele", choices=["api", "simule"], default=None,
                        help="forcera api ou simule (défaut : api si un secret existe)")
    parser.add_argument("--fournisseur", default=None, choices=providers.noms(),
                        help="le point d'entrée : clé d'API (openrouter, "
                             "google-ai-studio) ou abonnement (google-abonnement)")
    parser.add_argument("--fournisseurs", action="store_true",
                        help="lire le registre des fournisseurs")
    parser.add_argument("--modele-nom", default=None,
                        help="le nom du modèle (ex. openrouter/auto, gpt-4o, llama3)")
    parser.add_argument("--base-url", default=None,
                        help="URL de base d'une API compatible OpenAI")
    parser.add_argument("--cle", default=None,
                        help="la clé API (défaut : GOLEM_API_KEY, puis OPENROUTER_API_KEY)")
    parser.add_argument("--effort", default="",
                        choices=["", "none", "low", "medium", "high", "xhigh", "max"],
                        help="l'effort de raisonnement demandé au modèle "
                             "(voyage `agy` seulement)")
    parser.add_argument("--max-tokens", type=int, default=8000,
                        help="plafond de réponse demandé aux API (8000 jetons par défaut). "
                             "Avec un programme local, une réserve éventuelle ne borne pas sa sortie.")
    parser.add_argument("--fenetre-locale", type=int, metavar="N",
                        help="limite estimée en jetons, entrée et réserve --max-tokens comprises. "
                             "À utiliser avec --compteur-local.")
    parser.add_argument("--compteur-local", metavar="FICHIER",
                        help="fichier tokenizer.json local pour --fenetre-locale. "
                             "Nécessite le module Python tokenizers.")
    parser.add_argument("--etat", default=None,
                        help=f"chemin de l'état persisté (défaut : {ETAT_DEFAUT})")
    parser.add_argument("--max-tours", type=int, default=12,
                        help="nombre maximum de tours de la boucle (défaut : 12)")
    parser.add_argument("--coffre", default=None,
                        help="racine de LECTURE supplémentaire : le coffre "
                             "(ta source du monde), la source du golem. lire et chercher "
                             "l'interrogent, écrire n'y écrit pas. Défault : "
                             "détecté en remontant depuis le dossier du golem "
                             "(le coffre se reconnaît à brain/memoire/ et "
                             "AGENTS.md).")
    parser.add_argument("--serve", dest="serve", action="store_true",
                        help="ouvrir le harnais à un client : le protocole "
                             "client-agent sur l'entrée standard (golem serve)")
    parser.add_argument("--chat", action="store_true",
                        help="discuter avec le golem : un message par tour de "
                             "la boucle, l'état persisté entre les messages "
                             "(l'expérience d'usage, sixième point de la V1)")
    parser.add_argument("--seuil-debordement", type=int, default=20000,
                        help="limite locale des textes en caractères (20000 par défaut). "
                             "La capacité du modèle en jetons peut différer.")
    parser.add_argument("--portee", default=None, help="la portée de la constitution")
    parser.add_argument("--duree", default=None, help="la durée de la constitution")
    parser.add_argument("--proprietaire", default=None,
                        help="le propriétaire de la constitution (défaut : l'utilisateur de la machine)")
    parser.add_argument("--source", default="la Torah",
                        help="la référence interne de l’agent")
    parser.add_argument("--dossier", default=None,
                        help="le dossier de la course : l'état et les outils y vivent. "
                             "Sans lui, le dossier privé du dépôt (data/).")
    parser.add_argument("--intention", dest="kavanah", metavar="OBJECTIF", default="",
                        help="objectif de la tâche pour guider les améliorations")
    parser.add_argument("--kavanah", dest="kavanah", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.max_tokens <= 0 or args.seuil_debordement <= 0:
        parser.error("--max-tokens et --seuil-debordement doivent être positifs.")
    if (args.fenetre_locale is None) != (args.compteur_local is None):
        parser.error("Indique ensemble --fenetre-locale et --compteur-local.")
    if args.fenetre_locale is not None and args.fenetre_locale <= args.max_tokens:
        parser.error("--fenetre-locale doit dépasser --max-tokens pour laisser de la place à l’entrée.")

    # Le dossier de la course, unique racine de tout ce que le golem lit ou écrit.
    # Sans --dossier, c'est le dossier privé du dépôt. Mesuré le 09/12/2026 : sans
    # cette option, une tâche lancée depuis un dossier de protocole écrivait ses
    # fichiers à la racine du dépôt (data/data/tikkun.md).
    dossier_course = Path(args.dossier).expanduser() if args.dossier else DATA
    _config.charger_env(dossier_course)
    cfg = _config.charger_config(dossier_course)
    if (
        args.fournisseur is None
        and args.modele is None
        and cfg.get("fournisseur") in providers.REGISTRE
    ):
        args.fournisseur = cfg["fournisseur"]
        if not args.modele_nom and cfg.get("modele"):
            args.modele_nom = cfg["modele"]
        if not args.effort and cfg.get("effort"):
            args.effort = cfg["effort"]
        if not args.base_url and cfg.get("base_url"):
            args.base_url = cfg["base_url"]
    if args.fenetre_locale is not None:
        if (args.demo or args.modele == "simule" or args.fournisseur == "simule"
                or not (args.modele or args.fournisseur or _secret_present(args))):
            parser.error("Le compteur local nécessite un modèle configuré. "
                         "Il ne s’applique pas au modèle simulé.")
        try:
            args.fenetre = charger_fenetre(args.fenetre_locale, args.compteur_local)
        except ValueError as exc:
            parser.error(str(exc))
    coffre = (Path(args.coffre).expanduser() if args.coffre
              else _coffre_auto(DATA))
    # `golem serve` ouvre le canal d'un client : stdout lui appartient, donc
    # rien de ce fichier n'y écrit avant ce point.
    if args.serve or args.tache == "serve":
        return servir(args, dossier_course, coffre)

    if coffre is not None:
        print(f"[coffre] la source du golem : {coffre}")

    if args.version:
        print(f"Golem {VERSION} — agent autonome")
        return 0

    if args.fournisseurs:
        _afficher_fournisseurs()
        return 0

    if args.demo:
        return demo()

    if args.update or (not args.chat and args.tache and args.tache.strip().lower() == "update"):
        return _mettre_a_jour(dossier_course, constitution_par_defaut(args))

    if args.install:
        dossier = installer(dossier_course, constitution_par_defaut(args))
        print(f"[installation] dossier dédié posé : {dossier}")
        for chemin in sorted(dossier.rglob("*")):
            if chemin.is_file():
                print(f"  · {chemin.relative_to(dossier)}")
        return 0

    if not args.tache and not args.chat:
        parser.error("il faut une tâche : golem.py \"ma tâche\" (ou --chat, ou --demo)")

    if args.modele is None:
        # Un fournisseur nommé est une promesse : on l'honore ou on l'erreur,
        # jamais un repli silencieux vers le simulé qui cacherait la panne.
        args.modele = "api" if args.fournisseur or _secret_present(args) else "simule"

    # Le modèle est monté avant les vases : le vase yechidah (deleguer) a
    # besoin d'une fabrique de modèle, et un vase nommé est une promesse.
    try:
        modele = construire_modele(args)
    except ModeleError as exc:
        print(f"[échec] le modèle n'a pas répondu : {exc}")
        return 1

    # La persistance : reprendre l'état du golem s'il existe.
    chemin_etat = Path(args.etat) if args.etat else dossier_course / "etat.json"
    etat = EtatAgent.charger(chemin_etat)
    if etat is not None:
        harnais = restaurer_harnais(etat)
        print(f"[état] course reprise de {chemin_etat} : "
              f"{lexique.niveau(etat.ame)}, "
              f"{len(etat.tikkuns)} réparation(s), "
              f"{len(etat.livre)} ligne(s)")
    else:
        harnais = HarnaisKabbalistique(
            constitution_par_defaut(args), source=args.source,
            kavanah=args.kavanah
        )
        print("[état] première course : une nouvelle constitution est inscrite")

    # L'espace de travail du golem, c'est son espace de données privé : tout ce
    # qu'il écrit pendant la tâche reste en local (jamais commité, jamais sur
    # Internet). Un chemin absolu passe quand même vers le projet de l'utilisateur.
    # La première course pose au passage tout le dossier dédié (plug and play).
    installer(dossier_course, constitution_par_defaut(args))
    try:
        boucle = BoucleAgent(
            harnais,
            modele,
            construire_vases(dossier_course, lambda: boucle.modele, coffre=coffre),
            max_tours=args.max_tours,
            max_tokens=args.max_tokens,
            journal=print,
            capteur=Capteur(dossier_course, coffre=coffre),
            seuil_debordement=args.seuil_debordement,
        )
        if args.chat:
            inscription_courante = constitution_par_defaut(args)
            return _ouvrir_conversation(
                boucle,
                harnais,
                chemin_etat,
                getattr(modele, "model", ""),
                sur_update=lambda: executer_mise_a_jour(
                    dossier_course, inscription_courante
                ),
                fournisseur_id=args.fournisseur or ("simule" if args.modele == "simule" else ""),
                effort=args.effort,
                base_url=args.base_url or "",
            )
        rapport = boucle.tourner(args.tache, conserver_demande=True)
    except ModeleError as exc:
        print(f"[échec] le modèle n'a pas répondu : {exc}")
        return 1

    _afficher_rapport(rapport)
    _afficher_econs(harnais)
    chemin = etat_du_harnais(harnais).sauvegarder(chemin_etat)
    print(f"\n[état] sauvegardé : {chemin}")
    return 0 if rapport.termine else 1


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
