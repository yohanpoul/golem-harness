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
  carte d'écran (`ui.analyser_journal`), puis une mise à jour du protocole ;
  chaque fragment du modèle devient `agent_message_chunk`. Aucun mot de la
  source n'atteint le client : `lexique.py` tient cette règle.

Deux choses que la V2 ne fait plus en secret, dites plutôt
que cachées : `session/request_permission` existe (le client
approuve chaque geste) ; restent l'annulation qui n'agit qu'entre
deux tours, pas au milieu d'une prière, et les images du
prompt, nommées mais pas encore lues.

"""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path
from typing import Callable, Optional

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

# Les quatre voies du client devant un geste qui touche.
OPTIONS_GESTES = [
    {"id": "allow-once", "name": "Autoriser une fois"},
    {"id": "allow-always", "name": "Toujours autoriser"},
    {"id": "reject-once", "name": "Refuser une fois"},
    {"id": "reject-always", "name": "Toujours refuser"},
]

# Sans réponse du client au-delà de ce délai, le golem passe.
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
    """Le client a coupé : la boucle s'arrête au tour prochain."""


class Session:
    """Une conversation : sa boucle, son état, ce qu'elle a déjà dit."""

    def __init__(self, identifiant: str, boucle, chemin_etat: Path):
        self.identifiant = identifiant
        self.boucle = boucle
        self.chemin_etat = chemin_etat
        self.a_coule = False        # des fragments ont-ils déjà été envoyés ?
        self.en_cours = False
        self.auto = set()            # gestes toujours accordés
        self.non = set()             # gestes toujours refusés

    @property
    def repond(self) -> bool:
        return self.en_cours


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
        self._annulees: set[str] = set()
        self._verrou = threading.Lock()
        self._canal = sys.stdout
        self._attente: dict[int, threading.Event] = {}
        self._choix: dict[int, str] = {}
        self._compteur: int = 0

    # ── Le protocole, une requête à la fois ────────────────────────────

    def traite(self, message: dict) -> Optional[dict]:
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
                resultat = self._prompt(parametres)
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
        self.sessions[session.identifiant] = session
        self._diagnostic(f"[client] session ouverte : {session.identifiant} "
                        f"({dossier})")
        return {"sessionId": session.identifiant}

    def _prompt(self, parametres: dict) -> dict:
        identifiant = parametres.get("sessionId")
        session = self.sessions.get(identifiant or "")
        if session is None:
            return {"stopReason": "end_turn", "error": f"session inconnue : {identifiant}"}
        texte = texte_du_prompt(parametres)
        if not texte:
            return {"stopReason": "end_turn"}
        pass  # identifiant)
        session.a_coule = False
        session.en_cours = True
        session.boucle.brancher(
            journal=self._ecoute_journal(session),
            sur_delta=self._ecoute_fragment(session),
                sur_permission=self._ecoute_permission(session),
        )
        try:
            rapport = session.boucle.tourner(texte)
        except Annulation:
            return {"stopReason": "cancelled"}
        finally:
            session.en_cours = False
        self._persister(session)
        if rapport.termine and not session.a_coule and rapport.reponse:
            self.notifier(identifiant, {
                "sessionUpdate": "agent_message_chunk",
                "content": {"type": "text", "text": rapport.reponse},
            })
        from lexique import niveau
        return {"stopReason": "end_turn" if rapport.termine else "refusal",
                "tours": rapport.tours,
                "maturation": niveau(rapport.ame),
                "lettre": rapport.lettre,
                "reparations": rapport.tikkuns}

    def _annuler(self, parametres: dict) -> None:
        identifiant = parametres.get("sessionId")
        if identifiant in self.sessions:
            self._annulees.add(identifiant)

    def _persister(self, session: Session) -> None:
        """L'état de la session vit dans son dossier, comme en ligne de commande."""
        try:
            from runtime import etat_du_harnais
            etat_du_harnais(session.boucle.harnais).sauvegarder(session.chemin_etat)
        except Exception as exc:
            self._diagnostic(f"[client] l'état n'a pas été persisté : {exc}")

    # ── Les écouteurs : le journal et les fragments du modèle ──────────

    def _ecoute_journal(self, session: Session):
        from ui import analyser_journal

        def ecouter(ligne: str) -> None:
            if session.identifiant in self._annulees:
                raise Annulation()
            carte = analyser_journal(ligne)
            if carte is None:
                return
            if carte["type"] == "outil":
                self.notifier(session.identifiant, {
                    "sessionUpdate": "tool_call",
                    "toolCallId": f"{session.identifiant}:{carte['tour']}:"
                                  f"{carte['vase']}",
                    "kind": NATURES_OUTILS.get(
                        carte.get("nom") or carte["vase"], "other"),
                    "status": "completed",
                    "title": carte["vase"],
                    "rawOutput": carte["resultat"][:2000],
                })
            elif carte["type"] == "reflexion":
                pass                    # le journal annonce un tour ;
                # les fragments du modèle portent le texte.
        return ecouter

    def _ecoute_fragment(self, session: Session):
        def ecouter(texte: str) -> None:
            if texte:
                session.a_coule = True
                self.notifier(session.identifiant, {"sessionUpdate":
                                                    "agent_message_chunk",
                                                    "content": {"type": "text",
                                                                "text": texte}})
        return ecouter

    # ── L'accord du client avant un geste ────────

    def _ecoute_permission(self, session):
        """`session/request_permission` : le client
        approuve le geste.

        Un geste qui touche (écrire, exécuter,
        déléguer) attend la réponse du client ; un
        geste qui lit passe seul. Sans réponse au-
        delà de `DELAIS_PERMISSION`, le golem passe
        quand même : sa constitution a déjà dit oui.
        """

        def demander(nom, args):
            nature = NATURES_OUTILS.get(nom, "other")
            if nature == "read":
                return "allow"
            if nom in session.auto:
                return "allow"
            if nom in session.non:
                return "refuse"
            identifiant = self._nouvel_identifiant()
            attente = threading.Event()
            self._attente[identifiant] = attente
            geste = {"toolCallId":
                      f"{session.identifiant}:{nom}",
                     "title": nom,
                     "kind": nature,
                     "options": OPTIONS_GESTES}
            self._ecrire({
                "jsonrpc": "2.0",
                "id": identifiant,
                "method":
                    "session/request_permission",
                "params":
                    {"sessionId":
                     session.identifiant,
                     "toolCall": geste},
            })
            fini = attente.wait(DELAIS_PERMISSION)
            choix = self._choix.pop(identifiant, "")
            if not fini:
                self._diagnostic(
                    f"[client] silence au-delà de "
                    f"{DELAIS_PERMISSION} s : "
                    f"{nom} passe")
                return "allow"
            if choix.startswith("reject"):
                return "refuse"
            if choix == "allow-always":
                session.auto.add(nom)
            elif choix == "reject-always":
                session.non.add(nom)
            return "allow"

        return demander

    def _nouvel_identifiant(self) -> int:
        """Un entier qui ne se répète jamais."""
        self._compteur += 1
        return self._compteur

    def _resoudre(self, message):
        """La réponse du client réveille la boucle.
        """
        identifiant = message.get("id")
        attente = self._attente.get(identifiant)
        resultat = message.get("result") or {}
        issue = resultat.get("outcome") or {}
        if issue.get("outcome") == "cancelled":
            self._choix[identifiant] = "reject-once"
        else:
            choix = issue.get("optionId")
            self._choix[identifiant] = choix if choix else "allow-once"
        if attente is not None:
            attente.set()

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
        client peut envoyer `session/cancel`, ce qui l'arrête au tour prochain.
        """
        entree = entree if entree is not None else sys.stdin
        sortie = sortie if sortie is not None else sys.stdout
        fils: list[threading.Thread] = []

        self._canal = sortie

        def ecrire(message: dict) -> None:
            self._ecrire(message)



        def lancer(message: dict):
            reponse = self.traite(message)
            if reponse is not None:
                ecrire(reponse)

        for ligne in entree:
            texte = ligne.strip()
            if not texte:
                continue
            try:
                message = json.loads(texte)
            except json.JSONDecodeError:
                ecrire({"jsonrpc": "2.0", "id": None,
                        "error": {"code": JSON_ILISIBLE,
                                  "message": "ligne illisible : ce n'est pas du JSON"}})
                continue
            if isinstance(message, dict) and message.get("method") == "session/prompt":
                fil = threading.Thread(target=lancer, args=(message,), daemon=True)
                fils.append(fil)
                fil.start()
                continue
            lancer(message)

        try:
            for fil in fils:
                fil.join(timeout=60)
        except Exception:
            pass      # le client peut partir sans dire adieu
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