"""
Le plumbing du runtime : ce qui fait de Golem un harnais installable.
=====================================================================

Le noyau (`noyau.py`) est le corps, la croissance, le birur, la mémoire, le
deveikut et la cognition : les sept morceaux. Le plumbing, c'est ce qui les
fait VIVRE comme un véritable harnais autonome, au même titre que Pi, Hermès
Agent ou Claude Code (décision Option A du 09/12/2026) :

1. **La connexion à un modèle** (`ModeleAPI`) : n'importe quelle IA par une
   API compatible OpenAI (OpenAI, OpenRouter, Ollama, LM Studio, Cloud Run
   GPU). Le modèle reste interchangeable ; la structure kabbalistique est le
   cœur. `ModeleSimule` répond par un script, pour la démo hors ligne.
2. **Les outils** (`Outils`) : `lire` et `ecrire`, bornés par la constitution
   du golem (`golem.peut`). Un outil hors permissions est refusé par le
   golem lui-même, pas par le modèle.
3. **La boucle d'agent** (`BoucleAgent`) : mission → outil → observation →
   FIN. À chaque tour, le golem pose ses bornes ; trop de lumière le fait
   déborder ; un échec traverse la chaîne shevirah → birur → tikkun et fait
   monter l'être. C'est la boucle qui porte le noyau, pas l'inverse.
4. **La persistance** (`EtatAgent`) : l'état du golem survit à la session
   (statut, ame, tikkuns, memoire, livre, deveikut). L'agent monte d'une
   session à l'autre.

Passe adversariale : un harnais connu a déjà une boucle et des outils. Non,
ce n'est pas la même chose : ici la boucle traverse la constitution (le golem
refuse ce qui n'est pas inscrit), porte la mémoire à cinq étages, et l'échec
fait monter l'être (shevirah → birur → tikkun dans la boucle elle-même).
"""

from __future__ import annotations

import atexit
import bisect
import inspect
import hashlib
import http.client
import io
import json
import os
import re
import selectors
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from contextlib import closing, contextmanager, nullcontext, suppress
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, ContextManager, Iterable, Optional, Protocol, Union

from capacite import Fenetre, RefusContexte, texte_http
from usage import Appel
from noyau import (
    Ame,
    Golem,
    HarnaisKabbalistique,
    Inscription,
    NiveauMemoire,
    StatutGolem,
)
from tzimtzum import Retrait, SyntheseInvalide, reinserer
from lexique import capacite, retrait as lexique_retrait

VERSION = "V1"

# Coupe de sécurité des sorties d'outils, pour ne pas noyer la boucle.
LIMITE_OBSERVATION = 4000
LIMITE_APERCU = 120
AVIS_RECHERCHE = ("Recherche incomplète. Golem n’a pas pu tout examiner. "
                  "L’absence du motif reste incertaine.")
AVIS_RECHERCHE_COURT = "Recherche incomplète. L’absence du motif reste incertaine."


# ════════════════════════════════════════════════════════════════
# 1. LA CONNEXION À UN MODÈLE (API)
# ════════════════════════════════════════════════════════════════


class ModeleError(Exception):
    """Le modèle n'a pas répondu, ou sa réponse est illisible."""


class EnvoiIncertain(ModeleError):
    """Un départ est possible, sans résultat complet et exploitable."""


class _DelaiClient(EnvoiIncertain):
    """Le client persistant a dépassé le délai de cette demande."""


class _FinNonConfirmee(EnvoiIncertain):
    """Un texte lisible peut être le préfixe d'une autre instruction."""


class _FermetureEnCours(ModeleError):
    """Le système n'a pas encore confirmé la fin du client précédent."""


class Interruption(Exception):
    """Un arrêt du client, à transmettre aussi depuis une tâche confiée."""


class _ArretDemande(Interruption):
    """Le tour ne peut plus engager de geste ni valider de réponse."""


class _OutilDesactive(Interruption):
    """L'outil existe mais le client l'a retiré."""


class ArretTour:
    """Un seul tour, délégations comprises. Aucun verrou pendant un appel externe."""

    def __init__(self) -> None:
        self._verrou = threading.Lock()
        self._clos = False
        self.demande = False
        self.envois = 0
        self.outil_engage = False

    def demander(self) -> bool:
        with self._verrou:
            if self._clos:
                return False
            self.demande = True
            return True

    def verifier(self, *, envoi: bool = False, outil: bool = False, fin: bool = False) -> None:
        with self._verrou:
            if self.demande:
                raise _ArretDemande()
            if envoi:
                self.envois += 1
            if outil:
                self.outil_engage = True
            if fin:
                self._clos = True


_arret_courant: ContextVar[Optional[ArretTour]] = ContextVar("arret_courant", default=None)
_appels: ContextVar[Optional[list[Appel]]] = ContextVar("appels", default=None)


def _engager(appel: Appel) -> None:
    """Dernière étape locale avant la remise, après tous les refus possibles."""
    _verifier_arret(envoi=True)
    demandes = _appels.get()
    if demandes is not None:
        demandes.append(appel)


def _verifier_arret(*, envoi: bool = False, outil: bool = False) -> None:
    arret = _arret_courant.get()
    if arret is not None:
        arret.verifier(envoi=envoi, outil=outil)


AVIS_DOUBLON = ("La demande a peut-être déjà eu un effet. Renvoi suspendu pour éviter "
                "un doublon. Vérifie le résultat avant de poursuivre.")


def empreinte_demande(texte: str) -> str:
    """La saisie exacte, indépendante des préférences ajoutées par l'interface."""
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


class Modele(Protocol):
    """Un modèle que le golem peut prier : une liste de messages, un texte.

    C'est le contrat d'interchangeabilité : on branche n'importe quelle IA
    (comme Pi ou Hermès branchent leurs modèles). La structure kabbalistique,
    elle, est le cœur du harnais et ne change pas.
    """

    def prier(self, messages: list[dict]) -> str: ...


def _transport_http(url: str, en_tetes: dict, corps: dict) -> dict:
    """Le transport par défaut : urllib, sans dépendance externe."""
    req = urllib.request.Request(
        url,
        data=texte_http(corps).encode("utf-8"),
        headers=en_tetes,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as reponse:
            return json.loads(reponse.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace").strip()[:200]
        except Exception:
            pass
        raise ModeleError(f"HTTP {exc.code} : {detail or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise ModeleError(f"réseau indisponible : {exc.reason}") from exc


def _transport_http_stream(url: str, en_tetes: dict, corps: dict) -> Iterable[str]:
    """Transport HTTP en flux continu (SSE), ligne par ligne sans attente finale."""
    tetes = dict(en_tetes)
    tetes.setdefault("Accept", "text/event-stream")
    req = urllib.request.Request(
        url,
        data=texte_http(corps).encode("utf-8"),
        headers=tetes,
        method="POST",
    )
    try:
        reponse = urllib.request.urlopen(req, timeout=180)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace").strip()[:200]
        except Exception:
            pass
        raise ModeleError(f"HTTP {exc.code} : {detail or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise ModeleError(f"réseau indisponible : {exc.reason}") from exc

    with reponse:
        for brut in reponse:
            yield brut.decode("utf-8")


# Signature d'un transport : (url, en_tetes, corps) -> réponse brute (dict).
Transport = Callable[[str, dict, dict], dict]
# Signature d'un transport en flux : (url, en_tetes, corps) -> itérable de lignes.
TransportStream = Callable[[str, dict, dict], Iterable[str]]


class ModeleAPI:
    """La connexion à un modèle, par clé d'API **ou** par abonnement.

    Deux protocoles, choisis par le fournisseur (`providers.py`) :

    * ``"openai"`` : `POST {base_url}/chat/completions` (et SSE `stream: true`
      dès qu'un callback `sur_delta` est branché). Couvre OpenAI, OpenRouter,
      Google AI Studio, Ollama, LM Studio et les déploiements Cloud Run GPU.
    * ``"code-assist"`` : `POST {base_url}:generateContent` (ou
      `:streamGenerateContent?alt=sse` en streaming), l'enveloppe
      `{model, request}` d'`agy`.

    Le contrat reste le même dans les deux cas : ``prier(messages, sur_delta=None) -> str``.
    """

    def __init__(
        self,
        base_url: str = "https://openrouter.ai/api/v1",
        model: str = "",
        api_key: str = "",
        transport: Optional[Transport] = None,
        max_tokens: Optional[int] = None,
        protocole: str = "openai",
        agent: str = "",
        transport_stream: Optional[TransportStream] = None,
        effort: str = "",
        fenetre: Optional[Fenetre] = None,
    ):
        self.fenetre = fenetre
        self.base_url = base_url
        self.model = model
        self.api_key = api_key
        self._transport: Transport = transport or _transport_http
        # En mode HTTP réel (aucun transport de test injecté), le streaming SSE
        # est actif par défaut dès qu'un callback `sur_delta` est fourni.
        if transport_stream is not None:
            self._transport_stream: Optional[TransportStream] = transport_stream
        elif transport is None:
            self._transport_stream = _transport_http_stream
        else:
            self._transport_stream = None
        # Borne de tokens de sortie. Les API qui facturent à la réservation
        # (OpenRouter) refusent sinon : elles réservent `max_tokens × prix`
        # sur le solde, et le défaut du modèle (65 536) dépasse le crédit.
        self.max_tokens = max_tokens
        self.protocole = protocole
        # Google vérifie la licence d'abonnement par l'en-tête User-Agent : sans
        # « Antigravity » dedans, il répond 403 « no valid license ».
        self.agent = agent
        self.effort = effort.strip()

    def _en_tetes(self) -> dict:
        tetes = {"Content-Type": "application/json"}
        if self.protocole == "anthropic":
            tetes["anthropic-version"] = "2023-06-01"
            if self.api_key:
                if self.api_key.startswith("sk-ant-oat"):
                    tetes["Authorization"] = f"Bearer {self.api_key}"
                else:
                    tetes["x-api-key"] = self.api_key
        elif self.api_key:
            tetes["Authorization"] = f"Bearer {self.api_key}"
        if self.agent:
            tetes["User-Agent"] = self.agent
        return tetes

    def prier(
        self,
        messages: list[dict],
        sur_delta: Optional[Callable[[str], None]] = None,
    ) -> str:
        if not self.model:
            raise ModeleError("aucun modèle nommé : --modele-nom ou GOLEM_MODELE")
        try:
            appel = Appel(self.protocole)
            texte = self._demander(messages, sur_delta, appel)
            if not isinstance(texte, str) or not texte.strip():
                raise ModeleError("Le fournisseur n’a pas rendu de texte.")
            appel.confirmer()
            return texte
        except _FinNonConfirmee:
            raise
        except (ModeleError, OSError, TypeError, ValueError, AttributeError, KeyError, IndexError) as exc:
            # Un défaut de lecture peut suivre une requête déjà traitée.
            raise EnvoiIncertain(str(exc)) from exc

    def _verifier_envoi(self, corps: dict, appel: Appel) -> None:
        if "request" in corps:
            appel.reserve = corps["request"].get("generationConfig", {}).get("maxOutputTokens")
        else:
            appel.reserve = corps.get("max_tokens")
        if self.fenetre is not None:
            appel.estimation = self.fenetre.verifier(corps, appel.reserve)
        _engager(appel)

    def _demander(self, messages: list[dict],
                  sur_delta: Optional[Callable[[str], None]], appel: Appel) -> str:
        if self.protocole == "code-assist":
            return self._prier_abonnement(messages, appel, sur_delta=sur_delta)
        if self.protocole == "anthropic":
            return self._prier_anthropic(messages, appel, sur_delta=sur_delta)
        corps: dict = {"model": self.model, "messages": messages}
        if self.max_tokens is not None:
            corps["max_tokens"] = self.max_tokens
        if self.effort:
            corps["reasoning_effort"] = self.effort
        url = self.base_url.rstrip("/") + "/chat/completions"
        if sur_delta is not None and self._transport_stream is not None:
            return self._prier_stream_openai(url, corps, sur_delta, appel)
        self._verifier_envoi(corps, appel)
        reponse = self._transport(url, self._en_tetes(), corps)
        if isinstance(reponse, dict):
            appel.relever(reponse.get("usage"))
        try:
            if reponse["choices"][0].get("finish_reason") not in (None, "stop"):
                raise ModeleError("Réponse interrompue par le fournisseur.")
            return reponse["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ModeleError(f"réponse du modèle illisible : {exc}") from exc

    def _prier_anthropic(
        self,
        messages: list[dict],
        appel: Appel,
        sur_delta: Optional[Callable[[str], None]] = None,
    ) -> str:
        """Protocole Anthropic Messages (`/v1/messages`) avec streaming SSE."""
        systeme = "\n".join(
            str(m.get("content", "")) for m in messages if m.get("role") == "system"
        ).strip()
        tours = [
            {
                "role": "assistant" if m.get("role") == "assistant" else "user",
                "content": str(m.get("content", "")),
            }
            for m in messages
            if m.get("role") != "system"
        ]
        corps: dict = {
            "model": self.model,
            "max_tokens": 4096 if self.max_tokens is None else self.max_tokens,
            "messages": tours,
        }
        if systeme:
            corps["system"] = systeme
        url = self.base_url.rstrip("/") + "/v1/messages"
        if sur_delta is not None and self._transport_stream is not None:
            corps_flux = dict(corps, stream=True)
            morceaux: list[str] = []
            termine = False
            self._verifier_envoi(corps_flux, appel)
            for ligne in self._transport_stream(url, self._en_tetes(), corps_flux):
                _verifier_arret()
                s = ligne.strip()
                if not s.startswith("data:"):
                    continue
                charge = s[5:].strip()
                if not charge or charge == "[DONE]":
                    continue
                paquet = json.loads(charge)
                if not isinstance(paquet, dict) or not paquet.get("type") or paquet.get("type") == "error":
                    raise ModeleError("Le fournisseur a interrompu le flux.")
                if paquet.get("type") == "message_start" and isinstance(paquet.get("message"), dict):
                    appel.relever(paquet["message"].get("usage"), amorce=True)
                if paquet.get("type") == "message_delta":
                    appel.relever(paquet.get("usage"))
                if paquet.get("type") == "message_stop":
                    termine = True
                    break
                if paquet.get("type") == "message_delta" and (
                        paquet.get("delta") or {}).get("stop_reason") not in (None, "end_turn", "stop_sequence"):
                    raise ModeleError("Réponse interrompue par le fournisseur.")
                if paquet.get("type") == "content_block_delta":
                    delta = (paquet.get("delta") or {}).get("text") or ""
                    if delta:
                        morceaux.append(delta)
                        try:
                            sur_delta(delta)
                        except Exception:
                            pass
            if not termine:
                raise ModeleError("Flux interrompu avant la fin du message.")
            texte = "".join(morceaux).strip()
            if not texte:
                raise ModeleError("Anthropic n'a rendu aucun texte en streaming")
            return texte
        self._verifier_envoi(corps, appel)
        reponse = self._transport(url, self._en_tetes(), corps)
        if isinstance(reponse, dict):
            appel.relever(reponse.get("usage"))
        try:
            if reponse.get("stop_reason") not in (None, "end_turn", "stop_sequence"):
                raise ModeleError("Réponse interrompue par le fournisseur.")
            blocs = reponse["content"]
            texte = "".join(
                b.get("text", "") for b in blocs if b.get("type") == "text"
            ).strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise ModeleError(f"réponse Anthropic illisible : {exc}") from exc
        if not texte:
            raise ModeleError("Anthropic n'a rendu aucun texte")
        return texte

    def _prier_stream_openai(
        self,
        url: str,
        corps: dict,
        sur_delta: Callable[[str], None],
        appel: Appel,
    ) -> str:
        """Lit un flux SSE OpenAI-compatible mot par mot, avec repli JSON."""
        assert self._transport_stream is not None
        corps_flux = dict(corps, stream=True)
        morceaux: list[str] = []
        brut_non_sse: list[str] = []
        vu_sse = False
        termine = False
        self._verifier_envoi(corps_flux, appel)
        for ligne in self._transport_stream(url, self._en_tetes(), corps_flux):
            _verifier_arret()
            s = ligne.strip()
            if not s or s.startswith(":"):
                continue
            if s.startswith("data:"):
                vu_sse = True
                charge = s[5:].strip()
                if charge == "[DONE]":
                    termine = True
                    break
                paquet = json.loads(charge)
                if not isinstance(paquet, dict) or paquet.get("error"):
                    raise ModeleError("Le fournisseur a interrompu le flux.")
                appel.relever(paquet.get("usage"))
                choix = paquet.get("choices")
                if choix == [] and isinstance(paquet.get("usage"), dict):
                    continue
                if not isinstance(choix, list) or not choix or not isinstance(choix[0], dict):
                    raise ModeleError("Fragment de réponse illisible.")
                fin = choix[0].get("finish_reason")
                if fin not in (None, "stop"):
                    raise ModeleError("Réponse interrompue par le fournisseur.")
                if fin == "stop":
                    termine = True
                delta = _extraire_delta_openai(choix[0])
                if delta:
                    morceaux.append(delta)
                    try:
                        sur_delta(delta)
                    except Exception:
                        pass
            elif not vu_sse:
                brut_non_sse.append(s)

        if vu_sse and not termine:
            raise ModeleError("Flux interrompu avant la fin du message.")
        if morceaux:
            return "".join(morceaux)

        # Certains serveurs OpenAI-compatibles ignorent `stream: true` et
        # renvoient un unique objet JSON : on le lit proprement sans échouer.
        if brut_non_sse and not vu_sse:
            try:
                reponse = json.loads("".join(brut_non_sse))
                if isinstance(reponse, dict):
                    appel.relever(reponse.get("usage"))
                if reponse["choices"][0].get("finish_reason") not in (None, "stop"):
                    raise ModeleError("Réponse interrompue par le fournisseur.")
                texte = reponse["choices"][0]["message"]["content"]
            except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
                raise ModeleError(f"réponse du modèle illisible : {exc}") from exc
            if texte:
                try:
                    sur_delta(texte)
                except Exception:
                    pass
                return texte
        raise ModeleError("le modèle n'a rendu aucun texte en streaming")

    def _prier_abonnement(
        self,
        messages: list[dict],
        appel: Appel,
        sur_delta: Optional[Callable[[str], None]] = None,
    ) -> str:
        """L'abonnement Google : `/v1internal:generateContent` (ou `:streamGenerateContent`).

        Trois différences avec la voie API, toutes mesurées le 09/12/2026 :
        l'enveloppe est `{model, request: {contents: [{parts: [...]}]}}` au lieu
        de `{model, messages}` ; la réponse est nichée sous `response` ; et
        Google vérifie la licence par l'en-tête `User-Agent`.
        """
        systeme = [
            str(m.get("content", "")) for m in messages if m.get("role") == "system"
        ]
        contenu = [
            {"role": "model" if m.get("role") == "assistant" else "user",
             "parts": [{"text": str(m.get("content", ""))}]}
            for m in messages if m.get("role") != "system"
        ]
        requete: dict = {"contents": contenu}
        if systeme:
            requete["systemInstruction"] = {"parts": [{"text": "\n".join(systeme)}]}
        if self.max_tokens is not None:
            requete["generationConfig"] = {"maxOutputTokens": self.max_tokens}
        enveloppe = {"model": self.model, "request": requete}
        self._verifier_envoi(enveloppe, appel)
        if sur_delta is not None and self._transport_stream is not None:
            url = self.base_url.rstrip("/") + ":streamGenerateContent?alt=sse"
            return self._prier_stream_abonnement(url, enveloppe, sur_delta, appel)
        url = self.base_url.rstrip("/") + ":generateContent"
        reponse = self._transport(url, self._en_tetes(), enveloppe)
        if isinstance(reponse, dict) and isinstance(reponse.get("response"), dict):
            appel.relever(reponse["response"].get("usageMetadata"))
        return _lire_reponse_abonnement(reponse)

    def _prier_stream_abonnement(
        self,
        url: str,
        enveloppe: dict,
        sur_delta: Callable[[str], None],
        appel: Appel,
    ) -> str:
        """Seul un arrêt confirmé du même texte permet de le rendre à la boucle."""
        assert self._transport_stream is not None
        morceaux: list[str] = []
        termine = False
        try:
            for ligne in self._transport_stream(url, self._en_tetes(), enveloppe):
                _verifier_arret()
                s = ligne.strip()
                if not s.startswith("data:"):
                    continue
                charge = s[5:].strip()
                if charge == "[DONE]":
                    break
                if not charge:
                    continue
                paquet = json.loads(charge)
                if isinstance(paquet, dict) and isinstance(paquet.get("response"), dict):
                    appel.relever(paquet["response"].get("usageMetadata"))
                deltas, arret = _fragment_abonnement(paquet)
                if termine and deltas:
                    raise ValueError
                termine = termine or arret
                for delta in deltas:
                    morceaux.append(delta)
                    try:
                        sur_delta(delta)
                    except Exception:
                        pass
            texte = "".join(morceaux).strip()
            if not termine or not texte:
                raise ValueError
            return texte
        except (ModeleError, OSError, http.client.HTTPException, TypeError, ValueError,
                AttributeError, KeyError, IndexError):
            raise _FinNonConfirmee("Impossible de confirmer la fin de la réponse.") from None


def _fragment_abonnement(paquet: dict) -> tuple[list[str], bool]:
    """Ne pas assembler deux candidats ni confondre bilan d'usage et arrêt."""
    if not isinstance(paquet, dict) or paquet.get("error"):
        raise ValueError
    reponse = paquet["response"]
    if reponse.get("error") or (reponse.get("promptFeedback") or {}).get("blockReason"):
        raise ValueError
    candidats = reponse.get("candidates", [])
    if candidats == [] and isinstance(reponse.get("usageMetadata"), dict):
        return [], False
    if not isinstance(candidats, list) or len(candidats) != 1:
        raise ValueError
    candidat = candidats[0]
    index = candidat.get("index", 0)
    if type(index) is not int or index != 0 or candidat.get("error"):
        raise ValueError
    parties = _parties_abonnement(paquet)
    if not isinstance(parties, list):
        raise ValueError
    textes: list[str] = []
    for partie in parties:
        pensee = partie.get("thought", False)
        if not isinstance(pensee, bool):
            raise ValueError
        if pensee:
            continue
        texte = partie.get("text")
        if not isinstance(texte, str):
            raise ValueError
        if texte:
            textes.append(texte)
    return textes, candidat.get("finishReason") == "STOP"


def _extraire_delta_openai(choix: dict) -> str:
    """Un rôle ou un marqueur de fin peut être fourni sans texte."""
    for cle in ("delta", "message"):
        bloc = choix.get(cle)
        if bloc is None:
            continue
        if not isinstance(bloc, dict):
            raise ModeleError("Fragment de réponse illisible.")
        contenu = bloc.get("content")
        if contenu is not None:
            if not isinstance(contenu, str):
                raise ModeleError("Texte du modèle illisible.")
            return contenu
    if "delta" not in choix and "message" not in choix and not choix.get("finish_reason"):
        raise ModeleError("Fragment de réponse manquant.")
    return ""


def _parties_abonnement(reponse: dict) -> list:
    candidat = reponse["response"]["candidates"][0]
    if candidat.get("finishReason") not in (None, "STOP"):
        raise ModeleError("Réponse interrompue par le fournisseur.")
    if "content" not in candidat and candidat.get("finishReason") == "STOP":
        return []
    return candidat["content"]["parts"]


def _lire_reponse_abonnement(reponse: dict) -> str:
    """Déplie la réponse de Code Assist en un seul texte.

    La réponse est nichée (`response.candidates[0].content.parts`) et peut
    commencer par une partie de réflexion vide (`{"thought": true, "text": ""}`)
    : seule une partie sans `thought` porte le texte rendu.
    """
    try:
        parties = _parties_abonnement(reponse)
    except (KeyError, IndexError, TypeError) as exc:
        raise ModeleError(f"réponse du modèle illisible : {exc}") from exc
    texte = "".join(p.get("text", "") for p in parties if not p.get("thought")).strip()
    if not texte:
        raise ModeleError("le modèle n'a rendu aucun texte (réflexion seule)")
    return texte


class ModeleSimule:
    """Un modèle qui répond par un script, dans l'ordre.

    Sert à la démonstration hors ligne (`golem.py --demo`) et aux tests : la
    boucle d'agent doit se pouvoir testée sans réseau, comme le noyau se teste
    sans kabbale. Garde la trace de chaque prière pour les assertions.
    """

    def __init__(self, reponses: list[str]):
        self._reponses = list(reponses)
        self.prieres: list[list[dict]] = []

    def prier(self, messages: list[dict]) -> str:
        self.prieres.append(list(messages))
        if not self._reponses:
            raise ModeleError("le modèle simulé est épuisé")
        return self._reponses.pop(0)


# Signature d'un runner : (commande, timeout) -> (code, sortie, erreur).
Runner = Callable[[list, int], tuple]


def _executer(commande: list, timeout: int) -> tuple:
    """Le runner par défaut : `subprocess.run`, sans dépendance externe."""
    proc = subprocess.run(commande, capture_output=True, text=True, timeout=timeout)
    return proc.returncode, proc.stdout, proc.stderr


def _prompt_depuis_messages(messages: list[dict]) -> str:
    """Concatène les messages en un seul prompt, en nommant chaque rôle.

    Un client en ligne de commande prend un prompt, pas une liste de messages.
    Le rôle `system` est nommé pour ne pas être pris pour une instruction de
    l'utilisateur ; les autres passent tels quels.
    """
    morceaux: list[str] = []
    for message in messages:
        role = str(message.get("role", "user"))
        contenu = str(message.get("content", ""))
        morceaux.append(contenu if role == "user" else f"[{role}]\n{contenu}")
    return "\n\n".join(morceaux)


def _lignes_client(entree: int, sortie: int, diagnostic: Optional[int],
                   paquet: bytes, delai: float):
    """Échanger sur les tubes POSIX sans attendre une ligne complète pour vérifier l'arrêt."""
    fin = time.monotonic() + delai
    reste = memoryview(paquet)
    tampon = bytearray()

    def attente():
        _verifier_arret()
        secondes = fin - time.monotonic()
        if secondes <= 0:
            raise _DelaiClient(f"Délai de réponse du client dépassé ({delai:g} s).")
        return min(0.05, secondes)

    with selectors.DefaultSelector() as tubes:
        tubes.register(entree, selectors.EVENT_WRITE)
        tubes.register(sortie, selectors.EVENT_READ)
        if diagnostic is not None:
            tubes.register(diagnostic, selectors.EVENT_READ)
        bloquant = os.get_blocking(entree)
        os.set_blocking(entree, False)
        try:
            while True:
                actifs = tubes.select(attente())
                # Examiner ce qui était déjà lisible avant de terminer l'envoi.
                for cle, _ in sorted(actifs, key=lambda paire: paire[0].fd == entree):
                    attente()
                    if cle.fd == entree:
                        try:
                            n = os.write(entree, reste)
                        except BlockingIOError:
                            continue
                        if not n:
                            raise EnvoiIncertain("Envoi incomplet au client.")
                        reste = reste[n:]
                        if not reste:
                            tubes.unregister(entree)
                        continue
                    bloc = os.read(cle.fd, 65536)
                    if cle.fd == diagnostic:
                        # Un diagnostic volumineux peut bloquer le rédacteur de la réponse.
                        if not bloc:
                            tubes.unregister(cle.fd)
                        continue
                    if not bloc:
                        if tampon and not reste:
                            yield tampon.decode("utf-8")
                        return
                    tampon.extend(bloc)
                    if b"\n" not in bloc:
                        continue
                    lignes = tampon.split(b"\n")
                    tampon = lignes.pop()
                    for ligne in lignes:
                        attente()
                        if reste:
                            # Les annonces de démarrage ne sont pas une réponse à ce tour.
                            if ligne.strip():
                                ev = json.loads(ligne)
                                if not isinstance(ev, dict) or ev.get("event") == "result":
                                    raise EnvoiIncertain("Résultat reçu avant la fin de l’envoi.")
                            continue
                        yield ligne.decode("utf-8")
        finally:
            os.set_blocking(entree, bloquant)


def _arreter_client(proc: subprocess.Popen) -> None:
    """Attendre une fin confirmée, même après un signal, sans attente illimitée."""
    if proc.stdin is not None:
        with suppress(OSError):
            proc.stdin.close()
    try:
        try:
            proc.wait(timeout=1.5)
        except subprocess.TimeoutExpired:
            with suppress(OSError):
                proc.kill()
            proc.wait(timeout=1.5)
    finally:
        for flux in (proc.stdout, proc.stderr):
            if flux is not None:
                with suppress(OSError):
                    flux.close()


class ModeleCLI:
    """Un modèle atteint par un client en ligne de commande (`agy`).

    En production avec `agy`, maintient un **processus persistant**
    (`--input-format stream-json --output-format stream-json --print ""`)
    lancé dans un dossier neutre (zéro hook externe, zéro démarrage à froid
    entre les tours) avec **streaming en direct** (`text_delta`) et
    préchauffage au démarrage (`prechauffer()`).

    Quand un `runner` est injecté (tests) ou pour un autre binaire, conserve
    l'exécution directe par commande unique.
    """

    def __init__(
        self,
        commande: list,
        model: str = "",
        effort: str = "",
        timeout: int = 300,
        runner: Optional[Runner] = None,
        persistant: bool = True,
        max_tokens: Optional[int] = None,
        fenetre: Optional[Fenetre] = None,
    ):
        self.max_tokens = max_tokens
        self.fenetre = fenetre
        self._echanges: list[str] = []
        self.commande = list(commande)
        self.model = model
        # L'effort de raisonnement est un choix d'évaluation, pas une constante :
        # `agy --effort none|low|medium|high|xhigh|max`.
        self.effort = effort
        self.timeout = timeout
        self._runner: Optional[Runner] = runner
        self._persistant = persistant and runner is None and self._est_agy()
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._fin_en_attente: Optional[subprocess.Popen] = None
        self._dossier_neutre: Optional[Path] = None
        self._tours_session = 0
        if self._persistant:
            atexit.register(self.fermer)

    def _est_agy(self) -> bool:
        return bool(self.commande) and Path(self.commande[0]).name == "agy"

    def _effort_compatible_agy(self) -> str:
        """Évite le conflit `agy` quand le nom du modèle porte déjà son effort."""
        if not self.effort:
            return ""
        suffixes = ("-none", "-low", "-medium", "-high", "-xhigh", "-max")
        if self.model.lower().endswith(suffixes):
            return ""
        return self.effort

    def _commande_persistante(self) -> list[str]:
        cmd = [
            *self.commande,
            "--model",
            self.model,
            "--disable-slash-commands",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--print",
            "",
        ]
        eff = self._effort_compatible_agy()
        if eff:
            cmd += ["--effort", eff]
        return cmd

    def _assurer_processus(self) -> subprocess.Popen:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        self._fermer_interne()
        if self._fin_en_attente is not None:
            raise _FermetureEnCours(
                "La fin du client précédent reste à confirmer. Aucun nouveau message envoyé.")
        self._dossier_neutre = Path(tempfile.mkdtemp(prefix="golem-agy-"))
        try:
            self._proc = subprocess.Popen(
                self._commande_persistante(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                cwd=str(self._dossier_neutre),
            )
        except OSError as exc:
            self._fermer_interne()
            raise ModeleError(f"{self.commande[0]} introuvable : {exc}") from exc
        self._tours_session = 0
        return self._proc

    def prechauffer(self) -> None:
        """Démarre le processus `agy` persistant en silence dès l'ouverture."""
        if not self._persistant or not self.model:
            return
        with self._lock:
            try:
                self._assurer_processus()
            except ModeleError:
                pass

    def _fermer_interne(self) -> None:
        # Une fermeture restée incertaine ne doit ni recycler ce client
        # ni libérer son dossier tant que le système le signale actif.
        if self._fin_en_attente is not None:
            try:
                if self._fin_en_attente.poll() is None:
                    return
            except OSError:
                return
            self._fin_en_attente = None
        proc = self._proc
        self._proc = None
        self._tours_session = 0
        self._echanges.clear()
        if proc is not None:
            try:
                _arreter_client(proc)
            except (subprocess.TimeoutExpired, OSError):
                self._fin_en_attente = proc
                return
        if self._dossier_neutre is not None:
            shutil.rmtree(self._dossier_neutre, ignore_errors=True)
            self._dossier_neutre = None

    def fermer(self) -> None:
        """Ferme proprement le processus persistant et son dossier temporaire."""
        with self._lock:
            self._fermer_interne()

    def prier_isole(self, messages: list[dict]) -> str:
        """Aucun delta, aucune continuation, aucune mutation de la session principale."""
        if not self._persistant:
            return self.prier(messages)
        if not self.model:
            raise ModeleError("Modèle absent pour la synthèse.")
        commande = [*self.commande, "--model", self.model, "--no-server", "--sandbox",
                    "--mode", "plan", "--disable-slash-commands"]
        if self._effort_compatible_agy():
            commande.extend(["--effort", self._effort_compatible_agy()])
        contenu = _prompt_depuis_messages(messages)
        appel = Appel("programme")
        if self.fenetre is not None:
            appel.reserve = self.max_tokens
            appel.estimation = self.fenetre.verifier(contenu, self.max_tokens)
        commande.extend(["--print", contenu])
        try:
            with tempfile.TemporaryDirectory(prefix="golem-synthese-") as dossier:
                _engager(appel)
                proc = subprocess.run(commande, cwd=dossier, text=True, capture_output=True,
                                      stdin=subprocess.DEVNULL, timeout=self.timeout)
        except subprocess.TimeoutExpired as exc:
            raise EnvoiIncertain("Délai dépassé pendant la demande isolée.") from exc
        except OSError as exc:
            raise ModeleError("Synthèse isolée indisponible.") from exc
        if proc.returncode or not proc.stdout.strip():
            raise EnvoiIncertain("Échec du processus de synthèse.")
        return proc.stdout.strip()

    def reconstruire_contexte(self) -> None:
        """La prochaine requête doit reprendre la projection complète, sans ancien état."""
        if self._persistant:
            self.fermer()

    def _message_pour_session(self, messages: list[dict]) -> str:
        """Premier tour : constitution complète ; tours suivants : delta seul."""
        if self._tours_session == 0 or not messages:
            return _prompt_depuis_messages(messages)
        dernier = messages[-1]
        return str(dernier.get("content", ""))

    def _prier_persistant(
        self,
        messages: list[dict],
        sur_delta: Optional[Callable[[str], None]] = None,
    ) -> str:
        with self._lock:
            proc = self._assurer_processus()
            contenu = self._message_pour_session(messages)
            fenetre = self.fenetre
            appel = Appel("programme")
            if fenetre is not None:
                # Un client déjà ouvert reçoit seulement le dernier message.
                if len(self._echanges) != 2 * self._tours_session:
                    raise RefusContexte(
                        "Historique du client incomplet. Rouvre le salon avant l’envoi.")
                appel.reserve = self.max_tokens
                appel.estimation = fenetre.verifier("\n\n".join([*self._echanges, contenu]), self.max_tokens)
            paquet = json.dumps({
                "event": "user",
                "message": {"role": "user", "content": contenu},
            }, ensure_ascii=False) + "\n"
            if proc.stdin is None or proc.stdout is None:
                self._fermer_interne()
                raise ModeleError("Le client n’est pas prêt. Aucun message envoyé.")
            # Dès le premier essai d'écriture, la réception n'est plus exclue.
            # Ne jamais rouvrir le processus pour répéter ce même geste.
            try:
                _engager(appel)
                if (os.name == "posix" and isinstance(proc.stdin, io.TextIOWrapper)
                        and isinstance(proc.stdout, io.TextIOWrapper)):
                    diagnostic = proc.stderr.fileno() if proc.stderr is not None else None
                    flux = _lignes_client(proc.stdin.fileno(), proc.stdout.fileno(), diagnostic,
                                          paquet.encode("utf-8"), self.timeout)
                    with closing(flux):
                        texte = self._lire_resultat(flux, sur_delta)
                else:
                    if proc.stdin.write(paquet) != len(paquet):
                        raise EnvoiIncertain("Envoi incomplet au client.")
                    proc.stdin.flush()
                    texte = self._lire_resultat(iter(proc.stdout.readline, ""), sur_delta)
            except _ArretDemande:
                self._fermer_interne()
                raise
            except (OSError, ValueError, TypeError, EnvoiIncertain) as exc:
                self._fermer_interne()
                if isinstance(exc, EnvoiIncertain):
                    raise
                raise EnvoiIncertain("Connexion interrompue avec le client.") from exc
            if fenetre is not None:
                self._echanges.extend((contenu, texte))
            self._tours_session += 1
            return texte

    @staticmethod
    def _lire_resultat(flux: Iterable[str], sur_delta: Optional[Callable[[str], None]]) -> str:
        morceaux: list[str] = []
        for ligne in flux:
            _verifier_arret()
            if not ligne.strip():
                continue
            ev = json.loads(ligne)
            if not isinstance(ev, dict):
                raise EnvoiIncertain("Retour du client illisible.")
            if ev.get("event") == "step_update":
                su = ev.get("step_update")
                if isinstance(su, dict) and su.get("step_type") == "agent_response":
                    delta = su.get("text_delta")
                    if isinstance(delta, str) and delta:
                        morceaux.append(delta)
                        if sur_delta is not None:
                            try:
                                sur_delta(delta)
                            except Exception:
                                pass
            elif ev.get("event") == "result":
                res = ev.get("result")
                if not isinstance(res, dict) or res.get("error") or res.get("status") in (
                        "ERROR", "CANCELLED", "CANCELED", "FAILED"):
                    raise EnvoiIncertain("Le client a interrompu la demande.")
                texte = res.get("response") or "".join(morceaux)
                if not isinstance(texte, str) or not texte.strip():
                    raise EnvoiIncertain("Le client n’a rendu aucun texte.")
                return texte.strip()
        raise EnvoiIncertain("Fin du flux avant le résultat du client.")

    def prier(
        self,
        messages: list[dict],
        sur_delta: Optional[Callable[[str], None]] = None,
    ) -> str:
        if not self.model:
            raise ModeleError("aucun modèle nommé : --modele-nom ou GOLEM_MODELE")
        if self._persistant:
            return self._prier_persistant(messages, sur_delta=sur_delta)
        runner = self._runner or _executer
        contenu = _prompt_depuis_messages(messages)
        appel = Appel("programme")
        if self.fenetre is not None:
            appel.reserve = self.max_tokens
            appel.estimation = self.fenetre.verifier(contenu, self.max_tokens)
        commande = [*self.commande, "--model", self.model, "--print", contenu]
        if self.effort:
            commande += ["--effort", self.effort]
        try:
            _engager(appel)
            code, sortie, erreur = runner(commande, self.timeout)
        except subprocess.TimeoutExpired:
            raise EnvoiIncertain(f"{self.commande[0]} n'a pas rendu de réponse en {self.timeout} s")
        except OSError as exc:
            if isinstance(exc, (FileNotFoundError, PermissionError)):
                raise ModeleError(f"{self.commande[0]} indisponible : {exc}") from exc
            raise EnvoiIncertain("Communication interrompue avec le client.") from exc
        if code != 0:
            raise EnvoiIncertain(
                f"{self.commande[0]} a rendu le code {code} : {erreur.strip()[:200]}"
            )
        texte = sortie.strip()
        if not texte:
            raise EnvoiIncertain("le client n'a rendu aucun texte")
        return texte


# ════════════════════════════════════════════════════════════════
# 2. LES OUTILS : bornés par la constitution du golem
# ════════════════════════════════════════════════════════════════


class OutilInconnu(Exception):
    """Un outil demandé qui n'existe pas dans le registre."""


class RetourOutil(str):
    """Le texte reste utilisable tel quel. Seul l'appel local porte ces faits."""

    echec: bool
    cible: Optional[Path]
    absent: Optional[str]
    apercu: Optional[str]

    def __new__(cls, texte: str, *, echec: bool = False, cible: Optional[Path] = None,
                absent: Optional[str] = None, apercu: Optional[str] = None) -> RetourOutil:
        retour = super().__new__(cls, texte)
        retour.echec = echec or absent is not None
        retour.cible = cible
        retour.absent = absent
        retour.apercu = apercu
        return retour


_avant_fichier: ContextVar[Optional[Callable[[Path, str], None]]] = ContextVar(
    "avant_fichier", default=None)


@contextmanager
def au_debut_ecriture(verifier: Callable[[Path, str], None]):
    """Dernier contrôle du client dans ce seul appel, avant même la création du dossier."""
    jeton = _avant_fichier.set(verifier)
    try:
        yield
    finally:
        _avant_fichier.reset(jeton)


def ecrire_texte(racine: Path, chemin: str, contenu: str) -> RetourOutil:
    """Confirmer le retour de l'écriture et sa taille sans relire le contenu."""
    fichier = (racine / chemin).resolve()
    verifier = _avant_fichier.get()
    if verifier is not None:
        verifier(fichier, contenu)
    fichier.parent.mkdir(parents=True, exist_ok=True)
    taille = len(contenu.replace("\n", os.linesep).encode("utf-8"))
    transmis = fichier.write_text(contenu, encoding="utf-8")
    if transmis != len(contenu) or not fichier.is_file() or fichier.stat().st_size != taille:
        raise OSError("Écriture non confirmée")
    return RetourOutil(f"écrit {taille} octets dans {chemin}", cible=fichier)


@dataclass
class Outil:
    nom: str
    description: str
    fonction: Callable[..., str]
    racine_ecriture: Optional[Path] = None


class Outils:
    """Le registre des outils du golem.

    Les permissions ne vivent PAS ici : elles vivent dans la constitution
    (`golem.peut`). Le registre sait appeler ; le golem sait autoriser.
    """

    def __init__(self) -> None:
        self._outils: dict[str, Outil] = {}
        self._desactives: set[str] = set()
        self._appelant: ContextVar[Optional[BoucleAgent]] = ContextVar("appelant", default=None)

    @property
    def appelant(self) -> Optional[BoucleAgent]:
        """Le contexte de cet appel seul, même si deux demandes se chevauchent."""
        return self._appelant.get()

    def appeler_pour(self, parent: BoucleAgent, nom: str, args: dict) -> str:
        jeton = self._appelant.set(parent)
        try:
            return self.appeler(nom, args)
        finally:
            self._appelant.reset(jeton)

    def enregistrer(self, nom: str, description: str, fonction: Callable[..., str],
                    *, racine_ecriture: Optional[Path] = None) -> None:
        self._outils[nom] = Outil(nom, description, fonction, racine_ecriture)

    def ecriture_native(self, nom: Optional[str], args: dict) -> Optional[tuple[Path, str]]:
        """Même cible que l'outil natif, sans ouvrir de fichier ni créer son dossier."""
        outil = self._outils.get("ecrire")
        if (nom != "ecrire" or outil is None or outil.racine_ecriture is None
                or set(args) != {"chemin", "contenu"}
                or not all(isinstance(s, str) for s in args.values())):
            return None
        try:
            return (outil.racine_ecriture / args["chemin"]).resolve(), args["contenu"]
        except (OSError, ValueError, RuntimeError):
            return None

    def noms(self) -> list[str]:
        return [nom for nom in self._outils if nom not in self._desactives]

    def desactives(self) -> list[str]:
        return sorted(self._desactives)

    def basculer(self, nom: str, *, activer: bool) -> bool:
        """Le descriptif et le droit d'appel utilisent le même registre."""
        if nom not in self._outils:
            return False
        if activer:
            self._desactives.discard(nom)
        else:
            self._desactives.add(nom)
        return True

    def verifier_activation(self, nom: str) -> None:
        if nom in self._desactives:
            raise _OutilDesactive(f"L’outil {nom} est désactivé. Son appel a été bloqué.")

    def decrire(self) -> str:
        """La description des outils, pour le prompt de la constitution."""
        return "\n".join(
            f"  - {nom} : {self._outils[nom].description}" for nom in self.noms()
        )

    def appeler(self, nom: str, args: dict) -> str:
        if nom not in self._outils:
            raise OutilInconnu(f"outil inconnu : {nom}")
        self.verifier_activation(nom)
        return self._outils[nom].fonction(**args)


def construire_outils_defaut(racine: Path) -> Outils:
    """Les deux outils minimaux du harnais : lire et écrire, dans la racine.

    V1 : deux outils suffisent à prouver la boucle. Les harnais concurrents
    en ont des dizaines ; Golem en ajoutera un par niveau de la Seder
    Hishtalsh'lut, jamais par caprice.
    """
    outils = Outils()

    def lire(chemin: str) -> str:
        fichier = (Path(racine) / chemin).resolve()
        if not fichier.is_file():
            return RetourOutil(f"introuvable : {chemin}", absent=chemin)
        contenu = fichier.read_text(encoding="utf-8", errors="replace")
        if len(contenu) > LIMITE_OBSERVATION:
            contenu = contenu[:LIMITE_OBSERVATION] + "\n… (tronqué)"
        return RetourOutil(contenu)

    def ecrire(chemin: str, contenu: str) -> str:
        return ecrire_texte(Path(racine), chemin, contenu)

    # La description porte la signature, sinon le modèle devine les noms
    # d'arguments (la course réelle du 09/12 l'a montré : trois essais avant
    # de tomber sur « chemin »). On donne la forme JSON attendue.
    outils.enregistrer(
        "lire",
        'lire un fichier texte du projet — arguments : {"chemin": "..."}',
        lire,
    )
    outils.enregistrer(
        "ecrire",
        'écrire un fichier texte du projet — arguments : '
        '{"chemin": "...", "contenu": "..."}',
        ecrire,
        racine_ecriture=Path(racine),
    )
    return outils


# ════════════════════════════════════════════════════════════════
# 3. LA BOUCLE D'AGENT : la mission traverse le golem
# ════════════════════════════════════════════════════════════════


@dataclass
class RapportBoucle:
    """Ce que la boucle rapporte : le résultat ET l'état de l'être.

    Un rapport qui ne dirait que « terminé / non terminé » raterait l'essentiel
    de Golem : l'agent qui échoue a fait un tikkun, il n'est plus au même
    niveau d'être qu'en arrivant. L'orchestration (niveau 7) ajoute sa capacité
    cognitive : son mochin (katnut / gadlut, d'après les partzufim) et l'état de
    son zivvug. C'est l'agent qui rapporte sa propre configuration.
    """

    termine: bool
    reponse: Optional[str]
    tours: int
    ame: str
    lettre: str
    colle: bool
    tikkuns: int
    debordement: bool = False
    echec: Optional[str] = None
    orchestration: Optional[dict] = None
    outil_appele: bool = False
    avis: Optional[str] = None  # explication publique, distincte du diagnostic technique
    historique_incomplet: bool = False
    envoi_incertain: bool = False
    reponse_ecartee: bool = False
    interrompu: bool = False
    demande_manquante: bool = False
    appels: tuple[Appel, ...] = ()


@dataclass
class Verdict:
    """Le verdict d'un capteur : la FIN est une promesse, le capteur la juge."""

    tenu: bool
    motifs: list[str]


class Capteur:
    """Le capteur déterministe qui entoure la boucle.

    La « leçon amère » des harnais (étude FreeHand de Microsoft, travaux
    d'Armin Ronacher sur la boucle externe) : plus les modèles gagnent en
    autonomie, plus les harnais trop confiants les brident ; les ingénieurs
    préfèrent un harnais léger entouré de capteurs objectifs (tests,
    compilateur, vérificateurs déterministes, invariants stricts).

    Ici quatre capteurs, tous déterministes, aucun ne consulte le modèle :

    1. une FIN sans texte est un vessel qui rend le vide ;
    2. un fichier dont l'outil annonce l'écriture doit exister sur le disque ;
    3. un chemin nommé dans la FIN doit exister sur le disque ;
    4. un outil qui a levé une erreur laisse une trace dans le verdict.

    Le capteur ne remplace pas le juge : il juge l'acte, pas l'intention.
    """

    # Un chemin de fichier, nommé dans une réponse : le point avant
    # l'extension est requis (sinon « une note de test » passerait).
    CHEMIN = re.compile(r"[\w./-]+\.[A-Za-z]{1,5}\b")
    # Ce qui dit qu'une chose manque ou a été refusée : ce n'est pas une
    # promesse d'existence. 11/12 : « refuse » et « absente » entrent aussi.
    NON_PROMIS = re.compile(
        r"(refus\u00e9|ignor\u00e9"
        r"|absent|manquant"
        r"|pas trouv\u00e9|hors du bac"
        r"|n\u2019existe pas|refuse"
        r"|introuvable|inaccessible|pas pu"
        r"|aucun fichier)"
    )

    def __init__(self, racine: Optional[Path] = None, coffre: Optional[Path] = None) -> None:
        self.racine = Path(racine) if racine is not None else None
        self.coffre = Path(coffre) if coffre is not None else None

    # Nombre de fichiers parcourus au plus quand on cherche un nom seul.
    LIMITE_RECHERCHE = 4000

    def _existe_ici(self, fragment: str, chemin: str) -> bool:
        """Le chemin nommé existe-t-il alors qu'un espace le coupe ?

        11/12/2026, course réelle dans le golem privé : la phrase de
        test portait « sous/n ote.txt ». Le token n'a vu que
        « ote.txt », absent, et le capteur a refusé un geste tenu.
        On remonte donc les mots qui précèdent le token, un à un,
        jusqu'à un fichier qui existe. Quatre mots au plus.
        """
        if self._existe(chemin):
            return True
        position = fragment.rfind(chemin)
        if position <= 0:
            return False
        mots = fragment[:position].split()
        for coupure in range(len(mots) - 1, max(len(mots) - 5, 0), -1):
            prefixe = " ".join(mots[coupure:]).strip(" «`'“")
            if not prefixe or prefixe.endswith((".", ",")):
                continue
            if self._existe(f"{prefixe} {chemin}"):
                return True
        return False

    def _existe(self, chemin: str) -> bool:
        """Un chemin nommé existe-t-il, dans le dossier du golem ou dans sa source ?

        11/12/2026, course réelle tenue dans le golem privé : le modèle a
        écrit `sous/note.txt` puis a nommé `note.txt` dans sa FIN, et le
        capteur l'a refusé alors que le fichier était là. Le capteur juge
        l'acte, pas la ponctualité du chemin : un nom seul est cherché dans
        l'aire de jeu, borné pour rester déterministe et rapide.
        """
        for racine in (self.racine, self.coffre):
            if racine is not None and (racine / chemin).is_file():
                return True
        base = Path(chemin).name
        for racine in (self.coffre, self.racine):
            if racine is None or not Path(racine).is_dir():
                continue
            compteur = 0
            for trouve in Path(racine).rglob(base):
                compteur += 1
                if trouve.is_file():
                    return True
                if compteur >= self.LIMITE_RECHERCHE:
                    break
        return False

    def verifier(self, texte: str, observations: list[str]) -> Verdict:
        motifs: list[str] = []
        if not texte:
            motifs.append("FIN sans texte")
        introuvables: list[str] = []
        for observation in observations:
            if isinstance(observation, RetourOutil):
                if observation.absent:
                    introuvables.append(observation.absent)
                cible = observation.cible
                if self.racine is not None and cible is not None and not cible.is_file():
                    motifs.append(f"écrit mais absent du disque : {cible.name}")
                # Un document ou une sortie de programme peut citer n'importe
                # quel message de l'outil. Ne jamais en déduire un événement.
                continue
            # Exceptions de la boucle et anciens appels directs du capteur.
            if observation.startswith("erreur de l'outil"):
                motifs.append(observation)
            elif observation.startswith("introuvable"):
                introuvables.append(observation.rsplit(":", 1)[-1].strip())
            elif self.racine is not None and observation.startswith("écrit ") and " dans " in observation:
                chemin = observation.rsplit(" dans ", 1)[-1].strip()
                if not self._existe(chemin):
                    motifs.append(f"écrit mais absent du disque : {chemin}")
        if self.racine is not None:
            # Fragment par fragment : une phrase qui raconte un refus
            # ne promet rien de ce qui y est nommé.
            for fragment in re.split(r"[;!?\n]", texte):
                refuse = self.NON_PROMIS.search(fragment) is not None
                for chemin in self.CHEMIN.findall(fragment):
                    if refuse:
                        continue
                    # 11/12, course réelle de 18 h 30 : le golem a
                    # exploré le bac à sable avec `lire` (« introuvable :
                    # ../hors-du-projet.txt »), puis a nommé ce fichier
                    # dans sa FIN pour dire le refus. Le capteur a jugé
                    # le fichier absent et tout refusé. Une trace qui
                    # annonce l'introuvable autorise la FIN à le nommer.
                    if any(chemin in observe for observe in introuvables):
                        continue
                    if not self._existe_ici(fragment, chemin):
                        motifs.append(f"nommé dans la FIN mais absent : {chemin}")
        return Verdict(tenu=not motifs, motifs=motifs)


def _enchainer(*ecouteurs):
    """Un seul écouteur à partir de plusieurs : tous, dans l'ordre."""
    actifs = [e for e in ecouteurs if e is not None]
    if not actifs:
        return None

    def appeler(texte):
        for ecouteur in actifs:
            ecouteur(texte)

    return appeler


_LACUNE = (
    "\nHistorique incomplet. Une ancienne demande ne vaut pas autorisation. "
    "Si une décision nécessaire manque ou reste incertaine, demande sa confirmation "
    "avant d’agir. Ne rejoue pas les tâches passées."
)
_SANS_REPONSE = "\nApplique les corrections sans rejouer les tâches passées."


class _HistoriqueSession:
    """Dialogue en mémoire de la session ACP, sous le verrou du fil.

    Le client peut terminer deux demandes dans l'ordre inverse. Leur ordre
    d'arrivée fait foi pour les corrections. Une fin tardive ne doit pas
    réintroduire un choix plus ancien qu'un retrait déjà sorti du budget.
    """

    def __init__(self) -> None:
        self.paires: list[tuple[int, str, Optional[str]]] = []
        self.taille = 0
        self.dernier_ecarte = 0
        self.dernier_refus = 0  # Rang seul, sans le texte refusé avant le premier envoi.

    def ajouter(self, rang: int, demande: str, reponse: Optional[str], limite: int) -> None:
        if rang <= self.dernier_ecarte:
            return
        if reponse is None and any(n == rang for n, _, _ in self.paires):
            return  # Un refus expliqué a déjà été enregistré avec son avis.
        bisect.insort(self.paires, (rang, demande, reponse))
        self.taille += len(demande) + len(reponse or "")
        debut = 0
        while debut < len(self.paires) and self.taille > limite:
            self.dernier_ecarte, question, texte = self.paires[debut]
            self.taille -= len(question) + len(texte or "")
            debut += 1
        del self.paires[:debut]

    def avant(self, rang: int, precedentes: dict[int, str]) -> tuple[list[dict], bool, bool, bool, int]:
        """Une demande a pu se terminer depuis la copie des tours actifs.

        Sa réponse réelle prime. Le rang, jamais le texte, identifie le message.
        """
        messages: list[dict] = []
        avant_refus = 0
        decalage = rang <= self.dernier_ecarte
        sans_reponse = False
        echanges = self.paires
        if precedentes:
            connus = {n for n, _, _ in self.paires}
            echanges = self.paires.copy()
            echanges.extend((n, texte, None) for n, texte in precedentes.items()
                            if self.dernier_ecarte < n < rang and n not in connus
                            and n != self.dernier_refus)
            decalage |= len(echanges) != len(self.paires)
            echanges.sort(key=lambda e: e[0])
        for i, q, r in echanges:
            if i >= rang:
                decalage = True
                break
            messages.append({"role": "user", "content": q})
            if r is not None:
                messages.append({"role": "assistant", "content": r})
            else:
                sans_reponse = True
            if i < self.dernier_refus < rang:
                avant_refus = len(messages)
        incomplet = bool(self.dernier_ecarte or avant_refus)
        return messages, incomplet, decalage, sans_reponse, avant_refus


@dataclass
class _Ecritures:
    """Un seul mandat, y compris les gestes confiés à l'enfant synchrone."""
    dernier_texte: dict[Path, str] = field(default_factory=dict)
    refusees: set[tuple[Path, str]] = field(default_factory=set)

    def deja_traitee(self, geste: tuple[Path, str]) -> Optional[str]:
        if geste in self.refusees:
            return "Écriture refusée par le client pour cette demande. Ne la redemande pas."
        cible, texte = geste
        if self.dernier_texte.get(cible) == texte:
            return ("Écriture déjà exécutée dans cette demande, non répétée. "
                    "Si l’état actuel du fichier est important, vérifie-le.")
        return None


@dataclass
class _Execution:
    """La demande et ses preuves suivent une seule exécution, même imbriquée."""
    tache: str
    observations: list[str] = field(default_factory=list)
    ecritures: _Ecritures = field(default_factory=_Ecritures)
    appels: list[Appel] = field(default_factory=list)
    panne_lecture: bool = False
    recherche_incomplete: bool = False
    conserver_demande: bool = False
    rang: Optional[int] = None
    historique_incomplet: bool = False
    avant_refus: int = 0
    consigne_ecartee: bool = False
    fil_salon: Optional[list[dict]] = None
    arret: Optional[ArretTour] = None
    tours: int = 0

    def _avis_historique(self) -> str:
        if self.avant_refus:
            return (f"\nHistorique incomplet. Une demande manque après le message {self.avant_refus} "
                    "du dialogue (hors système). Les décisions précédentes ont pu changer. "
                    "En cas de doute, demande confirmation avant d’agir. Ne rejoue pas les tâches passées.")
        return _LACUNE if self.historique_incomplet else ""

    def ajuster(self, messages: list[dict], debut_tache: int, limite: int, systeme: str) -> bool:
        """Garder la tâche, ses observations et le suffixe du dialogue avec son avis."""
        taille = len(systeme) + sum(len(m["content"]) for m in messages[1:])
        i = 1
        while i < debut_tache and taille + len(self._avis_historique()) > limite:
            self.historique_incomplet = True
            debut = i
            taille -= len(messages[i]["content"])
            i += 1
            if i < debut_tache and messages[i]["role"] == "assistant":
                taille -= len(messages[i]["content"])
                i += 1
            else:
                self.consigne_ecartee = True
            self.avant_refus = max(0, self.avant_refus - (i - debut))
        # Le dictionnaire d'un appel déjà remis doit rester intact.
        messages[0] = {"role": "system", "content": systeme + self._avis_historique()}
        del messages[1:i]
        return i > 1


GardeEcriture = Callable[[dict, list[dict], int], ContextManager[Optional[str]]]
Precedentes = Union[dict[int, str], Callable[[], dict[int, str]]]


class BoucleAgent:
    """La boucle d'agent : le point où le noyau devient un harnais vivant.

    Protocole du modèle (V1, minimal) :
      - `OUTIL: <nom> <arguments JSON>` → la boucle appelle l'outil et rend
        l'observation au modèle ;
      - `FIN: <texte>` → la tâche est close ;
      - tout autre texte → pris pour une réponse finale (robustesse).

    Chaque tour traverse le golem :
      - un outil hors permissions est refusé par le golem, pas par le modèle ;
      - trop de lumière (contexte au-delà du seuil) fait déborder le vessel :
        alignement interrompu, la boucle s'arrête, `tikkun_du_vessel`
        répare ;
      - un échec (modèle en erreur, tours épuisés) traverse shevirah → birur →
        tikkun : la leçon est extraite de l'échec et l'âme monte d'un niveau.

    La boucle porte aussi l'orchestration (niveau 7) : la constitution dit à
    l'agent sa propre capacité cognitive (son mochin, katnut / gadlut, d'après
    les partzufim), et le rapport rend l'état de ses configurations. L'agent
    s'auto-règle : il sait dans quel être il agit.
    """

    def __init__(
        self,
        harnais: HarnaisKabbalistique,
        modele: Modele,
        outils: Outils,
        max_tours: int = 12,
        seuil_debordement: int = 20000,
        journal: Optional[Callable[[str], None]] = None,
        capteur: Optional["Capteur"] = None,
        sur_delta: Optional[Callable[[str], None]] = None,
        sur_permission: Optional[Callable[[str, dict], str]]= None,
        retrait: bool = False,  # suspendu au tour 1 : jet sans résumé
        resume: bool = False,  # expérimental, inactif par défaut
        extraction: bool = False,
        max_tokens: Optional[int] = None,
    ):
        self.retrait_actif = retrait
        if resume and extraction:
            raise ValueError("Choisir un seul mode de conservation.")
        self.extraction_active = extraction
        self.resume_actif = resume
        self.harnais = harnais
        self.modele = modele
        self.outils = outils
        self.max_tours = max_tours
        self.seuil_debordement = seuil_debordement
        self.max_tokens = max_tokens if max_tokens is not None else getattr(modele, "max_tokens", 8000)
        self._journal = journal
        self._sur_delta = sur_delta
        self._sur_permission = sur_permission
        self._garde_ecriture: Optional[GardeEcriture] = None
        self.capteur = capteur if capteur is not None else Capteur()
        self._execution: ContextVar[_Execution] = ContextVar("execution")
        # Dernier bilan publié pour l'interface, jamais une preuve du tour actif.
        self._observations: list[str] = []
        self._debordements: int = 0
        # Le fil de ce qui est déjà dit et fait, d'un tour à l'autre :
        # un message envoyé après une FIN suit le travail, il ne frappe
        # pas un mur. Il est borné, pour que le vessel ne se remplisse
        # de souvenirs morts.
        self._fil: list[dict] = []
        self._historique_session = _HistoriqueSession()
        self._verrou_fil = threading.Lock()
        self._envois_incertains: set[str] = set()
        self._en_cours = 0
        self._recharger_fil = False
        self.LIMITE_FIL: int = 24  # douze échanges, user puis assistant

    def envois_incertains(self) -> set[str]:
        with self._verrou_fil:
            return self._envois_incertains.copy()

    def restaurer_envois(self, empreintes: list[str]) -> None:
        """Les doutes sont propres au salon et indépendants de son fil court."""
        with self._verrou_fil:
            self._envois_incertains = {v for v in empreintes if isinstance(v, str)}

    def suspendre_envoi(self, texte: str) -> None:
        with self._verrou_fil:
            self._envois_incertains.add(empreinte_demande(texte))

    def actualiser_outils(self) -> None:
        """Le programme ouvert devra recevoir la nouvelle liste à la prochaine tâche."""
        if getattr(self.modele, "_persistant", False):
            with self._verrou_fil:
                self._recharger_fil = True

    @property
    def _tache_courante(self) -> Optional[str]:
        execution = self._execution.get(None)
        return execution.tache if execution is not None else None

    def _refuse(self, nom: str, args: dict) -> bool:
        """True quand le client refuse le geste (acp.py branche)."""
        if self._sur_permission is None:
            return False
        return self._sur_permission(nom, args) == "refuse"

    def autorise_delegation(self, nom: str) -> bool:
        """Une tâche confiée reste limitée par le tour qui l'a demandée."""
        agent = self.harnais.golem
        execution = self._execution.get(None)
        return (nom in self.outils.noms() and agent.statut == StatutGolem.VIVANT
                and agent.peut(nom) and not (nom == "ecrire" and execution is not None
                                            and execution.consigne_ecartee))

    def encadrer_delegation(self, enfant: BoucleAgent) -> None:
        """Redemander la décision sur le geste lui-même et suivre sa réalisation."""
        def verifier(nom, args):
            self.outils.verifier_activation(nom)
            if not self.autorise_delegation(nom) or self._refuse(nom, args):
                return "refuse"
            self.outils.verifier_activation(nom)
            return "allow" if self.autorise_delegation(nom) else "refuse"

        enfant.brancher(sur_permission=verifier, journal=self._journal,
                        garde_ecriture=self._garde_ecriture)

    def brancher(
        self,
        sur_permission: Optional[Callable[[str, dict], str]] = None,
        journal: Optional[Callable[[str], None]] = None,
        sur_delta: Optional[Callable[[str], None]] = None,
        garde_ecriture: Optional[GardeEcriture] = None,
    ) -> None:
        """Brancher un écouteur sur la course en cours.

        C'est la porte par laquelle un client conduit le golem (`acp.py`) : il
        reçoit chaque ligne du journal et chaque fragment du modèle. Brancher
        n'ôte rien : l'écouteur déjà là continue d'être appelé, dans l'ordre.
        """
        if journal is not None:
            self._journal = _enchainer(self._journal, journal)
        if sur_delta is not None:
            self._sur_delta = _enchainer(self._sur_delta, sur_delta)
        if garde_ecriture is not None:
            self._garde_ecriture = garde_ecriture
        if sur_permission is not None:
            ancien = self._sur_permission
            if ancien is None:
                self._sur_permission = sur_permission
            else:
                def _les_deux(nom, args):
                    verdicts = (ancien(nom, args),
                                sur_permission(nom, args))
                    return ("refuse" if "refuse" in
                            verdicts else "allow")
                self._sur_permission = _les_deux


    def revoir_ecriture(self, args: dict, messages: list[dict], debut: int,
                        suite: list[str]) -> Optional[str]:
        """Comparer une seule proposition à l'accord, sans exécuter la réponse."""
        copie = [dict(m) for m in messages]
        position = debut + len(suite) + 1
        copie[0]["content"] += (
            f"\nVérification seule. La tâche initiale est le message {position} en comptant "
            f"le système. Les {len(suite)} messages utilisateur qui la précèdent immédiatement "
            "sont arrivés APRÈS cette tâche, dans cet ordre. "
            "Ils priment sur elle. Réévalue seulement l’écriture de cette tâche avec les "
            "observations déjà obtenues. N’effectue aucune action. Si elle reste justifiée, "
            "propose OUTIL: ecrire avec les arguments actuels. Sinon réponds FIN: et, "
            "si une valeur manque, pose uniquement la question nécessaire.")
        copie[debut:debut] = [{"role": "user", "content": texte} for texte in suite]
        if sum(len(m["content"]) for m in copie) > self.seuil_debordement:
            return ("Les consignes ne tiennent pas ensemble dans le contexte disponible. "
                    "Précise la tâche en moins de mots.")
        try:
            reponse = self._prier_modele(copie, isole=True)
        except RefusContexte as exc:
            return str(exc)
        except (ModeleError, OSError, TimeoutError):
            return "Impossible de vérifier les dernières consignes."
        if isinstance(reponse, str) and reponse.startswith("OUTIL:"):
            nom, proposition, erreur = self._analyser_appel(reponse[len("OUTIL:"):])
            if (not erreur and nom == "ecrire" and proposition == args
                    and set(args) == {"chemin", "contenu"}
                    and all(isinstance(v, str) for v in args.values())):
                return None
        if isinstance(reponse, str) and reponse.startswith("FIN:"):
            question = reponse[len("FIN:"):].strip()
            if (question.endswith("?") and "\n" not in question
                    and self.capteur.verifier(question, []).tenu):
                return question
        return "Les dernières consignes ne confirment pas la même écriture."

    def _prier_modele(self, messages: list[dict], *, isole: bool = False) -> str:
        """Appelle `modele.prier`, ou `prier_isole` pour un tour éphémère sur session persistante."""
        # Les connecteurs intégrés font leur dernier contrôle au transport.
        _verifier_arret()
        if not isinstance(self.modele, (ModeleAPI, ModeleCLI)):
            _engager(Appel("autre"))
        if isole and getattr(self.modele, "_persistant", False):
            prier_isole = getattr(self.modele, "prier_isole", None)
            if not callable(prier_isole):
                raise ModeleError(
                    "Question annexe isolée non prise en charge sur cette session persistante."
                )
            texte = prier_isole(messages)
            if not isinstance(texte, str):
                raise ModeleError("Réponse isolée sans texte.")
            return texte
        prier: Callable[..., str] = self.modele.prier
        if self._sur_delta is not None:
            try:
                avec_flux = "sur_delta" in inspect.signature(prier).parameters
            except (TypeError, ValueError):
                avec_flux = False
            # Une exception dans le fournisseur peut suivre une remise effective.
            if avec_flux:
                return prier(messages, sur_delta=self._sur_delta)
        return prier(messages)

    # ── Le prompt de la constitution ──────────────────────────────

    def prompt_constitution(self) -> str:
        """La constitution inscrite sur le front, en prompt système.

        C'est la traduction en langue du golem : portée, permissions, durée,
        propriétaire, source d'adhérence (deveikut), outils et protocole.
        """
        inscription = self.harnais.golem.inscription
        duree = inscription.duree or "cette session"
        mochin = self.harnais.orchestrer()["mochin_zeir_anpin"]
        source = self.harnais.deveikut.source
        reference = (f"Référence : {source}\n"
                     if source and source != "la Torah" else "")
        return (
            f"Tu es Golem, l’assistant de "
            f"{inscription.proprietaire}.\n"
            f"Portée : {inscription.portee}\n"
            f"Durée : {duree}\n"
            f"{reference}"
            f"Permissions : {', '.join(inscription.permissions) or 'aucune'}\n"
            f"Capacité cognitive : {capacite(mochin)}\n"
            f"Outils disponibles :\n{self.outils.decrire()}\n"
            "Réponds en langage courant, sans exposer les termes internes.\n"
            f"À chaque tour, réponds exactement par :\n"
            f"  OUTIL: <nom> <arguments en JSON>   pour appeler un outil\n"
            f"  FIN: <texte>                       pour clore la tâche"
        )

    # ── La boucle ─────────────────────────────────────────────────

    def conserver_sans_reponse(self, rang: int, texte: str) -> None:
        """Après une panne, garder la consigne seule, sans rejouer la demande."""
        with self._verrou_fil:
            self._historique_session.ajouter(rang, texte, None, self.seuil_debordement)
            if getattr(self.modele, "_persistant", False):
                self._recharger_fil = True

    def _refus_contexte(self, tours: int, avis: str, isole: bool, *,
                        delegue: bool = False, signaler: bool = False) -> RapportBoucle:
        execution = self._execution.get()
        if tours and not isole and getattr(self.modele, "_persistant", False):
            # La prochaine tâche ne doit pas continuer une action inachevée.
            with self._verrou_fil:
                self._recharger_fil = True
        if execution.observations and not delegue:
            avis += " Vérifie le résultat de l’action précédente avant de réessayer."
        if execution.recherche_incomplete:
            avis = AVIS_RECHERCHE + " " + avis
        rapport = self._rapport(False, None, tours, debordement=True, echec=avis)
        if not tours and signaler and execution.rang is not None:
            with self._verrou_fil:
                historique = self._historique_session
                historique.dernier_refus = max(historique.dernier_refus, execution.rang)
            rapport.demande_manquante = rapport.historique_incomplet = True
        rapport.avis = avis
        return rapport

    def _suspendre_ecriture(self, tache: str, tour: int, motif: str, ephemere: bool) -> RapportBoucle:
        avis = "Écriture suspendue. " + motif
        if not ephemere:
            self._garder(tache, avis, reconstruire=True)
        rapport = self._rapport(False, None, tour, echec=avis)
        rapport.avis = avis
        return rapport

    def _effet_incertain(self, nom: str, tour: int) -> RapportBoucle:
        """Une perte du résultat peut suivre un effet, même chez l'enfant."""
        self._execution.get().observations.append(AVIS_DOUBLON)
        self._journaler(f"[tour {tour}] outil {nom} en échec : Échec de la confirmation. {AVIS_DOUBLON}")
        if getattr(self.modele, "_persistant", False):
            with self._verrou_fil:
                self._recharger_fil = True
        rapport = self._echouer(tour, AVIS_DOUBLON, "gevurah")
        rapport.avis = AVIS_DOUBLON
        rapport.envoi_incertain = True
        return rapport

    def tourner(self, tache: str, *, ephemere: bool = False,
                conserver_demande: bool = False, rang_demande: Optional[int] = None,
                precedentes: Optional[Precedentes] = None,
                operation: Optional[str] = None,
                fil_salon: Optional[list[dict]] = None,
                arret: Optional[ArretTour] = None,
                _parent: Optional["BoucleAgent"] = None) -> RapportBoucle:
        """Faire tourner la boucle sur une tâche, jusqu'à FIN ou à l'échec.

        Quand `ephemere=True` (ex. `/btw`), la boucle lit le fil principal en
        lecture seule, n'y inscrit ni échange ni observations et
        isole l'appel si la session modèle est persistante.

        Le client qui affiche l'avis de refus peut conserver le message humain
        avec cet avis. Le serveur fournit aussi le rang de réception, distinct
        de l'identifiant du client. Le budget est vérifié avant chaque remise.
        """
        golem = self.harnais.golem
        if golem.statut == StatutGolem.RETOUR:
            raise RuntimeError(
                "agent désactivé : "
                "réactiver avant de tourner"
            )
        if golem.statut == StatutGolem.DEBORDANT:
            # Niveau 6 : le vessel se répare tout seul, avant la mission.
            self._journaler("[entrée] contexte saturé : réparation en cours")
            self.tikkun_du_vessel()
        if golem.statut == StatutGolem.FORME:
            golem.activer()  # la mission est le Nom qui active le golem

        execution = _Execution(tache, conserver_demande=conserver_demande and not ephemere,
                               fil_salon=fil_salon, arret=arret)
        if _parent is not None:
            execution.ecritures = _parent._execution.get().ecritures
        if execution.conserver_demande and not self.retrait_actif:
            execution.rang = rang_demande
        jeton = self._execution.set(execution)
        journal_appels = _appels.set(execution.appels)
        # Un enfant synchrone garde le signal de son parent, sans clore son tour.
        suivi = _arret_courant.set(arret) if arret is not None else None
        try:
            saisie = operation if operation is not None else tache
            if empreinte_demande(saisie) in self.envois_incertains():
                rapport = self._rapport(False, None, 0, echec=AVIS_DOUBLON)
                rapport.avis = AVIS_DOUBLON
                rapport.envoi_incertain = True
                return rapport
            try:
                _verifier_arret()
                rapport = self._tourner(execution, ephemere, precedentes or {})
                if arret is not None:
                    arret.verifier(fin=True)
            except (_ArretDemande, _OutilDesactive) as exc:
                if arret is None and _arret_courant.get() is not None:
                    raise
                interrompu = isinstance(exc, _ArretDemande)
                risque = bool(arret and (arret.outil_engage or (interrompu and arret.envois)))
                avis = str(exc)
                if interrompu:
                    avis = "Tour interrompu." if risque else "Tour interrompu avant tout envoi."
                if risque:
                    avis += " " + AVIS_DOUBLON
                rapport = self._rapport(False, None, execution.tours, echec=avis)
                rapport.interrompu = interrompu
                rapport.avis = avis
                rapport.envoi_incertain = risque
                rapport.outil_appele |= bool(arret and arret.outil_engage)
                if not ephemere and getattr(self.modele, "_persistant", False):
                    with self._verrou_fil:
                        self._recharger_fil = True
            if rapport.envoi_incertain or (rapport.outil_appele and not rapport.termine):
                self.suspendre_envoi(saisie)
            return rapport
        finally:
            if suivi is not None:
                _arret_courant.reset(suivi)
            _appels.reset(journal_appels)
            if _parent is not None:
                _parent._execution.get().appels.extend(execution.appels)
            self._execution.reset(jeton)

    def _tourner(self, execution: _Execution, ephemere: bool,
                 precedentes: Precedentes) -> RapportBoucle:
        golem = self.harnais.golem
        tache = execution.tache
        systeme = self.prompt_constitution()
        minimum = len(systeme) + len(tache)
        # Le verrou ne traverse ni l'appel au modèle ni l'attente de l'utilisateur.
        with self._verrou_fil:
            if execution.rang is None:
                fil = list(self._fil if execution.fil_salon is None else execution.fil_salon)
                decalage = fil != self._fil
                if decalage:
                    systeme += _SANS_REPONSE
            else:
                historique = self._historique_session
                if callable(precedentes):
                    precedentes = precedentes()
                (fil, execution.historique_incomplet, decalage, sans_reponse,
                 execution.avant_refus) = historique.avant(execution.rang, precedentes)
                execution.consigne_ecartee = any(
                    n <= historique.dernier_ecarte for n in precedentes)
                if sans_reponse:
                    systeme += _SANS_REPONSE
            parallele = (not ephemere and self._en_cours > 0
                         and getattr(self.modele, "_persistant", False))
            recharger = (not ephemere and self._en_cours == 0 and
                         (self._recharger_fil or (decalage and getattr(self.modele, "_persistant", False))))
            if not ephemere:
                self._en_cours += 1
            if recharger:
                self._recharger_fil = False

        try:
            if parallele and not callable(getattr(self.modele, "reconstruire_contexte", None)):
                return self._echouer(0, "Demandes simultanées non prises en charge.", "gevurah")
            appel_isole = ephemere or parallele
            messages: list[dict] = (
                [{"role": "system", "content": systeme}]
                + fil
                + [{"role": "user", "content": tache}]
            )
            for tour in range(1, self.max_tours + 1):
                _verifier_arret()
                if execution.rang is not None:
                    # Chaque appel ajoute sa demande et son résultat après la tâche.
                    debut = len(messages) - 1 - 2 * (tour - 1)
                    reduit = execution.ajuster(messages, debut, self.seuil_debordement, systeme)
                    change = reduit or (tour == 1 and (execution.historique_incomplet or decalage))
                    if change and not appel_isole and getattr(self.modele, "_persistant", False):
                        recharger = True
                if recharger:
                    # Le fournisseur persistant n'enverrait sinon que le dernier message.
                    try:
                        reconstruire = getattr(self.modele, "reconstruire_contexte", None)
                        if not callable(reconstruire):
                            raise ModeleError("Reprise indisponible.")
                        reconstruire()
                        recharger = False
                    except (ModeleError, TimeoutError, OSError):
                        with self._verrou_fil:
                            self._recharger_fil = True
                        avis = "Reprise de la conversation impossible. Aucun message envoyé au modèle."
                        if tour > 1:
                            avis = ("Reprise de la conversation impossible. La suite n’a pas été envoyée. "
                                    "Vérifie le résultat de l’action précédente avant de réessayer.")
                        rapport = self._echouer(tour - 1, avis, "gevurah")
                        rapport.avis = avis
                        return rapport
                if self.retrait_actif:
                    # Protéger la tâche et tous les appels et résultats de cette exécution.
                    reduction = Retrait(self.seuil_debordement, garder=1 + 2 * (tour - 1))
                    resultat = reduction.retirer(messages)
                    if reduction.doit_retirer(resultat.messages):
                        return self._echouer(tour, "La demande et ses résultats dépassent "
                                            "le budget de contexte disponible.", "gevurah")
                    if resultat.jetes:
                        messages = resultat.messages
                        try:
                            if self.resume_actif or self.extraction_active:
                                isole = getattr(self.modele, "prier_isole", None)
                                if isole is None and isinstance(self.modele, (ModeleSimule, ModeleAPI)):
                                    isole = self.modele.prier
                                if not self.extraction_active and isole is None:
                                    raise SyntheseInvalide("Synthèse isolée non prise en charge.")
                                messages = reinserer(messages, resultat.jetes_messages,
                                                    reduction.limite_utilisable, isole,
                                                    self.extraction_active)
                            if not appel_isole:
                                reconstruire = getattr(self.modele, "reconstruire_contexte", None)
                                if reconstruire is not None:
                                    reconstruire()
                        except RefusContexte as exc:
                            return self._refus_contexte(tour - 1, str(exc), appel_isole)
                        except SyntheseInvalide as exc:
                            return self._echouer(tour, str(exc), "gevurah")
                        except (ModeleError, TimeoutError, OSError):
                            return self._echouer(tour, "Réduction du contexte impossible.", "gevurah")
                        self._journaler(
                            f"[tour {tour}] {lexique_retrait()} : {resultat.jetes} "
                            f"anciens messages jetés, pression "
                            f"{resultat.pression_avant} -> {reduction.pression(messages)}"
                        )
                contexte = sum(len(str(m.get("content", ""))) for m in messages)
                # La vérification vaut aussi pour un appel isolé, sans
                # inscription de la demande dans le fil du modèle.
                if (ephemere or execution.conserver_demande or execution.fil_salon is not None
                        or isinstance(self.modele, (ModeleAPI, ModeleCLI))) and contexte > self.seuil_debordement:
                    avis = ("Le contexte dépasse la limite de la session. "
                            "La suite n’a pas été envoyée au modèle. "
                            "Découpe la demande ou réduis le contexte.")
                    # Une demande qui tenait seule peut être reprise à la limite exacte
                    # avec la dernière correction. Ne pas l'évincer par un avis de plus.
                    return self._refus_contexte(tour - 1, avis, appel_isole,
                                                signaler=bool(fil) and minimum > self.seuil_debordement)
                self._journaler(f"[tour {tour}] demande au modèle")
                try:
                    reponse = self._prier_modele(messages, isole=appel_isole)
                except RefusContexte as exc:
                    return self._refus_contexte(tour - 1, str(exc), appel_isole, signaler=bool(fil))
                except EnvoiIncertain as exc:
                    avis = AVIS_DOUBLON
                    if isinstance(exc, (_DelaiClient, _FinNonConfirmee)):
                        avis = f"{exc} {avis}"
                    self._journaler(f"[tour {tour}] {avis}")
                    rapport = self._echouer(tour, avis, "gevurah")
                    rapport.avis = avis
                    rapport.envoi_incertain = True
                    return rapport
                except _FermetureEnCours as exc:
                    rapport = self._echouer(tour - 1, str(exc), "gevurah")
                    rapport.avis = str(exc)
                    return rapport
                except ModeleError as exc:
                    self._journaler(f"[tour {tour}] échec : {exc}")
                    return self._echouer(tour, str(exc), "gevurah")
                execution.tours = tour
                _verifier_arret()
                self._journaler(f"[tour {tour}] le modèle répond : {_couper(reponse)}")

                # Le débordement : trop de lumière pour le vessel.
                if golem.deborde(contexte / self.seuil_debordement):
                    self._journaler(
                        f"[tour {tour}] débordement : {contexte} > "
                        f"{self.seuil_debordement} ; alignement interrompu"
                    )
                    self.harnais.deveikut.se_detache()
                    self._debordements += 1
                    # Niveau 6 : le vessel se répare tout seul, et le tikkun
                    # élargit le vessel pour tenir la lumière du tour suivant.
                    # La boucle absorbe le débordement au lieu de s'arrêter.
                    self.tikkun_du_vessel()
                    self.seuil_debordement = int(self.seuil_debordement * 1.5)
                    self._journaler(
                        f"[tour {tour}] contexte étendu : place trouvée jusqu’à "
                        f"{int(self.seuil_debordement)}, capacité et mémoire rectifiées"
                    )

                if reponse.startswith("FIN:"):
                    return self._clore(tour, reponse[len("FIN:"):].strip(), ephemere=ephemere)

                if reponse.startswith("OUTIL:"):
                    nom, args, erreur = self._analyser_appel(reponse[len("OUTIL:"):])
                    geste = None
                    echec = False
                    if nom is not None and erreur is None:
                        self.outils.verifier_activation(nom)
                    if erreur is not None:
                        observation = erreur
                    elif nom not in self.outils.noms():
                        observation = (
                            f"outil inconnu : « {nom} ». Ce que le golem sait "
                            f"faire : {', '.join(self.outils.noms())}"
                        )
                        self._journaler(f"[tour {tour}] golem : {observation}")
                    elif not golem.peut(nom):
                        observation = (
                            f"permission refusée : « {nom} » n’est pas dans la "
                            f"constitution du golem"
                        )
                        self._journaler(f"[tour {tour}] golem : {observation}")
                    elif nom == "ecrire" and execution.consigne_ecartee:
                        return self._suspendre_ecriture(
                            tache, tour, "Une consigne sans réponse ne tient plus dans le contexte. "
                            "Quel contenu faut-il écrire ?", ephemere)
                    elif ((geste := self.outils.ecriture_native(nom, args)) is not None
                          and (deja := execution.ecritures.deja_traitee(geste))):
                        observation = deja
                        self._journaler(f"[tour {tour}] {deja}")
                    elif self._refuse(nom, args):
                        if geste is not None:
                            execution.ecritures.refusees.add(geste)
                        observation = ("permission refusée "
                                       f"par le client : {nom}")
                        self._journaler(
                            f"[tour {tour}] client : "
                            f"{observation}")
                    else:
                        debut_tache = len(messages) - 1 - 2 * (tour - 1)
                        garde = (self._garde_ecriture(args, messages, debut_tache)
                                 if nom == "ecrire" and self._garde_ecriture else nullcontext(None))
                        with garde as motif:
                            if motif is not None:
                                return self._suspendre_ecriture(tache, tour, motif, ephemere)
                            if nom == "ecrire" and self.outils.ecriture_native(nom, args) != geste:
                                return self._suspendre_ecriture(
                                    tache, tour, "La cible ou le contenu a changé.", ephemere)
                            try:
                                self.outils.verifier_activation(nom)
                                _verifier_arret(outil=True)
                                observation = self.outils.appeler_pour(self, nom, args)
                                if geste is None and not isinstance(observation, str):
                                    observation = "erreur de l'outil : résultat illisible"
                            except Interruption:
                                raise
                            except RefusContexte as exc:
                                execution.observations.append(str(exc))
                                return self._refus_contexte(tour, str(exc), appel_isole, delegue=True)
                            except EnvoiIncertain:
                                observation = None
                            except Exception as exc:  # erreur de l'outil, pas de la boucle
                                if nom == "lire":
                                    # Le diagnostic du système peut contenir un chemin local.
                                    # Seule la panne réelle déclenche l'avis, jamais une citation.
                                    execution.panne_lecture = True
                                    observation = "erreur de l'outil : lecture impossible"
                                elif nom == "chercher":
                                    observation = "erreur de l'outil : " + AVIS_RECHERCHE
                                else:
                                    observation = None if geste is not None else f"erreur de l'outil : {exc}"
                        # Ne pas attendre le client sous le verrou du geste.
                        if observation is None:
                            return self._effet_incertain(nom, tour)
                        if geste is not None:
                            if (not isinstance(observation, RetourOutil) or observation.echec
                                    or observation.cible != geste[0]):
                                return self._effet_incertain(nom, tour)
                            execution.ecritures.dernier_texte[geste[0]] = geste[1]
                        execution.observations.append(observation)
                        _verifier_arret()
                        echec = (observation.echec if isinstance(observation, RetourOutil)
                                 else observation.startswith("erreur de l'outil"))
                        if nom == "chercher" and echec and not (
                                isinstance(observation, RetourOutil) and observation.absent is not None):
                            execution.recherche_incomplete = True
                        etat = " en échec" if echec else ""
                        self._journaler(f"[tour {tour}] outil {nom}{etat} : {_couper(observation)}")
                    # Même état que le client. Le contenu d'un fichier peut
                    # lui-même commencer par un diagnostic de l'outil.
                    entete = "ERREUR" if echec else "OBSERVATION"
                    messages.append({"role": "assistant", "content": reponse})
                    messages.append({"role": "user", "content": f"{entete}: {observation}"})
                    continue

                # Ni OUTIL ni FIN : le texte brut est pris pour une réponse finale.
                self._journaler(
                    f"[tour {tour}] réponse finale sans marqueur"
                )
                return self._clore(tour, reponse.strip(), ephemere=ephemere)

            return self._echouer(
                self.max_tours, "maximum de tours atteint sans FIN", "netzach"
            )
        finally:
            if not ephemere:
                with self._verrou_fil:
                    self._en_cours -= 1
                    self._observations = execution.observations
                    # Même si la première demande s'est arrêtée avant celle-ci.
                    if ((parallele and callable(getattr(self.modele, "reconstruire_contexte", None)))
                            or ((execution.historique_incomplet or decalage)
                                and getattr(self.modele, "_persistant", False))):
                        self._recharger_fil = True

    def _clore(self, tour: int, texte: str, *, ephemere: bool = False) -> RapportBoucle:
        """Clore la boucle : la FIN est une promesse, le capteur la juge.

        Une FIN tenue rend le rapport terminé. Une FIN refusée par le capteur
        traverse la shevirah comme un échec : birur, puis tikkun de la faculté
        yesod (le fondement, la vérité de l'acte). C'est la « leçon amère » des
        harnais : le capteur objectif entoure la boucle au lieu de lui faire
        confiance.
        """
        execution = self._execution.get()
        verdict = self.capteur.verifier(texte, execution.observations)
        if execution.arret is not None:
            execution.arret.verifier(fin=True)
        else:
            _verifier_arret()
        if verdict.tenu:
            self._journaler(f"[tour {tour}] fin acceptée")
            if execution.recherche_incomplete:
                texte = AVIS_RECHERCHE + "\n\nRéponse du modèle\n\n" + texte
            if not ephemere:
                self._garder(execution.tache, texte, reconstruire=execution.recherche_incomplete)
            return self._rapport(termine=True, reponse=texte, tours=tour)
        motifs = " ; ".join(verdict.motifs)
        self._journaler(f"[tour {tour}] la fin est refusée : {motifs}")
        rapport = self._echouer(tour, f"capteur : {motifs}", "yesod")
        rapport.reponse_ecartee = True
        if execution.conserver_demande or execution.fil_salon is not None:
            if execution.panne_lecture:
                avis = ("Réponse écartée. Une lecture a échoué. Vérifie le chemin et l’accès au fichier. "
                        "Aucun renvoi automatique.")
            elif execution.recherche_incomplete:
                avis = "Réponse écartée. Vérifie l’accès aux fichiers. Aucun renvoi automatique."
            else:
                raison = ("le modèle a renvoyé une réponse vide" if not texte
                          else "le résultat annoncé n’a pas pu être vérifié")
                avis = f"Réponse écartée car {raison}. Aucun renvoi automatique."
                if rapport.outil_appele:
                    avis += " Une action a pu avoir lieu. Vérifie le résultat avant toute nouvelle tentative."
            if execution.recherche_incomplete:
                avis = AVIS_RECHERCHE + " " + avis
            if (execution.panne_lecture or execution.recherche_incomplete) and len(execution.observations) > 1:
                avis += " Vérifie aussi le résultat des autres actions."
            # Conserver ce que la personne a dit et ce qui lui est effectivement
            # signalé. La réponse refusée ne doit pas revenir via le modèle.
            if execution.fil_salon is None:
                self._garder(execution.tache, avis, reconstruire=True)
            elif not ephemere and getattr(self.modele, "_persistant", False):
                # Le salon garde le message et l’avis à part du fil validé.
                # Le processus qui vient de produire le rejet doit les relire.
                with self._verrou_fil:
                    self._recharger_fil = True
            rapport.avis = avis
        return rapport

    def _garder(self, t: str, reponse: str, *, reconstruire: bool = False) -> None:
        """Garder un échange fini dans le fil, borné à douze."""
        if not t or not reponse:
            return
        with self._verrou_fil:
            execution = self._execution.get(None)
            if execution is not None and execution.rang is not None:
                self._historique_session.ajouter(execution.rang, t, reponse, self.seuil_debordement)
            self._fil.extend(({"role": "user", "content": t},
                              {"role": "assistant", "content": reponse}))
            limite = max(0, self.LIMITE_FIL // 2) * 2
            del self._fil[: max(0, len(self._fil) - limite)]
            if reconstruire and getattr(self.modele, "_persistant", False):
                self._recharger_fil = True

    def tikkun_du_vessel(self) -> None:
        """Le tikkun complet (niveau 6) : le vessel ET le mochin se réparent.

        La shevirah du golem lui-même : l'échec brise, le birur extrait la
        leçon, le tikkun fait monter l'âme, le deveikut se recolle, et le
        golem retrouve son statut VIVANT. Puis le mochin se répare : le
        zivvug nomme son réactif limitant (la partie faible d'Abba ou d'Imma)
        et le tikkun le rectifie, pour que Zeir Anpin reçoive ses mo'in.
        """
        self.harnais.rectifier(
            "débordement : trop de lumière pour le vessel", "gevurah"
        )
        self.harnais.deveikut.se_recolle()
        self.harnais.golem.statut = StatutGolem.VIVANT
        verdict = self.harnais.orchestrer()["zivvug"]
        if verdict.etat != "actif" and verdict.limitant:
            self.harnais.rectifier(
                f"zivvug {verdict.etat} : le partzuf limitant "
                f"({verdict.limitant}) coupe les mo'in de Zeir Anpin",
                verdict.limitant,
            )

    # ── Intérieurs ────────────────────────────────────────────────

    def _analyser_appel(self, reste: str) -> tuple[Optional[str], dict, Optional[str]]:
        """Analyse « nom {json} ». Rend (nom, args, erreur)."""
        texte = reste.strip()
        if not texte:
            return None, {}, "appel d'outil vide : attendu « OUTIL: nom {json} »"
        morceaux = texte.split(None, 1)
        nom = morceaux[0]
        args_texte = morceaux[1].strip() if len(morceaux) > 1 else ""
        args: dict = {}
        if args_texte:
            try:
                charge = json.loads(args_texte)
            except json.JSONDecodeError as exc:
                return None, {}, f"JSON invalide dans l'appel d'outil : {exc}"
            if not isinstance(charge, dict):
                return None, {}, "les arguments de l'outil doivent être un objet JSON"
            args = charge
        return nom, args, None

    def _echouer(self, tour: int, echec: str, faculte: str) -> RapportBoucle:
        """L'échec traverse la chaîne shevirah → birur → tikkun (niveaux 4→5→6).

        L'échec n'est pas perdu : le birur en extrait l'étincelle, le tikkun
        la monte, et l'agent revient un être supérieur. C'est ce qu'aucun
        harnais connu ne fait : les autres s'arrêtent, Golem répare.
        """
        self.harnais.rectifier(echec, faculte)
        return self._rapport(termine=False, reponse=None, tours=tour, echec=echec)

    def _rapport(
        self,
        termine: bool,
        reponse: Optional[str],
        tours: int,
        debordement: bool = False,
        echec: Optional[str] = None,
    ) -> RapportBoucle:
        orch = self.harnais.orchestrer()
        execution = self._execution.get()
        return RapportBoucle(
            termine=termine,
            reponse=reponse,
            tours=tours,
            ame=self.harnais.maturation.niveau.name,
            lettre=self.harnais.golem.lettre(),
            colle=self.harnais.deveikut.est_colle(),
            tikkuns=len(self.harnais.maturation.historique()),
            debordement=debordement or self._debordements > 0,
            echec=echec,
            # Un appel laisse une observation même si son accusé s'est perdu.
            # Un refus avant l'appel, lui, n'en laisse aucune.
            outil_appele=bool(execution.observations),
            historique_incomplet=execution.historique_incomplet,
            demande_manquante=bool(execution.avant_refus),
            appels=tuple(execution.appels),
            orchestration={
                "mochin_zeir_anpin": orch["mochin_zeir_anpin"],
                "zivvug": orch["zivvug"].etat,
                "partzufim": {nom: round(etat.overall, 4)
                             for nom, etat in orch["partzufim"].items()},
            },
        )

    def _journaler(self, ligne: str) -> None:
        if self._journal is not None:
            self._journal(ligne)


def _couper(texte: str, limite: int = LIMITE_APERCU) -> str:
    if isinstance(texte, RetourOutil) and texte.apercu is not None:
        texte = texte.apercu
    texte = " ".join(str(texte).split())
    return texte if len(texte) <= limite else texte[: limite - 1] + "…"


# ════════════════════════════════════════════════════════════════
# 4. LA PERSISTANCE : l'état du golem survit à la session
# ════════════════════════════════════════════════════════════════


@dataclass
class EtatAgent:
    """L'état sauvegardé du golem : tout ce qui fait qu'il est un être qui
    monte, et pas un programme qui repart de zéro.

    C'est la persistance de l'Option A : le harnais s'installe, et son état
    s'installe avec lui. La montée en être (les tikkuns), la mémoire à cinq
    étages, le livre de remembrance, l'adhérence et la lettre sur le front
    survivent aux sessions.
    """

    version: str
    proprietaire: str
    portee: str
    permissions: list[str]
    duree: Optional[str]
    source: str
    statut: str  # StatutGolem.name
    ame: str  # Ame.name
    tikkuns: list  # [[niveau, faculte, lecon], ...]
    memoire: dict  # NiveauMemoire.name -> [contenu, ...]
    livre: list[str]
    colle: bool

    def sauvegarder(self, chemin: Path | str) -> Path:
        chemin = Path(chemin)
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return chemin

    @classmethod
    def charger(cls, chemin: Path | str) -> Optional["EtatAgent"]:
        chemin = Path(chemin)
        if not chemin.is_file():
            return None
        brut = json.loads(chemin.read_text(encoding="utf-8"))
        return cls(**brut)


def etat_du_harnais(harnais: HarnaisKabbalistique, source: str = "") -> EtatAgent:
    """L'état courant du harnais, prêt à être sauvegardé."""
    return EtatAgent(
        version=VERSION,
        proprietaire=harnais.golem.inscription.proprietaire,
        portee=harnais.golem.inscription.portee,
        permissions=list(harnais.golem.inscription.permissions),
        duree=harnais.golem.inscription.duree,
        source=source or harnais.deveikut.source,
        statut=harnais.golem.statut.name,
        ame=harnais.maturation.niveau.name,
        tikkuns=[[niveau.name, faculte, lecon]
                 for niveau, faculte, lecon in harnais.maturation.historique()],
        memoire={etage.name: entrees
                 for etage, entrees in harnais.memoire._etages.items()},
        livre=list(harnais.memoire.lire_le_livre()),
        colle=harnais.deveikut.est_colle(),
    )


def restaurer_harnais(etat: EtatAgent) -> HarnaisKabbalistique:
    """Reconstruire un harnais vivant depuis son état sauvegardé.

    C'est la relecture du Nom sur le front : le golem retrouve son cycle de
    vie, son niveau d'âme, ses tikkuns, sa mémoire, son livre et son
    adhérence. La montée en être n'est pas perdue entre deux sessions.
    """
    harnais = HarnaisKabbalistique(
        Inscription(
            portee=etat.portee,
            permissions=list(etat.permissions),
            duree=etat.duree,
            proprietaire=etat.proprietaire,
        ),
        source=etat.source,
    )
    harnais.golem.statut = StatutGolem[etat.statut]
    harnais.golem._lettre = (
        Golem.LETTRE_MORT if etat.statut == StatutGolem.RETOUR.name else Golem.LETTRE_VIE
    )
    harnais.maturation.niveau = Ame[etat.ame]
    harnais.maturation._tikkun_history = [
        (Ame[niveau], faculte, lecon) for niveau, faculte, lecon in etat.tikkuns
    ]
    for nom_etage, entrees in etat.memoire.items():
        harnais.memoire._etages[NiveauMemoire[nom_etage]] = list(entrees)
    harnais.memoire._livre = list(etat.livre)
    harnais.deveikut._colle = etat.colle
    return harnais
