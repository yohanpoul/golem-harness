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

import actions
import extraits
from copie_exacte import Copie, commande_copie
from noyau import StatutGolem

# La version du protocole parlée par `initialize`. Zed en attend 1.
PROTOCOL_VERSION = 1

# La nature d'un appel d'outil, du nom du vase à celle que le client affiche.
NATURES_OUTILS = {
    "lire": "read",
    "chercher": "read",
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
    "loadSession": True,          # une session reprend l'état de son dossier
    "promptCapabilities": {
        "image": False,           # une image est nommée, pas encore lue
        "audio": False,
        "embeddedContext": True,  # un lien de ressource entre dans le prompt
    },
}

METHODES_INCONNUES = -32601
JSON_ILISIBLE = -32700
INTERNE = -32003


class Annulation(Exception):
    """Le client a interrompu le tour ou une confirmation en attente."""


class Session:
    """Une conversation : sa boucle, son état, ce qu'elle a déjà dit."""

    def __init__(self, identifiant: str, boucle, chemin_etat: Path):
        self.identifiant = identifiant
        self.boucle = boucle
        self.chemin_etat = chemin_etat
        self.racine = chemin_etat.parent.resolve()
        self.tour = threading.local()
        self.dernier_bilan: Optional[actions.Bilan] = None
        self.annulation = threading.Event()
        self.verrou = threading.Lock()
        self.actifs: dict[int, tuple[str, threading.Event]] = {}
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

    def entrer(self, rang: int, texte: str) -> None:
        """Retenir les consignes qui se chevauchent dès réception, même sans réponse."""
        with self.verrou:
            if rang in self.actifs:
                return
            if self.actifs:
                self.recus.append((rang, texte))
                self.taille += len(texte)
                while self.taille > self.boucle.seuil_debordement and self.recus:
                    ancien, morceau = self.recus.popleft()
                    self.taille -= len(morceau)
                    self.ecarte = max(self.ecarte, ancien)
            self.actifs[rang] = (texte, self.annulation)

    def precedentes(self, rang: int) -> dict[int, str]:
        """Inclure les demandes reçues avant le démarrage de leur fil."""
        with self.verrou:
            return {n: texte for n, (texte, signal) in self.actifs.items()
                    if n < rang and not signal.is_set()}

    def sortir(self, rang: int) -> None:
        with self.verrou:
            self.actifs.pop(rang)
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
                geste["title"] = f"Copie exacte n°{numero} dans {cible} (refuse pour annuler)"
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
            elif methode == "session/prompt":
                session = self.sessions.get(parametres.get("sessionId") or "")
                commande = actions.commande(parametres.get("prompt") or [])
                if session is None:
                    resultat = self._prompt(parametres, annulation, rang)
                elif commande is not None:
                    with self._etat:
                        bilan = session.dernier_bilan
                    texte, raison = actions.consulter(commande, bilan)
                    self.notifier(session.identifiant, {
                        "sessionUpdate": "agent_message_chunk",
                        "content": {"type": "text", "text": texte},
                    })
                    resultat = {"stopReason": raison, "tours": 0}
                else:
                    if rang is None:
                        copie = session.recevoir_copie(parametres)
                    with self._suivre(session):
                        if copie is not None:
                            resultat = self._copier(session, copie, annulation)
                        else:
                            resultat = self._prompt(parametres, annulation, rang)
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

    def _nouvelle_session(self, parametres: dict) -> dict:
        dossier = Path(parametres.get("cwd") or ".").expanduser()
        session = Session(f"session-{len(self.sessions) + 1}",
                          self._construire(dossier), dossier / "etat.json")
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
    def _suivre(self, session: Session):
        """Publier les recherches à la fin de la demande, dans sa seule conversation."""
        recherches: deque[actions.Recherche] = deque(maxlen=20)
        session.tour.recherches = recherches
        session.tour.partiel = False
        try:
            with actions.demande():
                yield
        finally:
            del session.tour.recherches
            lignes = ["Recherches de la dernière demande terminée dans cette conversation."]
            if session.tour.partiel:
                lignes.append("Bilan partiel. Seules les 20 dernières recherches sont indiquées.")
            if recherches:
                lignes.extend(f"- Recherche `{r.reference}`." for r in recherches)
                lignes.append("La référence indique les arguments reçus, même en cas d’échec.")
            else:
                lignes.append("Aucune recherche vérifiable pour cette demande.")
            with self._etat:
                if not self._ferme:
                    session.dernier_bilan = actions.Bilan("\n".join(lignes), tuple(recherches))

    def _copier(self, session: Session, copie: Copie, annulation) -> dict:
        """Une commande explicite ne passe ni dans le fil du modèle, ni dans ses relances."""
        def repondre(texte, raison="refusal"):
            self.notifier(session.identifiant, {
                "sessionUpdate": "agent_message_chunk",
                "content": {"type": "text", "text": texte},
            })
            return {"stopReason": raison, "tours": 0}

        if copie.erreur:
            return repondre(copie.erreur)
        if copie.contenu is None:
            return repondre(f"Copie retirée pour {copie.chemin}.", "end_turn")

        session.tour.annulation = annulation or session.annulation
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
                except Exception:
                    conforme = False
            self.notifier(session.identifiant, {
                "sessionUpdate": "tool_call", "toolCallId": session.tour.appel,
                "kind": "edit", "status": "completed" if conforme else "failed",
                "title": f"Copie exacte dans {copie.chemin}",
            })
            if not conforme:
                return repondre("Copie non vérifiée. Vérifie le fichier avant de réessayer.")
            return repondre(f"Copie vérifiée dans {copie.chemin}.", "end_turn")
        finally:
            session.tour.copie = None
            session.tour.ecriture = None
            with session.verrou:
                session.finir_copie(copie)

    def _prompt(self, parametres: dict, annulation=None, rang=None) -> dict:
        identifiant = parametres.get("sessionId")
        session = self.sessions.get(identifiant or "")
        if session is None:
            return {"stopReason": "end_turn", "error": f"session inconnue : {identifiant}"}
        commande = extraits.commande_acp(parametres.get("prompt") or [])
        if commande is not None:
            signal = session.tour.annulation = annulation or session.annulation
            session.verifier_annulation()
            rapport = session.boucle.tourner(commande, demande_extraits=True, arret_extraits=signal)
            session.verifier_annulation()
            self.notifier(session.identifiant, {
                "sessionUpdate": "agent_message_chunk",
                "content": {"type": "text", "text": rapport.reponse if rapport.termine else rapport.avis},
            })
            return {"stopReason": "end_turn" if rapport.termine else "refusal", "tours": rapport.tours}
        texte = texte_du_prompt(parametres)
        if not texte:
            return {"stopReason": "end_turn"}
        if rang is None:
            rang = next(self._ordre)
        session.entrer(rang, texte)
        session.tour.annulation = annulation or session.annulation
        session.tour.rang = rang
        try:
            session.verifier_annulation()
            rapport = session.boucle.tourner(
                texte, conserver_demande=True, rang_demande=rang,
                precedentes=session.precedentes(rang))
        except Annulation:
            raise
        except Exception:
            if not session.tour.annulation.is_set():
                session.boucle.conserver_sans_reponse(rang, texte)
            raise
        else:
            # Un refus avant tout appel ne doit pas introduire une tâche non envoyée.
            if rapport.tours and not rapport.termine and not session.tour.annulation.is_set():
                session.boucle.conserver_sans_reponse(rang, texte)
        finally:
            session.sortir(rang)
        self._persister(session)
        message = rapport.reponse if rapport.termine else rapport.avis
        if rapport.historique_incomplet:
            avis = ("Historique incomplet. Des échanges anciens ne tiennent plus dans le contexte. "
                    "Rappelle les consignes nécessaires avant toute action.")
            message = avis + ("\n\n" + message if message else "")
        if message:
            self.notifier(session.identifiant, {
                "sessionUpdate": "agent_message_chunk",
                "content": {"type": "text", "text": message},
            })
        from lexique import niveau
        return {"stopReason": "end_turn" if rapport.termine else "refusal",
                "tours": rapport.tours,
                "maturation": niveau(rapport.ame),
                "lettre": rapport.lettre,
                "reparations": rapport.tikkuns}

    def _annuler(self, parametres: dict) -> None:
        session = self.sessions.get(parametres.get("sessionId") or "")
        if session is None:
            return
        with self._etat:
            session.annulation.set()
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

    def _ecoute_journal(self, session: Session):
        from ui import analyser_journal

        def ecouter(ligne: str) -> None:
            session.verifier_annulation()
            carte = analyser_journal(ligne)
            if carte is None:
                return
            if carte["type"] == "outil":
                if carte.get("nom") == "chercher":
                    recherche = actions.terminer(session.tour.appel)
                    if recherche is not None:
                        recentes = session.tour.recherches
                        session.tour.partiel |= len(recentes) == recentes.maxlen
                        recentes.append(recherche)
                self.notifier(session.identifiant, {
                    "sessionUpdate": "tool_call",
                    "toolCallId": session.tour.appel,
                    "kind": NATURES_OUTILS.get(
                        carte.get("nom") or carte["vase"], "other"),
                    "status": "completed",
                    "title": carte["vase"],
                    "rawOutput": carte["resultat"][:2000],
                })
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
                if nom == "chercher":
                    actions.attendre(appel)
                if NATURES_OUTILS.get(nom) == "read":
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

        return demander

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
                motif = "Les consignes reçues sont trop longues pour être vérifiées."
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
                    if choix == "allow-always":
                        session.auto.add("ecrire")
                    if copie is not None:
                        # Réserver l'effet sous les deux verrous, avant tout appel à l'outil.
                        session.finir_copie(copie)
            if motif is None:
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
                    ident = params.get("sessionId") if isinstance(params, dict) else None
                    session = self.sessions.get(ident) if isinstance(ident, str) else None
                    # Intercepter aussi avant la mise en file et le traitement des copies.
                    if (session and isinstance(params, dict)
                            and actions.commande(params.get("prompt") or []) is not None):
                        lancer(message)
                        continue
                    signal = session.annulation if session else None
                    # Numéroter avant de démarrer les fils, sans se fier aux id du client.
                    rang = next(self._ordre)
                    copie = None
                    if session and isinstance(params, dict):
                        try:
                            copie = session.recevoir_copie(params)
                            isole = extraits.commande_acp(params.get("prompt") or []) is not None
                            texte = "" if copie or isole else texte_du_prompt(params)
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
    def _erreur(code: int, message: str, identifiant) -> dict:
        return {"jsonrpc": "2.0", "id": identifiant,
                "error": {"code": code, "message": message}}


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
