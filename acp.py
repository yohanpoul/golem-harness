#!/usr/bin/env python3
"""
Golem piloté par un client : le protocole client-agent (ACP).
=============================================================

`golem serve` ouvre le harnais à l'extérieur. Un client — Zed, le bouton
Golem de Pleromia Studio, Orca, ou n'importe quel programme qui sait parler
JSON-RPC sur l'entrée standard — conduit la boucle au lieu d'un humain.
C'est ce que Hermès Agent n'a pas : un harnais que d'autres programmes
peuvent conduire.

    client                          golem serve
    ─────────────────────────────   ──────────────────────────────────────────
    initialize                      agentCapabilities, authMethods
    session/new {cwd}               {sessionId}
    session/prompt {sessionId}      session/update (fragments, outils),
                                    puis {stopReason: "end_turn"}
    session/cancel {sessionId}      {stopReason: "cancelled"}

Deux règles, ici comme partout :

* **stdout est le canal du client.** Rien d'autre n'y passe ; les diags
  parlent à stderr.
* **le client voit du langage courant.** Chaque ligne du journal devient une
  carte d'écran (`ui.analyser_journal`), puis une mise à jour du protocole.
  Le texte vérifié ou l'avis de refus devient `agent_message_chunk`.
  Le vocabulaire interne reste hors de l'écran grâce à `lexique.py`.

Une demande de confirmation reste en suspens jusqu'à la réponse du client.
Une annulation interrompt aussi une attente de permission. Un appel de modèle
déjà engagé peut toutefois devoir se terminer avant l'arrêt du tour.
"""

from __future__ import annotations

import json
import sys
import threading
from collections import deque
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from itertools import count
from pathlib import Path
from typing import Callable, Optional
from uuid import uuid4

from copie_exacte import Copie, commande_copie, decrire_texte
from noyau import StatutGolem
from runtime import AVIS_DOUBLON, Interruption, au_debut_ecriture, empreinte_demande

# La version du protocole parlée par `initialize`. Zed en attend 1.
PROTOCOL_VERSION = 1

# La nature d'un appel d'outil, du nom du vase à celle que le client affiche.
NATURES_OUTILS = {
    "lire": "read",
    "chercher": "search",
    "ecrire": "edit",
    "executer": "execute",
    "deleguer": "other",
}

# L'autorisation permanente est limitée à un outil dans cette session.
OPTIONS_GESTES = [
    {"optionId": "allow-once", "kind": "allow_once", "name": "Autoriser une fois"},
    {"optionId": "allow-always", "kind": "allow_always",
     "name": "Autoriser cet outil pour toute la session"},
    {"optionId": "reject-once", "kind": "reject_once", "name": "Refuser une fois"},
    {"optionId": "reject-always", "kind": "reject_always",
     "name": "Refuser cet outil pour toute la session"},
]

# Seuil de rappel uniquement. La question reste ouverte sur le même canal.
DELAIS_PERMISSION = 120

# Ce qu'un client peut demander à l'agent, dit franchement.
CAPACITES = {
    "loadSession": False,         # l'état du dossier ne contient pas le dialogue à rejouer
    "promptCapabilities": {
        "image": False,           # une image est nommée, pas encore lue
        "audio": False,
        "embeddedContext": True,  # un lien de ressource entre dans le prompt
    },
}

METHODES_INCONNUES = -32601
PARAMETRES_INVALIDES = -32602
SESSION_INCONNUE = -32002
JSON_ILISIBLE = -32700
INTERNE = -32003


class Annulation(Interruption):
    """Le client a interrompu le tour ou une confirmation en attente."""


@dataclass
class _Demande:
    texte: str
    annulation: threading.Event
    non_transmise: bool = False


@dataclass(eq=False)
class _Suivi:
    """Une demande du client peut comprendre plusieurs écritures, même déléguées."""
    empreinte: str = ""
    appel: Optional[str] = None
    cible: Optional[Path] = None
    incertain: bool = False
    en_attente: dict[str, str] = field(default_factory=dict)
    actions: deque[str] = field(default_factory=lambda: deque(maxlen=20))
    partiel: bool = False

    def noter(self, ligne: str) -> None:
        self.partiel |= len(self.actions) == self.actions.maxlen
        self.actions.append(ligne)

    def resultat(self, appel: str, reussi: bool, chemin: Optional[Path]) -> None:
        # Seul le nom connu au départ qualifie le résultat. Le titre et la
        # sortie brute peuvent inclure du contenu de fichier ou une commande.
        nom = self.en_attente.pop(appel, None)
        if nom is None:
            self.partiel = True
        elif nom != "ecrire":
            self.noter(_libelle_action(nom) + (" réussie." if reussi else " en échec."))
        elif not reussi or chemin is None:
            self.noter("Écriture non confirmée. Vérifie le fichier.")
        else:
            # Un nom peut contenir des retours à la ligne ou du balisage.
            cible = repr(str(chemin)).replace("`", r"\u0060")
            if self.empreinte.startswith("copie:"):
                self.noter(f"Contenu vérifié dans `{cible}` après la copie.")
            else:
                self.noter(f"Écriture signalée dans `{cible}`. Contenu non relu.")

    def bilan(self, annule: bool) -> str:
        lignes = ["Dernière demande terminée dans cette conversation (hors demandes en cours)."]
        if annule:
            lignes.append("Demande annulée. Des actions ont pu aboutir.")
        if self.partiel or self.en_attente or self.appel:
            lignes.append("Bilan partiel. Certains résultats manquent.")
        if self.actions:
            lignes.extend("- " + action for action in self.actions)
            lignes.append("Vérifie les fichiers pour connaître leur état actuel.")
        else:
            lignes.append("Aucun résultat d’outil enregistré pour cette demande.")
        return "\n".join(lignes)


def _libelle_action(nom: str) -> str:
    from ui import etiquette_outil
    return etiquette_outil(nom).capitalize() if nom in NATURES_OUTILS else "Action"


def _commande_actions(blocs: list) -> Optional[bool]:
    """None pour le dialogue ordinaire. Une commande mal formée reste locale."""
    if not isinstance(blocs, list):
        return None
    for bloc in blocs:
        if not isinstance(bloc, dict) or bloc.get("type") != "text":
            continue
        texte = bloc.get("text")
        if isinstance(texte, str) and texte.lstrip().startswith("/"):
            debut = texte.split(None, 1)
            if debut[0].lower() == "/actions":
                return len(blocs) == 1 and len(debut) == 1
    return None


def _empreinte_copie(copie: Copie) -> str:
    # La commande est distincte du texte libre. Les blancs finaux comptent.
    return "copie:" + empreinte_demande(f"{copie.chemin}\n{copie.contenu}")


class Session:
    """Une conversation : sa boucle, son état, ce qu'elle a déjà dit."""

    def __init__(self, identifiant: str, boucle, chemin_etat: Path, etat=None):
        self.identifiant = identifiant
        self.boucle = boucle
        self.chemin_etat = chemin_etat
        self.racine = chemin_etat.parent.resolve()
        self.tour = threading.local()
        self.annulation = threading.Event()
        self.verrou = threading.Lock()
        # Le signal et les engagements sont ordonnés sous le même verrou bref.
        # Annuler ne doit jamais attendre le retour du système de fichiers.
        self._etat = etat if etat is not None else threading.Lock()
        self.engages: set[_Suivi] = set()
        self.dernier_bilan: Optional[str] = None
        self.suspendues: set[str] = set()
        self.actifs: dict[int, _Demande] = {}
        self.recus: deque[tuple[int, str]] = deque()
        self.taille = 0
        self.ecarte = 0
        self.auto = set()
        self.non = set()
        self.copies: dict[Path, Copie] = {}
        # Une ancienne demande libre peut encore attendre le vote sur ce fichier.
        self.protegees: dict[Path, int] = {}

    def recevoir_copie(self, parametres: dict) -> Optional[Copie]:
        """Retirer l'ancienne demande dès réception, avant de démarrer le fil."""
        copie = commande_copie(parametres.get("prompt") or [], self.boucle.seuil_debordement)
        if copie is None or not copie.chemin:
            return copie
        with self.verrou:
            if copie.contenu is not None:
                empreinte = _empreinte_copie(copie)
                with self._etat:
                    if empreinte in self.suspendues:
                        return Copie(erreur=AVIS_DOUBLON)
            cible = self.racine / copie.chemin
            ancienne = self.copies.pop(cible, None)
            if ancienne is not None:
                ancienne.reveil.set()
            if copie.contenu is not None:
                self.copies[cible] = copie
            elif not copie.erreur and ancienne is None:
                return Copie(erreur="Aucune copie en attente pour ce fichier. Vérifie son contenu.")
            if ancienne is not None and self.actifs:
                self.protegees[cible] = max(self.actifs)
            if ancienne is not None and copie.erreur:
                return Copie(erreur="La copie précédente a été retirée. " + copie.erreur)
        return copie

    def finir_copie(self, copie: Copie) -> None:
        """Sous verrou. Aucun texte ne subsiste quand le geste est terminé."""
        cible = self.racine / copie.chemin
        if self.copies.get(cible) is copie:
            del self.copies[cible]
            if self.actifs:
                self.protegees[cible] = max(self.actifs)

    def verifier_copie(self, copie: Copie) -> None:
        """Sous le verrou de session, même un ordre identique en remplace un autre."""
        if self.copies.get(self.racine / copie.chemin) is not copie:
            raise Annulation()

    @property
    def repond(self) -> bool:
        return bool(self.actifs or self.copies)

    def entrer(self, rang: int, texte: str) -> bool:
        """Retenir les consignes qui se chevauchent dès réception, même sans réponse."""
        with self.verrou:
            if rang in self.actifs:
                return True
            # Un renvoi suspendu ne doit pas non plus entrer dans le réexamen
            # d'une autre demande qui attend encore une confirmation.
            with self._etat:
                verifier = bool(self.suspendues)
            if verifier:
                try:
                    empreinte = empreinte_demande(texte)
                except UnicodeEncodeError:
                    empreinte = ""  # Laisser le traitement habituel signaler l'erreur.
                with self._etat:
                    if empreinte in self.suspendues:
                        return False
            if self.actifs:
                self.recus.append((rang, texte))
                self.taille += len(texte)
                while self.taille > self.boucle.seuil_debordement and self.recus:
                    ancien, morceau = self.recus.popleft()
                    self.taille -= len(morceau)
                    self.ecarte = max(self.ecarte, ancien)
            self.actifs[rang] = _Demande(texte, self.annulation)
            return True

    def precedentes(self, rang: int) -> Callable[[], dict[int, str]]:
        """Relire les refus et les annulations au moment de composer le dialogue."""
        with self.verrou:
            demandes = [(n, d) for n, d in self.actifs.items() if n < rang]

        # L'ordre est figé. Aucun verrou de session sous celui du dialogue.
        def lire():
            return {n: d.texte for n, d in demandes if not d.non_transmise and not d.annulation.is_set()}

        return lire

    def sortir(self, rang: int, *, non_transmis: bool = False) -> None:
        with self.verrou:
            demande = self.actifs.pop(rang)
            if non_transmis:
                demande.non_transmise = True
                # Une écriture antérieure ne doit pas transmettre à son tour
                # un message refusé lors du contrôle avant le premier envoi.
                self.ecarte = max(self.ecarte, rang)
            if not self.actifs:
                self.protegees.clear()
                self.recus.clear()
                self.taille = self.ecarte = 0
            elif self.protegees:
                premier = min(self.actifs)
                self.protegees = {p: n for p, n in self.protegees.items() if n >= premier}

    def verifier_annulation(self):
        if getattr(self.tour, "annulation", self.annulation).is_set():
            raise Annulation()


@dataclass
class Permission:
    session: Session
    reponse: threading.Event = field(default_factory=threading.Event)
    choix: Optional[str] = None


def decrire_geste(session, nom, args, appel):
    """Montrer la cible effective sans recopier le fichier ou le contexte privé."""
    geste = {"toolCallId": appel, "status": "pending", "title": nom,
             "kind": NATURES_OUTILS.get(nom, "other")}
    if nom in ("ecrire", "executer"):
        chemin = args.get("chemin") if nom == "ecrire" else args.get("workdir", "")
        cible = str((session.racine / chemin).resolve())
        geste["locations"] = [{"path": cible}]
        if nom == "ecrire":
            if getattr(session.tour, "copie", None) is not None:
                numero = appel.rsplit(":", 1)[-1]
                recu = decrire_texte(args["contenu"])
                geste["title"] = (f"Copie exacte n°{numero} dans {cible}. "
                                  f"{recu}. Refuse pour annuler.")
            else:
                geste["title"] = f"Écrire dans {cible}"
            geste["rawInput"] = {"chemin": cible}
        else:
            commande = args.get("commande")
            geste["title"] = f"Exécuter dans {cible} · {commande}"
            geste["rawInput"] = {"workdir": cible, "commande": commande}
    elif nom == "deleguer":
        geste["title"] = f"Confier la tâche « {args.get('tache', '')} »"
    # Anciennes interfaces de Golem. Les choix ACP sont dans params.options.
    geste["options"] = [{"id": o["optionId"], "name": o["name"]} for o in OPTIONS_GESTES]
    return geste


class ServeurACP:
    """Reçoit du JSON-RPC, conduit la boucle, rend des mises à jour.

    `construire` est fournie par `golem.py` : elle reçoit le dossier d'une
    session et rend une `BoucleAgent` montée (modèle, vases, capteur, seuil).
    Le serveur ne connaît ni les fournisseurs ni la kabbale ; il connaît le
    protocole.
    """

    def __init__(
        self,
        construire: Callable[[Path], "object"],
        diagnostic: Optional[Callable[[str], None]] = None,
    ):
        self._construire = construire
        self._diagnostic = diagnostic or (lambda texte: None)
        self.sessions: dict[str, Session] = {}
        self._etat = threading.Lock()
        self._ferme = False
        self._verrou = threading.Lock()
        self._canal = sys.stdout
        self._attente: dict[int, Permission] = {}
        self._compteur: int = 0
        self._ordre = count(1)

    # ── Le protocole, une requête à la fois ────────────────────────────

    def traite(self, message: dict, *, annulation=None, rang=None, copie=None) -> Optional[dict]:
        """Une entrée du client : la réponse, ou None pour une notification."""
        methode = message.get("method")
        identifiant = message.get("id")
        parametres = message.get("params") or {}
        if methode is None:
            self._resoudre(message)
            return None    # la réponse à notre requête
        try:
            if methode == "initialize":
                resultat = self._initialize(parametres)
            elif methode == "authenticate":
                resultat = {}
            elif methode == "session/new":
                resultat = self._nouvelle_session(parametres)
            elif methode == "session/load":
                return self._erreur(
                    METHODES_INCONNUES,
                    "Impossible de rouvrir cette conversation. Ouvre une nouvelle "
                    "conversation et rappelle les consignes utiles.", identifiant)
            elif methode == "session/prompt":
                cible = self._identifiant_session(parametres)
                if not cible:
                    return self._erreur(PARAMETRES_INVALIDES,
                                        "Identifiant de conversation manquant ou invalide.",
                                        identifiant)
                session = self.sessions.get(cible)
                if session is None:
                    return self._erreur(
                        SESSION_INCONNUE,
                        "Cette conversation est indisponible sur cette connexion. "
                        "Vérifie le résultat des actions précédentes avant de recommencer.",
                        identifiant, {"sessionId": cible})
                actions = _commande_actions(parametres.get("prompt") or [])
                if actions is not None:
                    with self._etat:
                        bilan = session.dernier_bilan or "Aucune demande terminée dans cette conversation."
                    self._message(session, bilan if actions else
                                  "Envoie /actions seule, sans argument ni pièce jointe.")
                    resultat = {"stopReason": "end_turn" if actions else "refusal", "tours": 0}
                else:
                    if rang is None:
                        copie = session.recevoir_copie(parametres)
                    with self._suivre(session, annulation or session.annulation) as signal:
                        if copie is not None:
                            resultat = self._copier(session, copie, signal)
                        else:
                            resultat = self._prompt(session, parametres, signal, rang)
            elif methode == "session/cancel":
                self._annuler(parametres)
                return None
            else:
                return self._erreur(
                    METHODES_INCONNUES, f"méthode inconnue : {methode}", identifiant)
        except Annulation:
            return self._reponse(identifiant, {"stopReason": "cancelled"})
        except Exception as exc:                       # une panne est un fait
            return self._erreur(INTERNE, str(exc), identifiant)
        return self._reponse(identifiant, resultat)

    def _initialize(self, parametres: dict) -> dict:
        return {
            "protocolVersion": PROTOCOL_VERSION,
            "agentCapabilities": CAPACITES,
            "authMethods": [{
                "id": "golem",
                "name": "Golem",
                "description": "Le modèle de l'installation (config.json, .env).",
            }],
            "agentInfo": {"name": "Golem", "title": "Golem, agent autonome"},
        }

    @staticmethod
    def _identifiant_session(parametres: object) -> str:
        valeur = parametres.get("sessionId") if isinstance(parametres, dict) else None
        return valeur if isinstance(valeur, str) else ""

    def _nouvelle_session(self, parametres: dict) -> dict:
        dossier = Path(parametres.get("cwd") or ".").expanduser()
        # Un client qui se reconnecte peut encore détenir l'identifiant précédent.
        session = Session(uuid4().hex,
                          self._construire(dossier), dossier / "etat.json", self._etat)
        # Brancher une seule fois, même si plusieurs demandes se chevauchent.
        session.boucle.brancher(
            journal=self._ecoute_journal(session),
            # Laisser le transport lire son flux, sans publier un texte avant le verdict.
            sur_delta=lambda _fragment: session.verifier_annulation(),
            sur_permission=self._ecoute_permission(session),
            garde_ecriture=lambda args, messages, debut: self._avant_ecriture(
                session, args, messages, debut),
        )
        self.sessions[session.identifiant] = session
        self._diagnostic(f"[client] session ouverte : {session.identifiant} "
                        f"({dossier})")
        return {"sessionId": session.identifiant}

    @contextmanager
    def _suivre(self, session: Session, signal: threading.Event):
        suivi = session.tour.suivi = _Suivi()
        annule = False
        try:
            yield signal
        except Annulation:
            annule = True
        except Exception:
            suivi.partiel = True
            raise
        finally:
            session.tour.ecriture = None
            del session.tour.suivi
            with self._etat:
                session.engages.discard(suivi)
                annule = annule or signal.is_set()
                if not self._ferme:
                    session.dernier_bilan = suivi.bilan(annule)
                # La boucle ordinaire traite déjà les pertes de retour hors annulation.
                copie_incertaine = suivi.incertain and suivi.empreinte.startswith("copie:")
                if suivi.empreinte and (annule or copie_incertaine):
                    session.suspendues.add(suivi.empreinte)
        if annule:
            if suivi.empreinte:
                avis = "Tour annulé. Une écriture était déjà engagée."
                if suivi.incertain or suivi.appel:
                    avis += " Son résultat n’a pas pu être confirmé."
                self._message(session, avis + " Vérifie le fichier avant de poursuivre.")
            raise Annulation()

    def _message(self, session: Session, texte: str) -> None:
        self.notifier(session.identifiant, {
            "sessionUpdate": "agent_message_chunk",
            "content": {"type": "text", "text": texte},
        })

    def _copier(self, session: Session, copie: Copie, annulation) -> dict:
        """Une commande explicite ne passe ni dans le fil du modèle, ni dans ses relances."""
        def repondre(texte, raison="refusal"):
            session.verifier_annulation()
            self._message(session, texte)
            return {"stopReason": raison, "tours": 0}

        session.tour.annulation = annulation or session.annulation
        if copie.erreur:
            return repondre(copie.erreur)
        if copie.contenu is None:
            return repondre(f"Copie retirée pour {copie.chemin}.", "end_turn")

        session.tour.copie = copie
        try:
            session.verifier_annulation()
            boucle = session.boucle
            agent = boucle.harnais.golem
            with session.verrou:
                session.verifier_copie(copie)
                if agent.statut == StatutGolem.FORME:
                    agent.activer()
            try:
                cible = copie.cible(session.racine)
            except (OSError, ValueError, RuntimeError):
                return repondre("Choisis un fichier du dossier de la session sans lien symbolique.")
            args = {"chemin": copie.chemin, "contenu": copie.contenu}
            if ("ecrire" not in boucle.outils.noms() or not agent.peut("ecrire")
                    or agent.statut != StatutGolem.VIVANT or boucle._refuse("ecrire", args)):
                return repondre("Copie refusée.")
            with self._avant_ecriture(session, args, [], 0) as motif:
                if motif is not None:
                    return repondre(motif)
                try:
                    boucle.outils.appeler("ecrire", args)
                    attendu = copie.contenu.encode("utf-8")
                    with cible.open("rb") as fichier:
                        conforme = fichier.read(len(attendu) + 1) == attendu
                except Annulation:
                    raise
                except Exception:
                    conforme = False
            self._etat_outil(session, {
                "sessionUpdate": "tool_call", "toolCallId": session.tour.appel,
                "kind": "edit", "status": "completed" if conforme else "failed",
                "title": f"Copie exacte dans {copie.chemin}",
            })
            if not conforme:
                return repondre("Copie non vérifiée. Vérifie le fichier avant de poursuivre.")
            return repondre(f"Copie vérifiée dans {copie.chemin}. "
                            f"{decrire_texte(copie.contenu)}.", "end_turn")
        finally:
            session.tour.copie = None
            session.tour.ecriture = None
            with session.verrou:
                session.finir_copie(copie)

    def _prompt(self, session: Session, parametres: dict, annulation=None, rang=None) -> dict:
        texte = texte_du_prompt(parametres)
        if not texte:
            return {"stopReason": "end_turn"}
        if rang is None:
            rang = next(self._ordre)
        session.tour.annulation = annulation or session.annulation
        if not session.entrer(rang, texte):
            session.verifier_annulation()
            self._message(session, AVIS_DOUBLON)
            return {"stopReason": "refusal", "tours": 0}
        session.tour.rang = rang
        session.tour.appels = {}
        non_transmis = False
        try:
            session.verifier_annulation()
            rapport = session.boucle.tourner(
                texte, conserver_demande=True, rang_demande=rang,
                precedentes=session.precedentes(rang))
        except Annulation:
            raise
        except Exception:
            session.verifier_annulation()
            session.boucle.conserver_sans_reponse(rang, texte)
            raise
        else:
            # Un refus avant tout appel ne doit pas introduire une tâche non envoyée.
            non_transmis = not rapport.tours and not rapport.termine
            if rapport.tours and not rapport.termine and not session.tour.annulation.is_set():
                session.boucle.conserver_sans_reponse(rang, texte)
        finally:
            session.sortir(rang, non_transmis=non_transmis)
        self._persister(session)
        session.verifier_annulation()
        message = rapport.reponse if rapport.termine else rapport.avis
        if rapport.demande_manquante:
            avis = ("Historique incomplet. Une demande n’a pas été envoyée au modèle. "
                    "Rappelle en bref les décisions utiles avant toute action.")
            message = avis + ("\n\n" + message if message else "")
        elif rapport.historique_incomplet:
            avis = ("Historique incomplet. Des échanges anciens ne tiennent plus dans le contexte. "
                    "Rappelle les consignes nécessaires avant toute action.")
            message = avis + ("\n\n" + message if message else "")
        if message:
            self._message(session, message)
        from lexique import niveau
        return {"stopReason": "end_turn" if rapport.termine else "refusal",
                "tours": rapport.tours,
                "maturation": niveau(rapport.ame),
                "lettre": rapport.lettre,
                "reparations": rapport.tikkuns}

    def _annuler(self, parametres: dict) -> None:
        session = self.sessions.get(self._identifiant_session(parametres))
        if session is None:
            return
        with self._etat:
            session.annulation.set()
            session.suspendues.update(s.empreinte for s in session.engages)
            session.annulation = threading.Event()
            for attente in self._attente.values():
                if attente.session is session:
                    attente.reponse.set()

    def _persister(self, session: Session) -> None:
        """L'état de la session vit dans son dossier, comme en ligne de commande."""
        try:
            from runtime import etat_du_harnais
            etat_du_harnais(session.boucle.harnais).sauvegarder(session.chemin_etat)
        except Exception as exc:
            self._diagnostic(f"[client] l'état n'a pas été persisté : {exc}")

    # ── Les notifications d’outils ──────────────────────────────────────

    def _etat_outil(self, session: Session, carte: dict) -> None:
        suivi = session.tour.suivi
        chemin = None
        if carte["toolCallId"] == suivi.appel:
            # Même si le tour est arrêté, rendre le résultat du geste déjà engagé.
            # Le résumé est abrégé et un accord de session n'a pas de nouvelle
            # question. Rattacher le chemin vérifié au départ de ce seul appel.
            cible = suivi.cible
            if (carte["kind"] == "edit" and carte["status"] == "completed"
                    and cible is not None and session.racine in cible.parents):
                carte["locations"] = [{"path": str(cible)}]
                chemin = cible.relative_to(session.racine)
            suivi.incertain |= carte["status"] == "failed"
            suivi.appel = None
            suivi.cible = None
        else:
            session.verifier_annulation()
        suivi.resultat(carte["toolCallId"], carte["status"] == "completed", chemin)
        self.notifier(session.identifiant, carte)
        session.verifier_annulation()

    def _ecoute_journal(self, session: Session):
        from ui import analyser_journal

        def ecouter(ligne: str) -> None:
            carte = analyser_journal(ligne)
            if carte is None or carte["type"] != "outil":
                session.verifier_annulation()
                return
            nom = carte.get("nom") or carte["vase"]
            # Un enfant peut appeler un autre outil avant de rendre son résultat.
            appel = session.tour.appels.pop(nom, session.tour.appel)
            mise: dict = {
                "sessionUpdate": "tool_call",
                "toolCallId": appel,
                "kind": NATURES_OUTILS.get(nom, "other"),
                "status": "failed" if carte.get("echec") else "completed",
                "title": carte["vase"],
                "rawOutput": carte["resultat"][:2000],
            }
            if nom == "chercher":
                # Certains clients n'affichent que le contenu textuel de la carte.
                extrait = "".join(c if c.isprintable() else "�" for c in mise["rawOutput"])
                mise["content"] = [{"type": "content", "content": {
                    "type": "text", "text": f"Extrait · {extrait}\n"}}]
            self._etat_outil(session, mise)
        return ecouter

    # ── L'accord du client avant un geste ────────

    def _ecoute_permission(self, session: Session):
        """Une question reste attachée au geste jusqu'au choix ou à l'annulation."""

        def demander(nom, args):
            with self._etat:
                session.verifier_annulation()
                self._compteur += 1
                identifiant = self._compteur
                appel = f"{session.identifiant}:{identifiant}"
                session.tour.appel = appel
                if getattr(session.tour, "copie", None) is None:
                    session.tour.appels[nom] = appel
                if nom in ("lire", "chercher"):
                    return "allow"
                if self._ferme:
                    raise Annulation()
                if nom in session.non:
                    return "refuse"
                automatique = nom in session.auto
                if automatique and nom != "ecrire":
                    return "allow"

            initial = deepcopy(args)
            try:
                geste = decrire_geste(session, nom, initial, appel)
            except (OSError, ValueError, TypeError, RuntimeError):
                return "refuse"
            if automatique:
                session.tour.ecriture = (initial, geste, "allow-once")
                return "allow"
            copie = getattr(session.tour, "copie", None)
            if copie is not None:
                with session.verrou:
                    session.verifier_copie(copie)
                attente = Permission(session, copie.reveil)
            else:
                attente = Permission(session)
            with self._etat:
                session.verifier_annulation()
                if self._ferme:
                    raise Annulation()
                self._attente[identifiant] = attente
            try:
                self._ecrire({"jsonrpc": "2.0", "id": identifiant,
                              "method": "session/request_permission",
                              "params": {"sessionId": session.identifiant,
                                         "toolCall": geste, "options": OPTIONS_GESTES}})
                if not attente.reponse.wait(DELAIS_PERMISSION):
                    self._diagnostic(f"[client] confirmation {identifiant} toujours "
                                     f"en attente après {DELAIS_PERMISSION} s")
                    attente.reponse.wait()
            finally:
                with self._etat:
                    self._attente.pop(identifiant, None)

            session.verifier_annulation()
            if copie is not None:
                with session.verrou:
                    session.verifier_copie(copie)
            choix = attente.choix
            if choix is None:
                raise Annulation()
            if choix in ("reject-once", "reject-always"):
                if choix == "reject-always":
                    with self._etat:
                        session.non.add(nom)
                        session.auto.discard(nom)
                return "refuse"

            # Un accord tardif ne peut valoir pour une autre opération.
            try:
                meme_cible = (args == initial and
                              decrire_geste(session, nom, args, appel) == geste)
            except (OSError, ValueError, TypeError, RuntimeError):
                meme_cible = False
            with self._etat:
                session.verifier_annulation()
                agent = session.boucle.harnais.golem
                if (choix not in ("allow-once", "allow-always") or not meme_cible
                        or nom in session.non or not agent.peut(nom)
                        or agent.statut != StatutGolem.VIVANT):
                    return "refuse"
                if nom == "ecrire":
                    session.tour.ecriture = (initial, geste, choix)
                elif choix == "allow-always":
                    session.auto.add(nom)
                return "allow"

        def suivre(nom, args):
            decision = demander(nom, args)
            suivi = session.tour.suivi
            if decision == "refuse":
                suivi.noter(_libelle_action(nom) + " refusée.")
            else:
                suivi.en_attente[session.tour.appel] = nom
            return decision

        return suivre

    @contextmanager
    def _avant_ecriture(self, session, args, messages, debut):
        """Ne pas transférer un accord à une autre décision ou à une autre cible."""
        initial, geste, choix = session.tour.ecriture
        copie = getattr(session.tour, "copie", None)
        motif = None
        ecarte = dernier = 0
        if copie is None:
            rang = session.tour.rang
            with session.verrou:
                session.verifier_annulation()
                ecarte = session.ecarte
                suite = [texte for n, texte in session.recus if n > rang]
                dernier = session.recus[-1][0] if session.recus else rang

            # Aucun verrou pendant le modèle. Une nouvelle consigne peut encore arriver.
            if ecarte > rang:
                motif = "Les consignes reçues ne peuvent pas être vérifiées ensemble."
            elif suite:
                motif = session.boucle.revoir_ecriture(initial, messages, debut, suite)

        # L'arrivée d'une consigne et l'appel effectif sont ordonnés par session.
        with session.verrou:
            if copie is not None:
                session.verifier_copie(copie)
            else:
                cible = Path(geste["rawInput"]["chemin"])
                if cible in session.copies or session.protegees.get(cible, 0) >= session.tour.rang:
                    motif = "Une copie exacte concerne déjà ce fichier. Vérifie son contenu."
                elif session.ecarte != ecarte or (session.recus and session.recus[-1][0] > dernier):
                    motif = "Les consignes ont encore changé pendant la vérification."
            try:
                if copie is not None:
                    copie.cible(session.racine)
                    if args != {"chemin": copie.chemin, "contenu": copie.contenu}:
                        motif = "La copie ne correspond plus à la demande."
                if (args != initial or
                        decrire_geste(session, "ecrire", args, session.tour.appel) != geste):
                    motif = "La cible ou le contenu a changé."
            except (OSError, ValueError, TypeError, RuntimeError):
                motif = "La cible ne peut plus être vérifiée."
            with self._etat:
                session.verifier_annulation()
                if self._ferme:
                    raise Annulation()
                agent = session.boucle.harnais.golem
                if ("ecrire" in session.non or not agent.peut("ecrire")
                        or agent.statut != StatutGolem.VIVANT):
                    motif = "L’autorisation n’est plus valable."
            if motif is None:
                suivi = session.tour.suivi
                empreinte = (_empreinte_copie(copie) if copie is not None else
                             empreinte_demande(session.actifs[session.tour.rang].texte))

                def engager(fichier, contenu):
                    with self._etat:
                        session.verifier_annulation()
                        if (self._ferme or "ecrire" in session.non or not agent.peut("ecrire")
                                or agent.statut != StatutGolem.VIVANT
                                or str(fichier) != geste["rawInput"]["chemin"]
                                or contenu != initial["contenu"]):
                            raise Annulation()
                        suivi.empreinte = empreinte
                        suivi.appel = session.tour.appel
                        suivi.cible = fichier
                        session.engages.add(suivi)
                        if choix == "allow-always":
                            session.auto.add("ecrire")
                        if copie is not None:
                            session.finir_copie(copie)

                with au_debut_ecriture(engager):
                    yield None
                return
        yield motif

    def _resoudre(self, message):
        """Seule la première réponse reconnue d'une demande ouverte fait foi."""
        identifiant = message.get("id")
        if (type(identifiant) is not int or message.get("jsonrpc") != "2.0"
                or "method" in message or "params" in message):
            return
        resultat = message.get("result")
        issue = resultat.get("outcome") if isinstance(resultat, dict) else None
        statut = issue.get("outcome") if isinstance(issue, dict) else None
        if "error" in message or statut == "cancelled":
            choix = None  # Interruption du tour, sans autorisation mémorisée.
        elif statut == "selected" and isinstance(issue, dict):
            choix = issue.get("optionId")
            if choix not in [o["optionId"] for o in OPTIONS_GESTES]:
                return
        else:
            return

        with self._etat:
            attente = self._attente.get(identifiant)
            if attente is not None and not attente.reponse.is_set():
                attente.choix = choix
                attente.reponse.set()

    def _fermer(self):
        """À la perte du canal, aucun geste ne doit attendre un client disparu."""
        with self._etat:
            self._ferme = True
            for session in self.sessions.values():
                session.dernier_bilan = None
            for attente in self._attente.values():
                attente.reponse.set()

    # ── Le canal ──────────────────────────────────────────────────────

    def notifier(self, identifiant: str, mise_a_jour: dict) -> None:
        """Une mise à jour, vers le client, sans attendre de réponse."""
        self._ecrire({"jsonrpc": "2.0", "method": "session/update",
                      "params": {"sessionId": identifiant,
                                 "update": mise_a_jour}})

    def _ecrire(self, message: dict) -> None:
        with self._verrou:
            self._canal.write(json.dumps(message, ensure_ascii=False) + "\n")
            self._canal.flush()

    def ecouter(self, entree=None, sortie=None) -> int:
        """Boucle d'entrée/sortie : lire, traiter, écrire. Un Ctrl-D suffit.

        Une demande de course part dans un fil : pendant qu'elle tourne, le
        client peut envoyer `session/cancel`, y compris pendant une confirmation.
        """
        entree = entree if entree is not None else sys.stdin
        sortie = sortie if sortie is not None else sys.stdout
        fils: list[threading.Thread] = []

        self._canal = sortie

        def lancer(message, annulation=None, rang=None, copie=None):
            reponse = self.traite(message, annulation=annulation, rang=rang, copie=copie)
            if reponse is not None:
                self._ecrire(reponse)

        try:
            for ligne in entree:
                if not ligne.strip():
                    continue
                try:
                    message = json.loads(ligne)
                except json.JSONDecodeError:
                    message = None
                if not isinstance(message, dict):
                    self._ecrire(self._erreur(JSON_ILISIBLE, "ligne illisible", None))
                    continue
                if message.get("method") == "session/prompt":
                    # Capturer l'annulation avant de lancer le fil. Le client
                    # peut annuler dès la ligne suivante, avant son démarrage.
                    params = message.get("params")
                    session = self.sessions.get(self._identifiant_session(params))
                    # Une consultation locale n'entre pas dans les consignes
                    # qu'une autre demande relira au retour d'un vote.
                    if session and _commande_actions(params.get("prompt") or []) is not None:
                        lancer(message)
                        continue
                    signal = session.annulation if session else None
                    # Numéroter avant de démarrer les fils, sans se fier aux id du client.
                    rang = next(self._ordre)
                    copie = None
                    if session and isinstance(params, dict):
                        try:
                            copie = session.recevoir_copie(params)
                            texte = "" if copie else texte_du_prompt(params)
                        except (AttributeError, TypeError):
                            texte = ""  # Le traitement normal rendra l'erreur au client.
                        if texte:
                            session.entrer(rang, texte)
                    fil = threading.Thread(target=lancer, args=(message, signal, rang, copie),
                                           daemon=True)
                    fils.append(fil)
                    fil.start()
                else:
                    lancer(message)
        finally:
            self._fermer()
            for fil in fils:
                fil.join(timeout=60)
        self._diagnostic("[client] le client a fermé le canal : fin.")
        return 0

    # ── Les réponses ──────────────────────────────────────────────────

    @staticmethod
    def _reponse(identifiant, resultat) -> dict:
        return {"jsonrpc": "2.0", "id": identifiant, "result": resultat}

    @staticmethod
    def _erreur(code: int, message: str, identifiant, donnees: Optional[dict] = None) -> dict:
        erreur: dict = {"code": code, "message": message}
        if donnees is not None:
            erreur["data"] = donnees
        return {"jsonrpc": "2.0", "id": identifiant, "error": erreur}


def texte_du_prompt(parametres: dict) -> str:
    """Le texte d'un prompt, blocs de contenu joints.

    Un `resource_link` entre comme son adresse nommée ; une image est annoncée
    (la lire attend la V3). Rien ne se perd en silence.
    """
    morceaux = []
    for bloc in parametres.get("prompt") or []:
        nature = bloc.get("type")
        if nature == "text":
            morceaux.append(bloc.get("text", ""))
        elif nature == "resource_link":
            uri = bloc.get("uri", "")
            morceaux.append(f"[{bloc.get('name') or uri} : {uri}]")
        elif nature == "image":
            morceaux.append("[image reçue, pas encore lue]")
    return "\n\n".join(morceau for morceau in morceaux if morceau).strip()


def servir(construire, diagnostic=None) -> int:
    """Ouvrir le harnais à un client, sur l'entrée et la sortie standard."""
    return ServeurACP(construire, diagnostic=diagnostic).ecouter()
