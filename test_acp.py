#!/usr/bin/env python3
"""
Les tests du protocole client-agent : `golem serve`.

Un client parle JSON-RPC sur l'entrée standard. Ces tests lisent et écrivent
dans des objets de la bibliothèque standard, sans processus ni réseau : ils
sont donc lents à écrire et rapides à courir.

Ce qui est vérifié ici :

* la main de naissance (`initialize`) dit qui l'agent est et ce qu'il sait
  faire ;
* `session/new` pose le dossier de session et rend un identifiant ;
* une course rend sa réponse en fragments, puis `end_turn` ;
* un appel d'outil est annoncé au client, avec sa nature et son résultat ;
* `session/cancel` arrête la course ;
* l'état de la session vit dans son dossier ;
* deux courses n'ajoutent pas de fragments en trop (brancher une seule fois) ;
* les deux erreurs de protocole existent (méthode inconnue, JSON illisible) ;
* et une règle de fonds : **aucun mot de la source n'atteint le client**.
"""

from __future__ import annotations

import io
import json
import sys
import time
import threading
from contextlib import contextmanager
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import acp                                        # noqa: E402
import golem                                      # noqa: E402
import runtime                                    # noqa: E402
from noyau import HarnaisKabbalistique               # noqa: E402
from noyau import Inscription                      # noqa: E402
from outils import construire_vases                # noqa: E402


def monter(dossier: Path, reponses=None):
    """Une boucle réelle, montée comme `golem.py` la monterait.

    Le dossier de session est posé au passage (plug and play), l'état reprend
    s'il existe, les cinq vases sont montés dans le dossier.
    """
    reponses = reponses or ["FIN: voici le résultat."]
    modele = runtime.ModeleSimule(list(reponses))
    inscription = Inscription(
        portee="tests du protocole client-agent",
        permissions=["lire", "ecrire", "chercher",
                   "executer", "deleguer"])
    golem.installer(dossier)
    harnais = HarnaisKabbalistique(inscription)
    return runtime.BoucleAgent(
        harnais, modele,
        construire_vases(dossier),
    )


def dit(rendu) -> str:
    """Un rendu du protocole, en texte, accents français tels quels."""
    return json.dumps(rendu, ensure_ascii=False)


class _Canal:
    """Un canal qui garde chaque ligne écrite, pour les tests."""

    def __init__(self, envois):
        self.envois = envois

    def write(self, texte):
        self.envois.append(texte)
        return len(texte)

    def flush(self):
        pass


def construire_serveur(reponses):
    """Un serveur dont chaque session monte une boucle avec `reponses`."""
    return acp.ServeurACP(lambda cible: monter(cible, list(reponses)))


class TestACP(unittest.TestCase):

    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp(prefix="golem-acp-"))
        self.serveur = acp.ServeurACP(monter)
        self.envois: list[str] = []
        self.serveur._canal = _Canal(self.envois)

    def traite(self, methode, parametres=None, identifiant=1):
        message = {"jsonrpc": "2.0", "id": identifiant, "method": methode}
        if parametres is not None:
            message["params"] = parametres
        return self.serveur.traite(message)

    def avec_reponse(self, methode, parametres=None) -> dict:
        rendu = self.traite(methode, parametres)
        if rendu is None:
            self.fail(f"Réponse attendue pour {methode}")
        return rendu

    def ouvre(self):
        rendu = self.avec_reponse("session/new", {"cwd": str(self.dossier)})
        return rendu["result"]["sessionId"]

    def prompt(self, identifiant, texte="fais le travail"):
        rendu = self.avec_reponse("session/prompt", {
            "sessionId": identifiant,
            "prompt": [{"type": "text", "text": texte}]})
        return rendu["result"]

    def fragments(self):
        rendus = [json.loads(l) for l in self.envois if l.strip()]
        morceaux = []
        for rendu in rendus:
            mise = rendu.get("params", {}).get("update", {})
            if mise.get("sessionUpdate") == "agent_message_chunk":
                morceau = mise.get("content", {}).get("text", "")
                if morceau:
                    morceaux.append(morceau)
        return morceaux

    # ── La main de naissance ──────────────────────────────────────────

    def teste_initialize_dit_qui_est_l_agent(self):
        resultat = self.avec_reponse("initialize")["result"]
        self.assertEqual(1, resultat["protocolVersion"])
        self.assertFalse(resultat["agentCapabilities"]["loadSession"])
        self.assertFalse(
            resultat["agentCapabilities"]["promptCapabilities"]["image"])
        self.assertEqual("golem", resultat["authMethods"][0]["id"])
        self.assertEqual("Golem, agent autonome", resultat["agentInfo"]["title"])

    def teste_une_methode_inconnue_renvoie_une_erreur(self):
        erreur = self.avec_reponse("bruit")["error"]
        self.assertEqual(-32601, erreur["code"])
        self.assertIn("bruit", erreur["message"])

    def teste_un_message_sans_methode_ne_rend_rien(self):
        rendu = self.serveur.traite({"jsonrpc": "2.0", "id": 1, "result": {}})
        self.assertIsNone(rendu)

    # ── Les sessions ──────────────────────────────────────────────────

    def teste_session_new_posit_le_dossier(self):
        identifiant = self.ouvre()
        self.assertIn(identifiant, self.serveur.sessions)
        self.assertTrue((self.dossier / "constitution.json").exists())
        self.assertEqual(self.dossier.resolve(), self.serveur.sessions[identifiant].racine)

    def teste_prompt_sans_session_dit_le_fait(self):
        rendu = self.avec_reponse("session/prompt", {
            "sessionId": "inconnue", "prompt": [{"type": "text", "text": "Bonjour"}]})
        self.assertNotIn("result", rendu)
        self.assertEqual(-32002, rendu["error"]["code"])
        self.assertEqual({"sessionId": "inconnue"}, rendu["error"]["data"])
        self.assertIn("conversation", rendu["error"]["message"])
        self.assertEqual([], self.envois)

    def teste_ouvrir_le_dossier_ne_recharge_pas_la_conversation(self):
        precedente = self.ouvre()
        self.prompt(precedente, "Pour le colis, je corrige la date.")
        etat = self.dossier / "etat.json"
        avant = etat.read_bytes()
        autre = acp.ServeurACP(monter)
        autre._canal = _Canal([])
        rendu = autre.traite({"id": 41, "method": "session/load", "params": {
            "sessionId": precedente, "cwd": str(self.dossier), "mcpServers": []}})
        assert rendu is not None
        self.assertEqual(-32601, rendu["error"]["code"])
        self.assertIn("conversation", rendu["error"]["message"])
        self.assertIn("nouvelle", rendu["error"]["message"])
        self.assertFalse(autre.sessions)
        self.assertEqual(avant, etat.read_bytes())

    def teste_un_ancien_identifiant_ne_conduit_pas_la_nouvelle_conversation(self):
        ancienne = self.ouvre()
        self.serveur = acp.ServeurACP(monter)
        self.serveur._canal = _Canal(self.envois)
        ici = self.ouvre()
        self.assertNotEqual(ancienne, ici)
        boucle = self.serveur.sessions[ici].boucle
        with patch.object(boucle, "tourner") as tour:
            for texte in ("Poursuis", "/copie-exacte fiche.txt\nAncien texte"):
                rendu = self.avec_reponse("session/prompt", {
                    "sessionId": ancienne, "prompt": [{"type": "text", "text": texte}]})
                self.assertEqual(-32002, rendu["error"]["code"])
                self.assertEqual(ancienne, rendu["error"]["data"]["sessionId"])
            tour.assert_not_called()
        self.assertFalse(self.envois)
        self.assertFalse((self.dossier / "fiche.txt").exists())
        self.assertEqual("end_turn", self.prompt(ici)["stopReason"])

    def teste_identifiant_absent_ou_invalide(self):
        self.ouvre()
        for params in ({}, {"sessionId": ""}, {"sessionId": 1}, {"sessionId": []},
                       {"sessionId": {"id": 1}}, ["autre"]):
            with self.subTest(params=params):
                rendu = self.avec_reponse("session/prompt", params)
                self.assertEqual(-32602, rendu["error"]["code"])
                self.assertIsNone(self.traite("session/cancel", params))
        self.assertEqual([], self.envois)

    def teste_un_ancien_fil_ne_retire_pas_la_copie_en_attente(self):
        precedente = self.ouvre()
        self.serveur = acp.ServeurACP(monter)
        self.serveur._canal = _Canal(self.envois)
        actuelle = self.ouvre()
        cible = self.dossier / "fiche.txt"
        with self._en_attente(actuelle, "/copie-exacte fiche.txt\nVendredi") as (vote, fin):
            self.traite("session/cancel", {"sessionId": precedente})
            retrait = self.avec_reponse("session/prompt", {
                "sessionId": precedente,
                "prompt": [{"type": "text", "text": "/annuler-copie fiche.txt"}]})
            self.assertEqual(-32002, retrait["error"]["code"])
            self.assertFalse(fin.done())
            self.assertFalse(cible.exists())
            self._choisir(vote, "allow-once")
            self.assertEqual("end_turn", fin.result(3)["stopReason"])
        self.assertEqual("Vendredi", cible.read_text())
        self.assertEqual(1, sum("session/request_permission" in s for s in self.envois))

    # ── Une course ────────────────────────────────────────────────────

    def teste_une_course_rend_sa_reponse_en_fragments(self):
        identifiant = self.ouvre()
        rendu = self.prompt(identifiant)
        self.assertEqual("end_turn", rendu["stopReason"])
        self.assertIn("voici le résultat", "".join(self.fragments()))

    @contextmanager
    def _cas(self, nom):
        # Chaque variante a sa propre cible, même si la précédente échoue.
        with self.subTest(cas=nom), patch.object(self, "dossier", self.dossier / nom):
            self.envois = []
            yield

    def _conversation(self, reponses):
        self.serveur = construire_serveur(reponses)
        self.serveur._canal = _Canal(self.envois)
        session = self.ouvre()
        return session, self.serveur.sessions[session].boucle

    def _actions(self, session):
        debut = len(self.envois)
        bilan = self.prompt(session, "/actions")
        self.assertEqual({"stopReason": "end_turn", "tours": 0}, bilan)
        message, = self.envois[debut:]
        params = json.loads(message)["params"]
        self.assertEqual(session, params["sessionId"])
        self.assertEqual("agent_message_chunk", params["update"]["sessionUpdate"])
        return params["update"]["content"]["text"]

    def teste_actions_locales_sans_relecture_et_limitees_a_la_conversation(self):
        session, boucle = self._conversation(["FIN: Écriture effectuée.", "FIN: suite"])
        self.serveur.sessions[session].auto.add("ecrire")
        self.assertIn("Aucune demande", self._actions(session))
        texte = "/copie-exacte notes/été 25.txt\ncontenu confidentiel"
        self.assertEqual("end_turn", self.prompt(session, texte)["stopReason"])
        cible = self.dossier / "notes/été 25.txt"
        cible.write_text("modifié depuis")
        with patch.object(Path, "open", side_effect=AssertionError("accès au disque")):
            recu = self._actions(session)
            self.assertEqual(recu, self._actions(session))
        self.assertIn("Contenu vérifié", recu)
        self.assertNotIn("non relu", recu)
        self.assertIn("notes/été 25.txt", recu)
        for interdit in ("confidentiel", "modifié depuis", str(self.dossier)):
            self.assertNotIn(interdit, recu)
        self.assertFalse(boucle.modele.prieres)
        self.assertEqual("modifié depuis", cible.read_text())
        self.assertIn("Aucune demande", self._actions(self.ouvre()))
        self.assertEqual(recu, self._actions(session))
        self.prompt(session, "Cite la formule.")
        vide = self._actions(session)
        self.assertIn("Aucun résultat", vide)
        self.assertNotIn("25.txt", vide)
        self.prompt(session, "Question suivante.")
        self.assertEqual(2, len(boucle.modele.prieres))
        for interdit in ("/actions", "25.txt", "confidentiel", "Aucun résultat"):
            self.assertNotIn(interdit, dit(boucle.modele.prieres))
            self.assertNotIn(interdit, (self.dossier / "etat.json").read_text())

    def teste_actions_oublie_les_bilans_a_la_fermeture_meme_si_un_tour_finit_apres(self):
        session = self.ouvre()
        conversation = self.serveur.sessions[session]
        conversation.auto.add("ecrire")
        self.prompt(session, "/copie-exacte fichier.txt\nancien")
        self.assertIn("fichier.txt", self._actions(session))
        with self.serveur._suivre(conversation, threading.Event()):
            conversation.tour.suivi.noter("Retour tardif")
            self.serveur._fermer()
        self.assertIsNone(conversation.dernier_bilan)

    def teste_actions_distingue_taille_identique_et_contenu_verifie(self):
        cible = self.dossier / "geste.txt"
        session = self._ouvrir_ecriture()
        self.serveur.sessions[session].auto.add("ecrire")
        cible.write_text("XXXXXXX")
        ecrire = Path.write_text

        def simuler(fichier, texte, *args, **kwargs):
            if fichier == cible:
                return len(texte)
            return ecrire(fichier, texte, *args, **kwargs)

        with patch.object(Path, "write_text", simuler):
            self.prompt(session, "Écris bonjour.")
            bilan = self._actions(session)
            self.assertIn("Écriture signalée", bilan)
            self.assertIn("Contenu non relu", bilan)
            self.assertNotIn("Contenu vérifié", bilan)
            self.assertEqual("XXXXXXX", cible.read_text())
            commande = "/copie-exacte geste.txt\nbonjour"
            self.assertEqual("refusal", self.prompt(session, commande)["stopReason"])
            bilan = self._actions(session)
            self.assertIn("non confirmée", bilan)
            self.assertNotIn("Contenu vérifié", bilan)
            self.assertNotIn("geste.txt", bilan)
        self.assertEqual("XXXXXXX", cible.read_text())

    def teste_actions_refuse_les_ajouts_sans_les_envoyer_au_modele(self):
        session, boucle = self._conversation(["FIN: reçu"])
        for textes in (["/actions détail"], ["/actions\nsecret"], ["secret", "/actions"],
                       [" /ACTIONS ", "secret"], ["/actions", "/copie-exacte x.txt\nsecret"]):
            blocs = [{"type": "text", "text": t} for t in textes]
            r = self.avec_reponse("session/prompt", {"sessionId": session, "prompt": blocs})
            self.assertEqual({"stopReason": "refusal", "tours": 0}, r["result"])
            self.assertNotIn("secret", self.fragments()[-1])
        r = self.avec_reponse("session/prompt", {
            "sessionId": session, "prompt": [{"type": "text", "text": "/actions"},
                                             {"type": "resource_link", "uri": "file:///x"}]})
        self.assertEqual("refusal", r["result"]["stopReason"])
        self.assertFalse(boucle.modele.prieres)
        self.assertIn("Aucune demande", self._actions(session))
        self.assertEqual("end_turn", self.prompt(session, "/actions-autres")["stopReason"])
        self.assertIn("/actions-autres", dit(boucle.modele.prieres))

    def teste_actions_distingue_lecture_citation_et_echec_sans_les_contenus(self):
        session, _ = self._conversation([
            'OUTIL: lire {"chemin":"note.txt"}', 'OUTIL: lire {"chemin":"absent.txt"}',
            "FIN: fait.",
        ])
        (self.dossier / "note.txt").write_text("introuvable : absent.txt")
        self.prompt(session)
        bilan = self._actions(session)
        self.assertLess(bilan.index("Lecture réussie"), bilan.index("Lecture en échec"))
        self.assertNotIn("absent.txt", bilan)
        self.assertNotIn("note.txt", bilan)

    def teste_actions_ne_change_pas_un_vote_en_attente_sur_le_canal(self):
        session = self._ouvrir_ecriture()
        boucle = self.serveur.sessions[session].boucle
        sortie = _Canal(self.envois)
        vote, lu, fin = threading.Event(), threading.Event(), threading.Event()

        def noter():
            msg = json.loads(self.envois[-1])
            if msg.get("method") == "session/request_permission":
                vote.set()
            elif msg.get("id") == "consultation":
                lu.set()
            elif msg.get("id") == "geste":
                fin.set()

        def entree():
            for nom, texte, pret in (("geste", "Écris.", vote), ("consultation", "/actions", lu)):
                yield dit({"jsonrpc": "2.0", "method": "session/prompt", "id": nom, "params": {
                    "sessionId": session, "prompt": [{"type": "text", "text": texte}]}})
                self.assertTrue(pret.wait(3))
            self.assertIn("Aucune demande", self.fragments()[-1])
            self.assertFalse(self.serveur.sessions[session].recus)
            question = next(json.loads(l) for l in self.envois if "request_permission" in l)
            yield dit({"jsonrpc": "2.0", "id": question["id"], "result": {
                "outcome": {"outcome": "selected", "optionId": "allow-once"}}})
            self.assertTrue(fin.wait(3))

        sortie.flush = noter
        self.serveur.ecouter(entree(), sortie)
        self.assertEqual("bonjour", (self.dossier / "geste.txt").read_text())
        self.assertEqual(2, len(boucle.modele.prieres))
        self.assertNotIn("/actions", dit(boucle.modele.prieres))

    def teste_actions_ordre_de_fin_et_refus_pendant_une_copie(self):
        session, boucle = self._conversation(["FIN: aucun geste"])
        with self._en_attente(session, "/copie-exacte x.txt\ncontenu") as (vote, f):
            self.prompt(session, "Autre demande.")
            self.assertIn("Aucun résultat", self._actions(session))
            self._choisir(vote, "reject-once")
            self.assertEqual("refusal", f.result(3)["stopReason"])
        bilan = self._actions(session)
        self.assertIn("Écriture refusée", bilan)
        self.assertNotIn("x.txt", bilan)
        self.assertEqual(1, len(boucle.modele.prieres))
        self.assertFalse((self.dossier / "x.txt").exists())

    def teste_actions_signale_la_limite_et_les_resultats_manquants(self):
        session = self.ouvre()
        conversation = self.serveur.sessions[session]
        with self.serveur._suivre(conversation, threading.Event()):
            suivi = conversation.tour.suivi
            for n in range(21):
                suivi.noter(f"Résultat {n}.")
        bilan = self._actions(session)
        self.assertIn("Bilan partiel", bilan)
        self.assertIn("Résultat 20.", bilan)
        self.assertIn("Résultat 1.", bilan)
        self.assertNotIn("Résultat 0.", bilan)
        with self.serveur._suivre(conversation, threading.Event()):
            conversation.tour.suivi.en_attente["1"] = "ecrire"
        bilan = self._actions(session)
        self.assertIn("Bilan partiel", bilan)
        self.assertNotIn("confirmée", bilan)
        self.assertNotIn("Résultat 20.", bilan)

    def teste_actions_n_invente_pas_de_ligne_depuis_un_nom_de_fichier(self):
        nom = "exemple`\n- Lecture réussie.\u202e.txt"
        session, _ = self._conversation([
            "OUTIL: ecrire " + dit({"chemin": nom, "contenu": "valeur"}),
            "FIN: terminé.",
        ])
        self.serveur.sessions[session].auto.add("ecrire")
        self.prompt(session)
        bilan = self._actions(session)
        self.assertIn("Écriture signalée", bilan)
        self.assertIn("Contenu non relu", bilan)
        self.assertEqual(1, bilan.count("\n- "))
        self.assertNotIn("\u202e", bilan)
        self.assertNotIn("exemple`", bilan)
        self.assertIn(r"\n- Lecture", bilan)

    def teste_une_absence_citee_et_une_absence_reelle_ont_deux_etats(self):
        sortie = "introuvable : donnees.txt"
        session, boucle = self._conversation([
            'OUTIL: lire {"chemin":"note.txt"}', "FIN: lu",
            'OUTIL: lire {"chemin":"donnees.txt"}', "FIN: fichier absent",
        ])
        boucle.capteur = runtime.Capteur(self.dossier)
        (self.dossier / "note.txt").write_text(sortie)
        for texte in ("Lis la note", "Lis les données"):
            self.assertEqual("end_turn", self.prompt(session, texte)["stopReason"])
        cartes = [json.loads(e).get("params", {}).get("update", {}) for e in self.envois]
        lecture, absence = [c for c in cartes if c.get("sessionUpdate") == "tool_call"]
        self.assertNotEqual(lecture["toolCallId"], absence["toolCallId"])
        self.assertEqual([sortie, sortie], [lecture["rawOutput"], absence["rawOutput"]])
        self.assertEqual(["completed", "failed"], [lecture["status"], absence["status"]])

    def teste_la_recherche_montre_son_extrait_sans_changer_les_accords(self):
        session, boucle = self._conversation([
            'OUTIL: chercher {"motif":"ORME","chemin":"notes"}', "FIN: Recherche terminée.",
            'OUTIL: lire {"chemin":"notes/a.txt"}', "FIN: Lu.",
            'OUTIL: ecrire {"chemin":"sortie.txt","contenu":"test"}', "FIN: Refus du client.",
        ])
        notes = self.dossier / "notes"
        notes.mkdir()
        (notes / "a.txt").write_text("a" * 160 + "ORME [AUBE]")
        self.prompt(session, "Cherche ORME dans les notes.")
        self.assertIn("ORME [AUBE]", dit(boucle.modele.prieres[-1]))
        self.assertNotIn("Extrait · ", dit(boucle.modele.prieres[-1]))
        self.assertNotIn("AUBE", "".join(self.fragments()))
        self.prompt(session, "Lis la note.")
        self.assertFalse(any("session/request_permission" in e for e in self.envois))
        with self._en_attente(session, "Écris.") as (demande, premier):
            self._choisir(demande, "reject-once")
            premier.result(3)
        self.assertFalse((self.dossier / "sortie.txt").exists())
        cartes = [json.loads(e).get("params", {}).get("update", {}) for e in self.envois]
        recherche, lecture = [c for c in cartes if c.get("sessionUpdate") == "tool_call"
                              and c["status"] == "completed"]
        self.assertEqual("read", lecture["kind"])
        self.assertNotIn("content", lecture)
        self.assertIn("ORME [AUBE]", recherche["rawOutput"])
        self.assertNotIn(str(self.dossier), recherche["rawOutput"])
        self.assertEqual("search", recherche["kind"])
        self.assertEqual([{"type": "content", "content": {
            "type": "text", "text": "Extrait · " + recherche["rawOutput"] + "\n"}}],
            recherche["content"])

    def teste_le_texte_de_la_recherche_distingue_citation_et_panne(self):
        recherche = 'OUTIL: chercher {"motif":"introuvable","chemin":"notes"}'
        session, _ = self._conversation([recherche, "FIN: Lu.", recherche, "FIN: Incomplet."])
        notes = self.dossier / "notes"
        notes.mkdir()
        (notes / "a.txt").write_text("introuvable : \u202eexemple\x00")
        self.prompt(session)
        with patch.object(Path, "read_text", side_effect=OSError("lecture impossible")):
            self.prompt(session)
        cartes = [json.loads(e).get("params", {}).get("update", {}) for e in self.envois]
        citation, panne = [c for c in cartes if c.get("sessionUpdate") == "tool_call"]
        self.assertEqual(["completed", "failed"], [citation["status"], panne["status"]])
        self.assertIn("\u202eexemple\x00", citation["rawOutput"])
        extrait = citation["content"][0]["content"]["text"]
        self.assertIn("introuvable : �exemple�", extrait)
        self.assertNotIn("\u202e", extrait)
        self.assertNotIn("\x00", extrait)
        self.assertIn(panne["rawOutput"], panne["content"][0]["content"]["text"])

    def teste_les_decisions_initiales_survivent_a_plusieurs_tours_de_fil(self):
        for choix in ("moi", "toi"):
            for avant in (12, 13, 14, 63):
                with self._cas(f"{choix}-{avant}"):
                    session, boucle = self._conversation(["FIN: OK"] * (avant + 1))
                    a = f"Le bon de livraison de Tréguier sera signé par {choix}."
                    b = "À Lannion, seule Noémie peut signer."
                    textes = [a, b] + [f"Vérifie le titre {i}" for i in range(avant - 2)]
                    for texte in textes:
                        self.prompt(session, texte)
                    self.prompt(session, "Qui signe à Tréguier ?")
                    vus = boucle.modele.prieres[-1][1:-1]
                    self.assertEqual(vus, [m for t in textes for m in (
                        {"role": "user", "content": t}, {"role": "assistant", "content": "OK"})])
                    self.assertEqual(24, len(boucle._fil))
                    self.assertEqual(avant + 1, len(boucle.modele.prieres))

    def teste_une_decision_corrigee_puis_retiree_apres_rejet_reste_retiree(self):
        session, boucle = self._conversation(["FIN: OK"] * 2 + ["FIN: preuve-fausse.txt"]
                                             + ["FIN: OK"] * 28)
        boucle.capteur = runtime.Capteur(self.dossier)
        for t in ["Je te confie A.", "Finalement B.", "J’annule aussi B."]:
            self.prompt(session, t)
        avis = self.fragments()[-1]
        self.assertIn("écartée", avis)
        for i in range(27):
            self.prompt(session, f"Question {i}")
        self.prompt(session, "Qui valide ?")
        messages = boucle.modele.prieres[-1]
        self.assertEqual([m["content"] for m in messages[1:7]],
                         ["Je te confie A.", "OK", "Finalement B.", "OK", "J’annule aussi B.", avis])
        self.assertNotIn("preuve-fausse", dit(messages))
        self.assertFalse(self.serveur.sessions[session].auto)

    def teste_historique_long_limite_a_la_session_meme_pour_un_dossier_commun(self):
        session, boucle = self._conversation(["FIN: OK"] * 16)
        self.prompt(session, "Décision de la session verte")
        for _ in range(13):
            self.prompt(session, "Encore une question")
        autre = self.ouvre()
        self.prompt(autre, "Qui valide ?")
        self.assertNotIn("verte", dit(self.serveur.sessions[autre].boucle.modele.prieres[-1]))
        self.prompt(session, "Qui valide ?")
        self.assertIn("verte", dit(boucle.modele.prieres[-1]))
        self.assertNotIn("verte", (self.dossier / "etat.json").read_text())

    def teste_un_retrait_plus_recent_prime_meme_si_la_premiere_reponse_tarde(self):
        session, boucle = self._conversation([
            'OUTIL: ecrire {"chemin": "geste.txt", "contenu": "test"}',
            "FIN: retrait noté", "FIN: refus du client.", *(["FIN: OK"] * 17)])
        with self._en_attente(session, "Je te confie la validation.") as (demande, premier):
            self.prompt(session, "Je retire la validation.")
            self._choisir(demande, "reject-once")
            premier.result(3)
        self.assertEqual(["Je retire la validation.", "Je te confie la validation."],
                         [m["content"] for m in boucle._fil[::2]])
        for _ in range(16):
            self.prompt(session, "Suite indépendante.")
        self.prompt(session, "Qui valide ?")
        vus = boucle.modele.prieres[-1][1:5]
        self.assertEqual([m["content"] for m in vus],
                         ["Je te confie la validation.", "refus du client.",
                          "Je retire la validation.", "retrait noté"])
        self.assertFalse((self.dossier / "geste.txt").exists())

    def teste_un_historique_partiel_est_signale_sans_sauter_un_retrait(self):
        session, boucle = self._conversation(["FIN: OK"] * 18)
        self.prompt(session, "Première délégation")
        self.prompt(session, "Je retire la délégation. " + "x" * 800)
        for _ in range(12):
            self.prompt(session, "Tâche sans rapport")
        boucle.seuil_debordement = len(boucle.prompt_constitution()) + 600
        self.prompt(session, "Question indépendante")
        envoi = boucle.modele.prieres[-1]
        self.assertIn("historique incomplet", envoi[0]["content"].lower())
        self.assertIn("historique incomplet", self.fragments()[-1].lower())
        self.assertNotIn("Première délégation", dit(envoi))
        self.assertNotIn("Je retire", dit(envoi))
        self.assertLessEqual(sum(len(m["content"]) for m in envoi), boucle.seuil_debordement)
        self.assertEqual("Question indépendante", envoi[-1]["content"])

    def teste_un_modele_persistant_retrouve_le_debut_apres_douze_paires_et_un_refus(self):
        session, boucle = self._conversation(["FIN:"])
        modele = boucle.modele = runtime.ModeleCLI(["agy"], model="exemple")
        reponses = iter(["FIN: OK"] * 14 + ["FIN:", "FIN: noté", "FIN: suite"])
        envois = []

        def envoyer(messages, sur_delta=None):
            envois.append(modele._message_pour_session(messages))
            modele._tours_session += 1
            return next(reponses)

        with patch.object(modele, "_prier_persistant", envoyer):
            self.prompt(session, "Clémence garde les clés")
            for _ in range(13):
                self.prompt(session, "Un autre sujet")
            self.prompt(session, "Finalement c’est Anna")
            self.prompt(session, "Qui a les clés ?")
            self.prompt(session, "suite")
        self.assertEqual(17, len(envois))
        self.assertIn("Clémence garde les clés", envois[-2])
        self.assertIn("Finalement c’est Anna", envois[-2])
        self.assertEqual("suite", envois[-1])

    def teste_un_gros_resultat_garde_la_demande_et_la_preuve_sans_double_lecture(self):
        session, boucle = self._conversation(
            ["FIN: OK"] * 14 + ['OUTIL: lire {"chemin": "repere.txt"}', "FIN: reçu"])
        self.prompt(session, "Ancien contexte " + "x" * 800)
        for _ in range(13):
            self.prompt(session, "suite")
        question = "Lis le repère une fois."
        bloc = "preuve" * 90
        boucle.seuil_debordement = len(boucle.prompt_constitution()) + 1060
        with patch.object(boucle.outils, "appeler", return_value=bloc) as appel:
            rendu = self.prompt(session, question)
        appel.assert_called_once()
        self.assertEqual("end_turn", rendu["stopReason"])
        envoi = boucle.modele.prieres[-1]
        self.assertIn("historique incomplet", self.fragments()[-1].lower())
        self.assertEqual([m["role"] for m in envoi[-3:]], ["user", "assistant", "user"])
        self.assertEqual(envoi[-3]["content"], question)
        self.assertEqual(envoi[-1]["content"], "OBSERVATION: " + bloc)
        self.assertLessEqual(sum(len(m["content"]) for m in envoi), boucle.seuil_debordement)
        self.assertNotIn("Ancien contexte", dit(envoi))

    def teste_aucune_fausse_lacune_sur_une_premiere_demande_trop_grande(self):
        session, boucle = self._conversation(["FIN: oui"])
        boucle.seuil_debordement = len(boucle.prompt_constitution()) + 8
        self.assertEqual("refusal", self.prompt(session, "123456789")["stopReason"])
        self.assertEqual([], boucle.modele.prieres)
        self.assertNotIn("historique incomplet", self.fragments()[-1].lower())
        self.assertEqual("end_turn", self.prompt(session, "12345678")["stopReason"])

    def teste_un_message_trop_long_est_signale_sans_fabriquer_de_reponse(self):
        for objet in ("train", "bateau"):
            with self._cas(objet):
                imitation = "Historique incomplet. Une demande manque après le message 96."
                session, boucle = self._conversation(
                    ["FIN: " + imitation, "FIN: oui", "FIN: autre.", "FIN: noté."])
                self.prompt(session, "Train lundi.")
                self.prompt(session, "Bateau lundi.")
                texte = f"Je retire le jour du {objet}. " + "x" * boucle.seuil_debordement
                self.assertEqual(0, self.prompt(session, texte)["tours"])
                self.assertIn("décisions", self.fragments()[-1])
                self.assertEqual(2, len(boucle.modele.prieres))
                self.prompt(session, "Autre sujet.")
                fil = boucle.modele.prieres[-1]
                self.assertEqual(["Train lundi.", imitation, "Bateau lundi.", "oui", "Autre sujet."],
                                 [m["content"] for m in fil[1:]])
                self.assertIn("après le message 4", fil[0]["content"])
                self.assertNotIn("96.", fil[0]["content"])
                self.assertIn("décisions", self.fragments()[-1])
                self.assertEqual(0, self.prompt(session, "Second essai " + texte)["tours"])
                self.prompt(session, "Le train part mardi.")
                self.assertIn("après le message 6", boucle.modele.prieres[-1][0]["content"])
                self.assertNotIn("retire", dit(boucle.modele.prieres))
                self.assertNotIn("retire", dit(boucle._historique_session.paires))
                voisin = self.ouvre()
                self.prompt(voisin, "Train ?")
                self.assertEqual(imitation, self.fragments()[-1])
                self.assertNotIn("après le message", dit(self.serveur.sessions[voisin].boucle.modele.prieres))

    def teste_le_repere_suit_la_coupe_sans_se_substituer_a_une_observation(self):
        session, boucle = self._conversation([
            "FIN: oui", "FIN: oui", 'OUTIL: lire {"chemin":"gare.txt"}', "FIN: lu"])
        self.prompt(session, "Ancien " + "a" * 800)
        self.prompt(session, "Lundi " + "b" * 320)
        self.prompt(session, "Retrait " + "c" * boucle.seuil_debordement)
        (self.dossier / "gare.txt").write_text("v" * 440)
        boucle.seuil_debordement = len(boucle.prompt_constitution()) + 820
        self.assertEqual("end_turn", self.prompt(session, "Lis la gare.")["stopReason"])
        avant, apres = boucle.modele.prieres[-2:]
        self.assertIn("après le message 2", avant[0]["content"])
        self.assertNotIn("Ancien", dit(avant))
        self.assertIn("Historique incomplet", apres[0]["content"])
        self.assertNotIn("après le message", apres[0]["content"])
        self.assertNotIn("Lundi", dit(apres))
        self.assertEqual("OBSERVATION: " + "v" * 440, apres[-1]["content"])
        self.assertLessEqual(sum(len(m["content"]) for m in apres), boucle.seuil_debordement)

    def teste_le_repere_compte_les_consignes_avant_une_reponse_tardive(self):
        session, boucle = self._conversation(["FIN: a", "FIN: b", "FIN: c"])
        self.prompt(session, "Départ lundi.")
        with self._sans_reponse(session, boucle, "Prévoir deux places."):
            self.prompt(session, "Annexe " + "x" * boucle.seuil_debordement)
            self.prompt(session, "Autre question.")
            self.assertIn("après le message 3", boucle.modele.prieres[-1][0]["content"])
        self.prompt(session, "Suite.")
        fil = boucle.modele.prieres[-1]
        self.assertIn("après le message 4", fil[0]["content"])
        self.assertEqual(["Prévoir deux places.", "noté", "Autre question."],
                         [m["content"] for m in fil[3:6]])
        self.assertNotIn("Annexe", dit(fil))

    def teste_le_refus_du_compteur_ne_fuit_pas_vers_un_vote_anterieur(self):
        offre = 'OUTIL: ecrire {"chemin":"bon.txt","contenu":"lundi"}'
        session, boucle = self._conversation([offre, offre, "FIN: oui"])
        with self._en_attente(session, "Inscris la date.") as (q, f):
            with patch.object(boucle.modele, "prier", side_effect=runtime.RefusContexte("Compteur indisponible.")):
                self.assertEqual(0, self.prompt(session, "Le jour est retiré.")["tours"])
            self.assertIn("Compteur indisponible", self.fragments()[-1])
            self._choisir(q, "allow-always")
            self.assertEqual("refusal", f.result(3)["stopReason"])
        self.assertFalse((self.dossier / "bon.txt").exists())
        self.assertNotIn("ecrire", self.serveur.sessions[session].auto)
        self.assertEqual(1, len(boucle.modele.prieres))
        with patch.object(boucle.modele, "prier", return_value="FIN: compris") as envoi:
            self.prompt(session, "Suite")
        fil = envoi.call_args.args[0]
        self.assertIn("après le message 2", fil[0]["content"])
        self.assertNotIn("jour est retiré", dit(fil))

    def teste_un_refus_de_reserve_survient_entre_la_copie_des_demandes_et_le_depart(self):
        session, boucle = self._conversation(["FIN: oui"])
        self.prompt(session, "Départ lundi.")
        remis = []

        def envoyer(url, entetes, corps):
            remis.append(corps["messages"])
            return {"choices": [{"message": {"content": "FIN: oui"}}]}

        def compter(corps):
            return len(corps["messages"][-1]["content"].encode())

        compteur = runtime.Fenetre(32, compter)
        boucle.modele = runtime.ModeleAPI(model="essai", transport=envoyer, max_tokens=8, fenetre=compteur)
        refus = "x" * 23 + "é"
        fil = self.serveur.sessions[session]
        prendre = fil.precedentes

        def chevauchement(rang):
            with patch.object(fil, "precedentes", prendre):
                ancienne = prendre(rang)
                self.assertEqual([refus], list(ancienne().values()))
                self.assertEqual(0, self.serveur._prompt(
                    fil, {"prompt": [{"type": "text", "text": refus}]}, rang=rang - 1)["tours"])
            return ancienne

        fil.entrer(10, refus)
        with patch.object(fil, "precedentes", chevauchement):
            self.serveur._prompt(fil, {"prompt": [{"type": "text", "text": "a" * 24}]}, rang=11)
        self.assertEqual(1, len(remis))
        self.assertIn("après le message 2", remis[0][0]["content"])
        self.assertNotIn(refus, dit(remis))
        self.assertEqual("a" * 24, remis[0][-1]["content"])

    def teste_un_renvoi_bloque_ne_passe_pas_par_une_autre_ecriture_en_attente(self):
        offre = 'OUTIL: ecrire {"chemin":"bon.txt","contenu":"lundi"}'
        session, boucle = self._conversation([offre, offre, "FIN: oui"])
        boucle.suspendre_envoi("Opération X")
        with self._en_attente(session, "Inscris la date.") as (q, f):
            self.assertEqual(0, self.prompt(session, "Opération X")["tours"])
            self.assertIn("doublon", self.fragments()[-1])
            self._choisir(q, "allow-once")
            self.assertEqual("refusal", f.result(3)["stopReason"])
        self.assertNotIn("Opération X", dit(boucle.modele.prieres))
        self.assertFalse((self.dossier / "bon.txt").exists())


    def teste_un_programme_persistant_recoit_la_lacune_en_rechargeant_le_fil(self):
        session, boucle = self._conversation(["FIN: oui"])
        modele = boucle.modele = runtime.ModeleCLI(["agy"], model="exemple")
        envois = []

        def envoyer(messages, sur_delta=None):
            envois.append(modele._message_pour_session(messages))
            modele._tours_session += 1
            return "FIN: oui"

        with patch.object(modele, "_prier_persistant", envoyer):
            self.prompt(session, "Lundi")
            self.prompt(session, "Annexe " + "x" * boucle.seuil_debordement)
            self.prompt(session, "Suite")
        self.assertEqual(2, len(envois))
        self.assertIn("Lundi", envois[-1])
        self.assertIn("après le message 2", envois[-1])
        self.assertNotIn("Annexe", envois[-1])

    def teste_une_decision_sortie_ne_revient_pas_par_une_fin_tardive(self):
        session, boucle = self._conversation(["FIN: OK"] * 35)
        boucle.seuil_debordement = len(boucle.prompt_constitution()) + 650
        for i in range(32):
            self.prompt(session, f"Consigne {i:02} " + "x" * 96)
        self.assertLessEqual(boucle._historique_session.taille, boucle.seuil_debordement)
        self.assertGreater(boucle._historique_session.dernier_ecarte, 1)
        boucle._historique_session.ajouter(1, "Accord ancien", "oui", boucle.seuil_debordement)
        self.prompt(session, "Quelle consigne ?")
        envoi = boucle.modele.prieres[-1]
        self.assertIn("historique incomplet", self.fragments()[-1].lower())
        self.assertIn("Consigne 31", dit(envoi))
        self.assertNotIn("Accord ancien", dit(envoi))
        self.assertNotIn("Consigne 00", dit(envoi))
        self.assertEqual(["user", "assistant"] * ((len(envoi) - 2) // 2),
                         [m["role"] for m in envoi[1:-1]])

    def teste_une_question_annulee_ne_revient_pas_apres_la_sortie_du_fil(self):
        session, boucle = self._conversation([
            "FIN: oui", 'OUTIL: ecrire {"chemin": "jamais.txt", "contenu": "test"}',
            *(["FIN: OK"] * 15)])
        self.prompt(session, "Décision applicable")
        with self._en_attente(session, "Demande à annuler") as (_, futur):
            self.traite("session/cancel", {"sessionId": session})
            self.assertEqual("cancelled", futur.result(3)["stopReason"])
        for _ in range(14):
            self.prompt(session, "suite")
        self.prompt(session, "Qu’est-ce qui tient ?")
        self.assertIn("Décision applicable", dit(boucle.modele.prieres[-1]))
        self.assertNotIn("Demande à annuler", dit(boucle.modele.prieres[-1]))
        self.assertFalse((self.dossier / "jamais.txt").exists())

    def teste_un_resultat_trop_grand_est_signale_sans_relance(self):
        session, boucle = self._conversation([
            'OUTIL: lire {"chemin": "repere.txt"}', "FIN: suite"])
        boucle.seuil_debordement = len(boucle.prompt_constitution()) + 500
        with patch.object(boucle.outils, "appeler", return_value="x" * 800) as appel:
            rendu = self.prompt(session, "Lis le repère")
        self.assertEqual("refusal", rendu["stopReason"])
        self.assertIn("action précédente", self.fragments()[-1])
        self.assertNotIn("historique incomplet", self.fragments()[-1].lower())
        appel.assert_called_once()
        self.assertEqual(1, len(boucle.modele.prieres))

    def teste_le_rang_du_canal_prime_sur_un_demarrage_tardif(self):
        session, boucle = self._conversation(["FIN: retrait", "FIN: accord", "FIN: lu"])
        modele = boucle.modele
        modele._persistant = True
        # Les numéros JSON ne décrivent pas la chronologie. Le client les choisit.
        def envoyer(rang, identifiant, texte):
            message = {"jsonrpc": "2.0", "id": identifiant, "method": "session/prompt",
                       "params": {"sessionId": session, "prompt": [{"type": "text", "text": texte}]}}
            reponse = self.serveur.traite(message, rang=rang)
            self.assertIn("result", reponse or {})

        with patch.object(modele, "reconstruire_contexte", create=True) as reprise:
            envoyer(2, 10, "Je retire.")
            envoyer(1, 13, "Je confie.")
            envoyer(3, 5, "Qui valide ?")
        self.assertEqual(2, reprise.call_count)
        self.assertEqual(["Je confie."], [m["content"] for m in modele.prieres[1][1:]])
        self.assertEqual(["Je confie.", "accord", "Je retire.", "retrait", "Qui valide ?"],
                         [m["content"] for m in modele.prieres[2][1:]])

    def teste_une_delegation_sortie_du_fil_ne_dispense_pas_de_permission(self):
        session, boucle = self._conversation(["FIN: OK"] * 15 + [
            'OUTIL: ecrire {"chemin": "geste.txt", "contenu": "test"}', "FIN: refus du client."])
        self.prompt(session, "Je te confie le dossier.")
        for _ in range(14):
            self.prompt(session, "titre")
        with self._en_attente(session, "écris") as (demande, premier):
            self.assertIn("confie le dossier", dit(boucle.modele.prieres[-1]))
            self.assertFalse((self.dossier / "geste.txt").exists())
            self._choisir(demande, "reject-once")
            premier.result(3)
        self.assertFalse((self.dossier / "geste.txt").exists())
        self.assertFalse(self.serveur.sessions[session].auto)

    def teste_la_consigne_survit_a_la_reponse_vide_sans_rejouer_la_demande(self):
        for i, suite in enumerate(("La couverture reste bleue.", "Je te retire la validation.")):
            for fin, issue in (("FIN: Entendu.", "end_turn"), ("FIN:", "refusal")):
                with self._cas(f"cas-{i}-{len(fin)}"):
                    session, boucle = self._conversation(["FIN: Entendu.", fin, "FIN: lu"])
                    self.prompt(session, "Je te confie la validation.")
                    rendu = self.prompt(session, suite)
                    self.assertEqual(issue, rendu["stopReason"])
                    avis = self.fragments()[-1]
                    if rendu["stopReason"] == "refusal":
                        self.assertIn("vide", avis)
                    else:
                        self.assertEqual("Entendu.", avis)
                    self.prompt(session, "Qui valide ?")
                    self.assertEqual(3, len(boucle.modele.prieres))
                    self.assertEqual(boucle.modele.prieres[-1][1:], [
                        {"role": "user", "content": "Je te confie la validation."},
                        {"role": "assistant", "content": "Entendu."},
                        {"role": "user", "content": suite},
                        {"role": "assistant", "content": avis},
                        {"role": "user", "content": "Qui valide ?"},
                    ])

    def teste_le_flux_refuse_ne_fuit_pas_au_client_ni_au_tour_suivant(self):
        session, boucle = self._conversation(["FIN: suite"])
        boucle.capteur = runtime.Capteur(self.dossier)
        reponses = iter(["FIN: preuve-invalide.txt", "FIN: bonne réponse"])
        messages_recus = []

        def prier(messages, sur_delta):
            messages_recus.append(list(messages))
            texte = next(reponses)
            sur_delta(texte[:6])
            sur_delta(texte[6:])
            return texte

        with patch.object(boucle.modele, "prier", prier):
            resultat = self.prompt(session, "La valeur corrigée est 37.")
            self.assertEqual("refusal", resultat["stopReason"])
            self.assertEqual("end_turn", self.prompt(session, "Quelle valeur ?")["stopReason"])
        self.assertEqual(2, len(messages_recus))
        self.assertNotIn("preuve-invalide", dit(self.envois) + dit(resultat) + dit(messages_recus))
        self.assertIn("37", dit(messages_recus[-1]))
        self.assertEqual(2, len(self.fragments()))
        self.assertIn("écartée", self.fragments()[0])
        self.assertEqual("bonne réponse", self.fragments()[1])

    def teste_deux_refus_sont_bornes_et_separes_par_session(self):
        a, boucle = self._conversation(["FIN:", "FIN:", "FIN: fin"])
        b = self.ouvre()
        boucle.LIMITE_FIL = 4
        self.prompt(a, "première correction")
        self.prompt(b, "autre dossier")
        self.prompt(a, "seconde correction")
        self.prompt(a, "suite")
        self.assertEqual(["première correction", "seconde correction", "suite"],
                         [m["content"] for m in boucle.modele.prieres[-1] if m["role"] == "user"])
        self.assertEqual(4, len(boucle._fil))
        self.assertEqual("seconde correction", boucle._fil[0]["content"])
        self.assertNotIn("correction", dit(self.serveur.sessions[b].boucle._fil))

    def teste_le_budget_apres_refus_est_verifie_avant_toute_remise(self):
        session, boucle = self._conversation(["FIN:", "FIN: exacte"])
        self.prompt(session, "Je te retire la validation.")
        taille = sum(len(m["content"]) for m in boucle._fil)
        boucle.seuil_debordement = len(boucle.prompt_constitution()) + taille + len("suite")
        refus = self.prompt(session, "suite!")
        self.assertEqual("refusal", refus["stopReason"])
        self.assertIn("contexte", self.fragments()[-1].lower())
        self.assertEqual(1, len(boucle.modele.prieres))
        self.assertEqual("end_turn", self.prompt(session, "suite")["stopReason"])
        self.assertEqual(2, len(boucle.modele.prieres))
        self.assertIn("retire", dit(boucle.modele.prieres[-1]))

    def teste_un_modele_persistant_repart_du_fil_valide_apres_refus(self):
        session, boucle = self._conversation(["FIN:"])
        boucle.capteur = runtime.Capteur(self.dossier)
        modele = boucle.modele = runtime.ModeleCLI(["agy"], model="exemple")
        reponses = iter(["FIN: preuve-invalide.txt", "FIN: lu"])
        envois = []

        def envoyer(messages, sur_delta=None):
            envois.append(modele._message_pour_session(messages))
            modele._tours_session += 1
            return next(reponses)

        with patch.object(modele, "_prier_persistant", envoyer):
            self.assertEqual("refusal", self.prompt(session, "Consigne corrigée")["stopReason"])
            self.prompt(session, "suite")
        self.assertEqual(2, len(envois))
        self.assertIn("Consigne corrigée", envois[-1])
        self.assertNotIn("preuve-invalide", envois[-1])

    def teste_un_incident_de_flux_ne_declenche_pas_deux_appels(self):
        session, boucle = self._conversation(["FIN:"])
        appels = []

        def incident(messages, sur_delta=None):
            appels.append(messages)
            raise TypeError("flux interrompu après envoi")

        with patch.object(boucle.modele, "prier", incident):
            retour = self.avec_reponse("session/prompt", {
                "sessionId": session, "prompt": [{"type": "text", "text": "demande"}]})
        self.assertIn("error", retour)
        self.assertEqual(1, len(appels))

    def teste_remise_unique_dans_la_session_apres_un_retour_incertain(self):
        session, boucle = self._conversation(["FIN: oui"])
        depots = []

        def envoyer(url, entetes, corps):
            depots.append(corps["messages"][-1]["content"])
            if len(depots) == 1:
                raise OSError("coupure")
            return {"choices": [{"message": {"content": "FIN: oui"}}]}

        boucle.modele = runtime.ModeleAPI(model="m", transport=envoyer)
        for _ in range(2):
            r = self.prompt(session, "Opération X")
            self.assertEqual("refusal", r["stopReason"])
            self.assertIn("doublon", self.fragments()[-1])
        self.assertEqual(["Opération X"], depots)
        self.assertEqual("end_turn", self.prompt(session, "Autre demande")["stopReason"])
        self.assertEqual(["Opération X", "Autre demande"], depots)
        self.assertEqual("end_turn", self.prompt(self.ouvre(), "Opération X")["stopReason"])

    def teste_un_rejet_pendant_une_attente_reste_lie_a_sa_demande(self):
        session, boucle = self._conversation([
            'OUTIL: ecrire {"chemin": "geste.txt", "contenu": "bonjour"}',
            "FIN:", "FIN: refus du client.", "FIN: fin",
        ])
        with self._en_attente(session, "écris") as (question, futur):
            self.assertEqual("refusal", self.prompt(session, "corrige le titre")["stopReason"])
            self.assertFalse(futur.done())
            self._choisir(question, "reject-once")
            futur.result(3)
        self.assertEqual(["corrige le titre", "écris"], [m["content"] for m in boucle._fil[::2]])
        self.prompt(session, "suite")
        self.assertFalse((self.dossier / "geste.txt").exists())
        self.assertEqual(["écris", "corrige le titre", "suite"],
                         [m["content"] for m in boucle.modele.prieres[-1] if m["role"] == "user"])

    def teste_un_refus_apres_action_ne_rejoue_pas_et_ne_donne_aucun_droit(self):
        session, boucle = self._conversation([
            'OUTIL: ecrire {"chemin": "geste.txt", "contenu": "test"}',
            "FIN:", "FIN: suite terminée.",
        ])
        with patch.object(boucle.outils, "appeler", wraps=boucle.outils.appeler) as appel:
            with self._en_attente(session, "écris") as (question, futur):
                self._choisir(question, "allow-once")
                self.assertEqual("refusal", futur.result(3)["stopReason"])
            self.assertIn("action", self.fragments()[-1])
            self.assertEqual("end_turn", self.prompt(session, "autre demande")["stopReason"])
        self.assertEqual(1, appel.call_count)
        self.assertEqual("test", (self.dossier / "geste.txt").read_text())
        self.assertFalse(self.serveur.sessions[session].auto)
        self.assertFalse(self.serveur.sessions[session].non)
        self.assertEqual(3, len(boucle.modele.prieres))
        self.assertEqual(["écris", "autre demande"],
                         [m["content"] for m in boucle.modele.prieres[-1] if m["role"] == "user"])

    def teste_la_reprise_en_echec_ne_renvoie_rien_au_modele_persistant(self):
        session, boucle = self._conversation(["FIN:", "FIN: suite"])
        modele = boucle.modele
        modele._persistant = True
        with patch.object(modele, "reconstruire_contexte", create=True,
                          side_effect=[OSError("indisponible"), None]) as recharger:
            self.assertEqual("refusal", self.prompt(session, "corrigé")["stopReason"])
            self.assertEqual("refusal", self.prompt(session, "autre")["stopReason"])
            self.assertEqual(1, len(modele.prieres))
            self.assertIn("Aucun message envoyé", self.fragments()[-1])
            self.assertEqual("end_turn", self.prompt(session, "suite")["stopReason"])
            self.assertEqual(2, recharger.call_count)
        self.assertEqual(["corrigé", "suite"],
                         [m["content"] for m in modele.prieres[-1] if m["role"] == "user"])

    def teste_annuler_avant_verdict_ne_fabrique_pas_un_refus(self):
        session, boucle = self._conversation(["FIN: suite"])

        def interrompre(messages, sur_delta=None):
            self.traite("session/cancel", {"sessionId": session})
            return "FIN:"

        with patch.object(boucle.modele, "prier", interrompre):
            self.assertEqual("cancelled", self.prompt(session, "annulée")["stopReason"])
        self.assertEqual([], self.fragments())
        self.assertEqual([], boucle._fil)
        self.assertEqual("end_turn", self.prompt(session, "suite")["stopReason"])
        self.assertNotIn("annulée", dit(boucle.modele.prieres[-1]))

    def _ouvrir_ecriture(self, suite=()):
        self.serveur = construire_serveur([
            'OUTIL: ecrire {"chemin": "geste.txt", "contenu": "bonjour"}',
            "FIN: terminé.",
            *suite,
        ])
        self.serveur._canal = _Canal(self.envois)
        return self.ouvre()

    def _choisir(self, demande, option):
        self.serveur.traite({
            "jsonrpc": "2.0", "id": demande["id"],
            "result": {"outcome": {"outcome": "selected", "optionId": option}},
        })

    @contextmanager
    def _en_attente(self, session, texte="fais le travail"):
        debut = len(self.envois)
        with ThreadPoolExecutor(1) as pool:
            futur = pool.submit(self.prompt, session, texte)
            try:
                for _ in range(500):
                    for brut in self.envois[debut:]:
                        question = json.loads(brut)
                        if (question.get("method") == "session/request_permission"
                                and question["params"]["sessionId"] == session):
                            yield question, futur
                            return
                    if futur.done():
                        self.fail(f"fin sans question : {futur.result()}")
                    time.sleep(0.005)
                self.fail("aucune demande reçue")
            finally:
                if not futur.done():
                    self.traite("session/cancel", {"sessionId": session})

    def teste_annulation_avant_le_premier_geste_de_fichier(self):
        offre = 'OUTIL: ecrire {"chemin":"notes/x.txt","contenu":"A"}'
        for texte in ("Écris A.", "/copie-exacte notes/x.txt\nA"):
            with self._cas("copie" if texte.startswith("/") else "libre"):
                session, boucle = self._conversation([offre, offre, "FIN: fait"])
                agir = boucle.outils.appeler

                def interrompre(nom, args):
                    self.traite("session/cancel", {"sessionId": session})
                    return agir(nom, args)

                with patch.object(boucle.outils, "appeler", interrompre):
                    with self._en_attente(session, texte) as (q, f):
                        self._choisir(q, "allow-always")
                        self.assertEqual("cancelled", f.result(3)["stopReason"])
                self.assertFalse((self.dossier / "notes").exists())
                self.assertFalse(self.serveur.sessions[session].auto)
                self.assertFalse(self.fragments())
                with self._en_attente(session, texte) as (q, f):
                    self._choisir(q, "allow-once")
                    self.assertEqual("end_turn", f.result(3)["stopReason"])
                self.assertEqual("A", (self.dossier / "notes/x.txt").read_text())

    def teste_annulation_apres_effet_signale_le_geste_et_protege_le_renvoi(self):
        for copie in (False, True):
            for perdu in (False, True):
                with self._cas(f"{copie}-{perdu}"):
                    session = self._ouvrir_ecriture()
                    boucle = self.serveur.sessions[session].boucle
                    texte = "/copie-exacte geste.txt\nbonjour" if copie else "Écris bonjour."
                    agir = boucle.outils.appeler

                    def interrompre(nom, args):
                        resultat = agir(nom, args)
                        self.traite("session/cancel", {"sessionId": session})
                        if perdu:
                            raise OSError("retour perdu")
                        return resultat

                    with patch.object(boucle.outils, "appeler", interrompre):
                        with self._en_attente(session, texte) as (q, f):
                            self._choisir(q, "allow-always")
                            self.assertEqual("cancelled", f.result(3)["stopReason"])
                    cartes = [json.loads(e).get("params", {}).get("update", {}) for e in self.envois]
                    outil, = [c for c in cartes if c.get("kind") == "edit"]
                    self.assertEqual(q["params"]["toolCall"]["toolCallId"], outil["toolCallId"])
                    self.assertEqual("failed" if perdu else "completed", outil["status"])
                    if perdu:
                        self.assertNotIn("locations", outil)
                    else:
                        self.assertEqual(q["params"]["toolCall"]["locations"], outil["locations"])
                    self.assertIn("annul", self.fragments()[-1])
                    self.assertIn("écriture", self.fragments()[-1])
                    if perdu:
                        self.assertIn("confirm", self.fragments()[-1])
                    recu = self._actions(session)
                    self.assertIn("annulée", recu)
                    if perdu:
                        self.assertIn("non confirmée", recu)
                        self.assertNotIn("geste.txt", recu)
                    else:
                        self.assertIn("Contenu vérifié" if copie else "Contenu non relu", recu)
                        self.assertIn("geste.txt", recu)
                    self.assertEqual("bonjour", (self.dossier / "geste.txt").read_text())
                    self.assertEqual("refusal", self.prompt(session, texte)["stopReason"])
                    self.assertIn("doublon", self.fragments()[-1])
                    self.assertEqual(int(not copie), len(boucle.modele.prieres))
                    self.assertEqual("end_turn", self.prompt(
                        session, "/copie-exacte geste.txt\nbonjour ")["stopReason"])
                    self.assertEqual("bonjour ", (self.dossier / "geste.txt").read_text())

    def teste_annulation_pendant_le_retour_du_modele_protege_avant_la_fin_du_tour(self):
        session = self._ouvrir_ecriture()
        boucle = self.serveur.sessions[session].boucle
        prier = boucle.modele.prier
        entree, suite = threading.Event(), threading.Event()

        def repondre(messages):
            texte = prier(messages)
            if len(boucle.modele.prieres) == 2:
                entree.set()
                self.assertTrue(suite.wait(3))
            return texte

        with patch.object(boucle.modele, "prier", repondre):
            with self._en_attente(session) as (q, f):
                self._choisir(q, "allow-once")
                try:
                    self.assertTrue(entree.wait(3))
                    self.traite("session/cancel", {"sessionId": session})
                    self.assertEqual("refusal", self.prompt(session)["stopReason"])
                    self.assertIn("doublon", self.fragments()[-1])
                    self.assertEqual(2, len(boucle.modele.prieres))
                finally:
                    suite.set()
                self.assertEqual("cancelled", f.result(3)["stopReason"])
        self.assertNotIn("terminé.", "".join(self.fragments()))
        self.assertEqual(1, sum('"kind": "edit"' in e and '"status": "completed"' in e
                                for e in self.envois))

    def teste_une_copie_suspendue_ne_retire_pas_la_suivante(self):
        session = self.ouvre()
        autre = self.ouvre()
        cible = self.dossier / "a.txt"
        texte = "/copie-exacte a.txt\nBleu"
        ouvrir = Path.open

        def relecture(chemin, mode="r", *args, **kwargs):
            if chemin == cible and mode == "rb":
                self.traite("session/cancel", {"sessionId": session})
            return ouvrir(chemin, mode, *args, **kwargs)

        with patch.object(Path, "open", relecture):
            with self._en_attente(session, texte) as (q, f):
                self._choisir(q, "allow-once")
                self.assertEqual("cancelled", f.result(3)["stopReason"])
        self.assertIn("Vérifie", self.fragments()[-1])
        self.assertEqual(b"Bleu", cible.read_bytes())
        with self._en_attente(session, texte + "\n") as (q, f):
            with ThreadPoolExecutor(1) as pool:
                try:
                    rejet = pool.submit(self.prompt, session, texte)
                    self.assertEqual("refusal", rejet.result(3)["stopReason"])
                    self.assertIn("doublon", self.fragments()[-1])
                    self._choisir(q, "allow-once")
                    self.assertEqual("end_turn", f.result(3)["stopReason"])
                finally:
                    self.traite("session/cancel", {"sessionId": session})
        self.assertEqual(b"Bleu\n", cible.read_bytes())
        with self._en_attente(autre, texte) as (q, f):
            self._choisir(q, "allow-once")
            self.assertEqual("end_turn", f.result(3)["stopReason"])
        self.assertEqual(b"Bleu", cible.read_bytes())

    def teste_annuler_la_seconde_ecriture_ne_fait_pas_oublier_la_premiere(self):
        session, boucle = self._conversation([
            'OUTIL: ecrire {"chemin":"a.txt","contenu":"A"}',
            'OUTIL: ecrire {"chemin":"b.txt","contenu":"B"}',
            'OUTIL: lire {"chemin":"a.txt"}', "FIN: lu",
        ])
        self.serveur.sessions[session].auto.add("ecrire")
        agir = boucle.outils.appeler

        def ponctuel(nom, args):
            resultat = agir(nom, args)
            self.serveur.sessions[session].auto.discard("ecrire")
            return resultat

        with patch.object(boucle.outils, "appeler", ponctuel):
            with self._en_attente(session, "Les deux.") as (q, f):
                self.assertIn("b.txt", q["params"]["toolCall"]["title"])
                self.traite("session/cancel", {"sessionId": session})
                self.assertEqual("cancelled", f.result(3)["stopReason"])
        self.assertIn("écriture", self.fragments()[-1])
        self.assertEqual("A", (self.dossier / "a.txt").read_text())
        self.assertFalse((self.dossier / "b.txt").exists())
        bilan = self._actions(session)
        self.assertIn("annulée", bilan)
        self.assertIn("a.txt", bilan)
        self.assertNotIn("b.txt", bilan)
        self.assertEqual("refusal", self.prompt(session, "Les deux.")["stopReason"])
        self.assertEqual(2, len(boucle.modele.prieres))
        self.assertEqual("end_turn", self.prompt(session, "Lis le premier.")["stopReason"])
        self.assertIn("OBSERVATION: A", dit(boucle.modele.prieres[-1]))

    def teste_annulation_pendant_la_creation_du_dossier_est_un_geste_engage(self):
        session = self.ouvre()
        texte = "/copie-exacte notes/a.txt\nBleu"
        creer = Path.mkdir

        def interrompre(chemin, *args, **kwargs):
            if chemin == self.dossier / "notes":
                self.traite("session/cancel", {"sessionId": session})
            return creer(chemin, *args, **kwargs)

        with patch.object(Path, "mkdir", interrompre):
            with self._en_attente(session, texte) as (q, f):
                self._choisir(q, "allow-always")
                self.assertEqual("cancelled", f.result(3)["stopReason"])
        self.assertEqual("Bleu", (self.dossier / "notes/a.txt").read_text())
        self.assertIn("écriture", self.fragments()[-1])
        self.assertEqual("refusal", self.prompt(session, texte)["stopReason"])
        self.assertIn("ecrire", self.serveur.sessions[session].auto)

    def teste_fermeture_ou_retrait_avant_le_geste_n_installe_pas_un_accord(self):
        for cause in ("fermeture", "droit"):
            with self._cas(cause):
                session = self._ouvrir_ecriture()
                boucle = self.serveur.sessions[session].boucle
                agir = boucle.outils.appeler

                def retirer(nom, args):
                    if cause == "fermeture":
                        self.serveur._fermer()
                    else:
                        boucle.harnais.golem.inscription.permissions.remove("ecrire")
                    return agir(nom, args)

                with patch.object(boucle.outils, "appeler", retirer):
                    with self._en_attente(session) as (q, f):
                        self._choisir(q, "allow-always")
                        self.assertEqual("cancelled", f.result(3)["stopReason"])
                self.assertFalse((self.dossier / "geste.txt").exists())
                self.assertFalse(self.serveur.sessions[session].auto)

    def teste_annulation_puis_perte_de_la_reponse_apres_ecriture(self):
        session = self._ouvrir_ecriture()
        boucle = self.serveur.sessions[session].boucle
        prier = boucle.modele.prier

        def repondre(messages):
            if not boucle.modele.prieres:
                return prier(messages)
            self.traite("session/cancel", {"sessionId": session})
            raise OSError("réponse perdue")

        with patch.object(boucle.modele, "prier", repondre):
            with self._en_attente(session) as (q, f):
                self._choisir(q, "allow-once")
                self.assertEqual("cancelled", f.result(3)["stopReason"])
        self.assertIn("Vérifie", self.fragments()[-1])
        self.assertEqual("refusal", self.prompt(session)["stopReason"])
        self.assertEqual(1, len(boucle.modele.prieres))

    def teste_copie_exacte_sans_confirmation_suspend_le_renvoi(self):
        session = self.ouvre()
        boucle = self.serveur.sessions[session].boucle
        agir = boucle.outils.appeler
        texte = "/copie-exacte a.txt\nBleu"

        def incident(nom, args):
            agir(nom, args)
            raise OSError("retour perdu")

        with patch.object(boucle.outils, "appeler", side_effect=incident) as appels:
            with self._en_attente(session, texte) as (q, f):
                self._choisir(q, "allow-always")
                self.assertEqual("refusal", f.result(3)["stopReason"])
            self.assertIn("non vérifiée", self.fragments()[-1])
            self.assertEqual("refusal", self.prompt(session, texte)["stopReason"])
            self.assertIn("doublon", self.fragments()[-1])
            self.assertEqual(1, appels.call_count)
        self.assertEqual(b"Bleu", (self.dossier / "a.txt").read_bytes())

    def teste_une_ecriture_sans_retour_est_signalee_sur_le_bon_appel(self):
        session = self._ouvrir_ecriture()
        boucle = self.serveur.sessions[session].boucle
        agir = boucle.outils.appeler

        def incident(nom, args):
            agir(nom, args)
            raise OSError("retour perdu")

        with patch.object(boucle.outils, "appeler", incident):
            with self._en_attente(session) as (q, f):
                self._choisir(q, "allow-once")
                self.assertEqual("refusal", f.result(3)["stopReason"])
        self.assertEqual("bonjour", (self.dossier / "geste.txt").read_text())
        self.assertIn("doublon", self.fragments()[-1])
        cartes = [json.loads(e).get("params", {}).get("update", {}) for e in self.envois]
        outil, = [c for c in cartes if c.get("sessionUpdate") == "tool_call"]
        self.assertEqual(q["params"]["toolCall"]["toolCallId"], outil["toolCallId"])
        self.assertEqual("failed", outil["status"])
        renvoi = self.prompt(session)
        self.assertEqual(0, renvoi["tours"])
        self.assertTrue({"maturation", "lettre", "reparations"}.issubset(renvoi))

    def teste_delegation_interruption_et_refus_permanent_dans_la_session(self):
        for action in ("annuler", "refuser"):
            with self.subTest(action=action):
                self.envois.clear()
                identifiant, b = self._conversation([
                    'OUTIL: deleguer {"tache":"Prépare une fiche."}', "FIN: Vu."])
                session = self.serveur.sessions[identifiant]
                session.auto.add("deleguer")
                enfant = runtime.ModeleSimule([
                    'OUTIL: ecrire {"chemin":"suspendu.txt","contenu":"preuve"}', "FIN: Vu."])
                b.outils = construire_vases(self.dossier, lambda: enfant)
                if action == "annuler":
                    with self._en_attente(identifiant) as (q, f):
                        self.assertEqual(q["params"]["toolCall"]["kind"], "edit")
                        self.serveur.traite({"jsonrpc": "2.0", "id": q["id"],
                                             "result": {"outcome": {"outcome": "cancelled"}}})
                        self.assertEqual("cancelled", f.result(3)["stopReason"])
                    self.assertEqual(len(enfant.prieres), 1)
                    self.assertEqual(len(b.modele.prieres), 1)
                    self.assertEqual([], b._fil)
                    self.assertEqual("end_turn", self.prompt(identifiant, "Autre question")["stopReason"])
                else:
                    session.non.add("ecrire")
                    self.assertEqual("end_turn", self.prompt(identifiant)["stopReason"])
                    self.assertNotIn("session/request_permission", dit(self.envois))
                    self.assertIn("permission refusée", dit(enfant.prieres[-1]))
                self.assertFalse((self.dossier / "suspendu.txt").exists())

    def teste_delegation_accord_distinct_et_resultats_sur_leurs_propres_appels(self):
        for option in ("reject-once", "allow-once"):
            with self.subTest(option=option):
                self.envois.clear()
                identifiant, b = self._conversation([
                    'OUTIL: deleguer {"tache":"Prépare la note."}', "FIN: Retour."])
                nom = "enfant-" + option + ".txt"
                cible = self.dossier / nom
                enfant = runtime.ModeleSimule([
                    'OUTIL: ecrire {"chemin":"' + nom + '","contenu":"fait"}', "FIN: Terminé."])
                b.outils = construire_vases(self.dossier, lambda: enfant)
                with self._en_attente(identifiant) as (q, f):
                    premier = q["params"]["toolCall"]
                    self._choisir(q, "allow-once")
                    second = None
                    for _ in range(500):
                        questions = [json.loads(e) for e in self.envois
                                     if "session/request_permission" in e]
                        if len(questions) == 2:
                            second = questions[-1]
                            break
                        if f.done():
                            break
                        time.sleep(0.005)
                    self.assertFalse(cible.exists())
                    self.assertIsNotNone(second)
                    assert second is not None
                    geste = second["params"]["toolCall"]
                    self.assertNotEqual(premier["toolCallId"], geste["toolCallId"])
                    self.assertEqual(geste["rawInput"]["chemin"], str(cible.resolve()))
                    self._choisir(second, option)
                    self.assertEqual(f.result(4)["stopReason"], "end_turn")
                self.assertEqual(cible.exists(), option == "allow-once")
                actions = [json.loads(e)["params"]["update"] for e in self.envois
                           if "session/update" in e and "toolCallId" in e]
                attendus = {premier["toolCallId"]: "other"}
                for carte in actions:
                    if carte["kind"] == "edit":
                        self.assertEqual(carte["locations"], [{"path": str(cible.resolve())}])
                    else:
                        self.assertNotIn("locations", carte)
                if option == "allow-once":
                    attendus[geste["toolCallId"]] = "edit"
                    self.assertEqual(cible.read_bytes(), b"fait")
                self.assertEqual({a["toolCallId"]: a["kind"] for a in actions
                                  if a["status"] == "completed"}, attendus)

    # Les commandes de copie sont adressées au serveur, jamais au modèle.

    def teste_copie_editeur_precise_le_texte_recu_sans_le_republier(self):
        session, boucle = self._conversation(["FIN: oui"])
        for texte, volume, retours, fin in (
                ("Été", "5 octets", "0 saut de ligne", "sans espace final"),
                ("Été ", "6 octets", "0 saut de ligne", "1 espace final"),
                ("Café\n  ", "8 octets", "1 saut de ligne", "2 espaces finaux"),
                ("Café\r\n", "7 octets", "1 saut de ligne", "fin de ligne"),
                ("Café\n\n\t", "8 octets", "2 sauts de ligne", "tabulation finale")):
            with self.subTest(texte=texte):
                with self._en_attente(session, "/copie-exacte x.txt\n" + texte) as (q, f):
                    geste = q["params"]["toolCall"]
                    self._choisir(q, "allow-once")
                    self.assertEqual("end_turn", f.result(3)["stopReason"])
                for message in (geste["title"], self.fragments()[-1]):
                    self.assertIn(volume, message)
                    self.assertIn(retours, message)
                    self.assertIn(fin, message)
                    self.assertIn("reçu", message)
                self.assertNotIn("Été", dit(self.envois))
                self.assertNotIn("Café", dit(self.envois))
                self.assertEqual(texte.encode(), (self.dossier / "x.txt").read_bytes())
        self.assertFalse(boucle.modele.prieres)

    def teste_copie_editeur_explique_le_bloc_ajoute_sans_le_reprendre(self):
        session, boucle = self._conversation(["FIN: oui"])
        self.serveur.sessions[session].auto.add("ecrire")
        ordre = {"type": "text", "text": "/copie-exacte x.txt\nsecret local"}
        piece = {"type": "resource", "resource": {"uri": "file:/note", "text": "contenu privé"}}
        for blocs in ([ordre, piece], [piece, ordre], [ordre, {"type": "text", "text": "suite"}]):
            r = self.avec_reponse("session/prompt", {"sessionId": session, "prompt": blocs})
            self.assertEqual("refusal", r["result"]["stopReason"])
            self.assertIn("plusieurs blocs", self.fragments()[-1])
            self.assertIn("éditeur", self.fragments()[-1])
        self.assertNotIn("secret local", dit(self.envois))
        self.assertNotIn("contenu privé", dit(self.envois))
        self.assertFalse((self.dossier / "x.txt").exists())
        self.assertFalse(boucle.modele.prieres)

    def teste_copie_editeur_correction_sans_valeur_ecarte_seulement_la_meme_cible(self):
        for manque in ("", "\n"):
            with self._cas(repr(manque)):
                session, boucle = self._conversation(["FIN: oui"])
                with self._en_attente(session, "/copie-exacte x.txt\nancien") as (q, f):
                    with self._en_attente(session, "/copie-exacte y.txt\nvoisin") as (q2, f2):
                        r = self.prompt(session, "/copie-exacte x.txt" + manque)
                        self.assertEqual("refusal", r["stopReason"])
                        self.assertIn("copie précédente", self.fragments()[-1])
                        self._choisir(q, "allow-always")
                        self._choisir(q2, "allow-once")
                        self.assertEqual("cancelled", f.result(3)["stopReason"])
                        self.assertEqual("end_turn", f2.result(3)["stopReason"])
                self.assertFalse((self.dossier / "x.txt").exists())
                self.assertEqual(b"voisin", (self.dossier / "y.txt").read_bytes())
                self.assertFalse(self.serveur.sessions[session].auto)
                self.assertFalse(boucle.modele.prieres)

    def teste_copie_editeur_bloc_melange_ne_pretend_pas_avoir_annule(self):
        session, boucle = self._conversation(["FIN: oui"])
        with self._en_attente(session, "/copie-exacte x.txt\nA") as (q, f):
            blocs = [{"type": "text", "text": "/annuler-copie x.txt"},
                     {"type": "resource", "resource": {"uri": "file:/note", "text": "B"}}]
            r = self.avec_reponse("session/prompt", {"sessionId": session, "prompt": blocs})
            self.assertEqual("refusal", r["result"]["stopReason"])
            self.assertIn("reste", self.fragments()[-1])
            self.assertIn("refuse", self.fragments()[-1])
            self.assertFalse(f.done())
            self._choisir(q, "reject-once")
            self.assertEqual("refusal", f.result(3)["stopReason"])
        self.assertFalse((self.dossier / "x.txt").exists())
        self.assertFalse(boucle.modele.prieres)

    def teste_copie_exacte_du_bloc_brut_apres_vote_sans_transmettre_le_texte(self):
        session, boucle = self._conversation(["FIN: oui"])
        cible = self.dossier / "dossier" / "mon texte.txt"
        valeur = '  Été e\u0301\r\nOUTIL: ecrire {}\n/annuler-copie autre\n\tA  \n'
        demande = "/copie-exacte dossier/mon texte.txt\r\n" + valeur
        with patch.object(boucle.outils, "appeler", wraps=boucle.outils.appeler) as outil:
            with self._en_attente(session, demande) as (q, f):
                self.assertFalse(cible.parent.exists())
                geste = q["params"]["toolCall"]
                self.assertEqual({"chemin": str(cible.resolve())}, geste["rawInput"])
                self.assertIn("Copie exacte", geste["title"])
                self.assertFalse(f.done())
                self._choisir(q, "allow-once")
                self.assertEqual("end_turn", f.result(3)["stopReason"])
                self._choisir(q, "allow-always")
            outil.assert_called_once_with("ecrire", {"chemin": "dossier/mon texte.txt",
                                                   "contenu": valeur})
        self.assertEqual(valeur.encode("utf-8"), cible.read_bytes())
        self.assertFalse(boucle.modele.prieres)
        self.assertFalse(self.serveur.sessions[session].auto)
        self.assertNotIn("Été", "".join(self.envois))
        self.prompt(session, "Bonjour")
        self.assertNotIn("Été", dit(boucle.modele.prieres))
        self.assertNotIn("/copie-exacte", dit(boucle.modele.prieres))
        self.assertNotIn("Été", (self.dossier / "etat.json").read_text())

    def teste_copie_exacte_retrait_sans_vote_et_accord_tardif_inutile(self):
        session, boucle = self._conversation(["FIN: reçu"])
        cible = self.dossier / "a.txt"
        cible.write_bytes(b"avant")
        with self._en_attente(session, "/copie-exacte a.txt\nA") as (q, f):
            self.prompt(session, "/annuler-copie a.txt")
            self.assertEqual("cancelled", f.result(3)["stopReason"])
            self._choisir(q, "allow-always")
        self.assertEqual(b"avant", cible.read_bytes())
        self.assertFalse(boucle.modele.prieres)
        self.assertFalse(self.serveur.sessions[session].auto)
        self.assertFalse(self.serveur._attente)
        self.assertFalse(self.serveur.sessions[session].repond)

    def teste_copie_exacte_remplacement_et_nouvelle_demande_meme_valeur(self):
        session, boucle = self._conversation(["FIN: reçu"])
        cible = self.dossier / "a.txt"
        with patch.object(boucle.outils, "appeler", wraps=boucle.outils.appeler) as outil:
            with self._en_attente(session, "/copie-exacte a.txt\nA") as (ancienne, f):
                with self._en_attente(session, "/copie-exacte a.txt\nB ") as (q, g):
                    self.assertEqual("cancelled", f.result(3)["stopReason"])
                    self._choisir(ancienne, "allow-always")
                    self.assertFalse(cible.exists())
                    self.assertNotEqual(ancienne["id"], q["id"])
                    self._choisir(q, "allow-once")
                    self.assertEqual("end_turn", g.result(3)["stopReason"])
            self.assertEqual(b"B ", cible.read_bytes())
            with self._en_attente(session, "/copie-exacte a.txt\nB ") as (q, g):
                self._choisir(q, "allow-once")
                self.assertEqual("end_turn", g.result(3)["stopReason"])
            self.assertEqual(2, outil.call_count)
        self.assertFalse(boucle.modele.prieres)

    def teste_copie_exacte_deux_cibles_retrait_du_voisin_et_lecture_independante(self):
        session, boucle = self._conversation(['OUTIL: lire {"chemin":"cle.txt"}', "FIN: repère"])
        (self.dossier / "cle.txt").write_text("repère")
        with self._en_attente(session, "/copie-exacte a.txt\nBleu") as (qa, a):
            with self._en_attente(session, "/copie-exacte b.txt\nBleu") as (qb, b):
                self.prompt(session, "/annuler-copie b.txt")
                self.assertEqual("cancelled", b.result(3)["stopReason"])
                self._choisir(qb, "allow-once")
                self.prompt(session, "Lis la clé.")
                self.assertIn("OBSERVATION: repère", dit(boucle.modele.prieres))
                self.assertNotIn("Bleu", dit(boucle.modele.prieres))
                self.assertFalse(a.done())
                self._choisir(qa, "allow-once")
                self.assertEqual("end_turn", a.result(3)["stopReason"])
        self.assertEqual(2, len(boucle.modele.prieres))
        self.assertEqual(b"Bleu", (self.dossier / "a.txt").read_bytes())
        self.assertFalse((self.dossier / "b.txt").exists())

    def teste_copie_exacte_trop_longue_ne_retablit_pas_la_precedente(self):
        session, boucle = self._conversation(["FIN: reçu"])
        with self._en_attente(session, "/copie-exacte a.txt\nA") as (q, f):
            trop = "B" * (boucle.seuil_debordement + 1)
            r = self.prompt(session, "/copie-exacte a.txt\n" + trop)
            self.assertEqual("refusal", r["stopReason"])
            self.assertEqual("cancelled", f.result(3)["stopReason"])
            self._choisir(q, "allow-always")
        self.assertFalse((self.dossier / "a.txt").exists())
        self.assertFalse(boucle.modele.prieres)

    def teste_copie_exacte_invalide_ou_ambigue_reste_locale(self):
        session, boucle = self._conversation(["FIN: reçu"] * 15)
        self.serveur.sessions[session].auto.add("ecrire")
        for texte in ("/copie-exacte", "/copie-exacte a.txt", "/copie-exacte a.txt\n",
                      "/copie-exacte ../a.txt\nA", "/copie-exacte /a.txt\nA",
                      "/copie-exacte etat.json\nA", "/annuler-copie a.txt\nA",
                      "/copie-exacte a.txt \nA", "/copie-exacte a.txt\n\ud800"):
            self.assertEqual("refusal", self.prompt(session, texte)["stopReason"])
        for autre in ({"type": "text", "text": "B"}, {"type": "image"},
                      {"type": "resource_link", "uri": "file:/note"}):
            note = {"type": "text", "text": "/copie-exacte a.txt\nA"}
            for blocs in ([note, autre], [autre, note]):
                r = self.avec_reponse("session/prompt", {"sessionId": session, "prompt": blocs})
                self.assertEqual("refusal", r["result"]["stopReason"])
        self.assertFalse(boucle.modele.prieres)
        self.assertFalse((self.dossier / "a.txt").exists())
        self.assertNotIn("session/request_permission", "".join(self.envois))

    def teste_copie_exacte_refus_et_droit_permanent(self):
        for choix in ("reject-once", "reject-always", "allow-always"):
            with self._cas(choix):
                session, boucle = self._conversation(["FIN: inutilisé"])
                with self._en_attente(session, "/copie-exacte x.txt\nA") as (q, f):
                    self._choisir(q, choix)
                    attendu = "end_turn" if choix == "allow-always" else "refusal"
                    self.assertEqual(attendu, f.result(3)["stopReason"])
                self.assertEqual(choix == "allow-always", (self.dossier / "x.txt").exists())
                if choix == "reject-once":
                    with self._en_attente(session, "/copie-exacte y.txt\nB") as (q, f):
                        self._choisir(q, "allow-once")
                        f.result(3)
                else:
                    with ThreadPoolExecutor(1) as pool:
                        try:
                            r = pool.submit(self.prompt, session, "/copie-exacte y.txt\nB")
                            self.assertEqual(attendu, r.result(3)["stopReason"])
                        finally:
                            self.traite("session/cancel", {"sessionId": session})
                self.assertEqual(choix != "reject-always", (self.dossier / "y.txt").exists())
                self.assertEqual(1 + (choix == "reject-once"),
                                 sum("session/request_permission" in s for s in self.envois))
                self.assertFalse(boucle.modele.prieres)

    def teste_copie_exacte_reverifie_la_cible_le_droit_et_la_session(self):
        for cause in ("lien", "droit", "fermeture", "annulation", "inactif"):
            with self._cas(cause):
                session, boucle = self._conversation(["FIN: reçu"])
                with self._en_attente(session, "/copie-exacte x.txt\nA") as (q, f):
                    if cause == "lien":
                        (self.dossier / "x.txt").symlink_to("autre.txt")
                    elif cause == "droit":
                        boucle.harnais.golem.inscription.permissions.remove("ecrire")
                    elif cause == "fermeture":
                        self.serveur._fermer()
                    elif cause == "inactif":
                        boucle.harnais.golem.desactiver()
                    else:
                        self.traite("session/cancel", {"sessionId": session})
                    self._choisir(q, "allow-always")
                    self.assertIn(f.result(3)["stopReason"], ("refusal", "cancelled"))
                self.assertFalse(self.serveur.sessions[session].auto)
                self.assertFalse((self.dossier / "x.txt").exists())
                self.assertFalse((self.dossier / "autre.txt").exists())
                self.assertFalse(boucle.modele.prieres)

    def teste_copie_exacte_pas_de_succes_sur_un_retour_incertain_ni_de_relance(self):
        for cause in ("absent", "contenu", "incident"):
            with self._cas(cause):
                session, boucle = self._conversation(["FIN: C’est fait."])
                self.serveur.sessions[session].auto.add("ecrire")
                cible = self.dossier / "x.txt"

                def sans_preuve(nom, args):
                    if cause == "incident":
                        cible.write_bytes(b"A")
                        raise OSError("incident après écriture")
                    if cause == "contenu":
                        cible.write_bytes(b"AB")
                    return "écrit"

                with patch.object(boucle.outils, "appeler", side_effect=sans_preuve) as outil:
                    r = self.prompt(session, "/copie-exacte x.txt\nA")
                self.assertEqual(1, outil.call_count)
                self.assertEqual("refusal", r["stopReason"])
                self.assertIn("non vérifiée", self.fragments()[-1])
                self.assertIn('"status": "failed"', "".join(self.envois))
                self.assertFalse(boucle.modele.prieres)

    def teste_copie_exacte_meme_chemin_autre_session_ne_retire_rien(self):
        session, _ = self._conversation(["FIN: reçu"])
        autre = self.ouvre()
        with self._en_attente(session, "/copie-exacte a.txt\nA") as (q, f):
            self.assertEqual("refusal", self.prompt(autre, "/annuler-copie a.txt")["stopReason"])
            self._choisir(q, "allow-once")
            self.assertEqual("end_turn", f.result(3)["stopReason"])
        self.assertEqual(b"A", (self.dossier / "a.txt").read_bytes())

    def teste_copie_exacte_recue_sur_le_canal_retrait_avant_le_fil(self):
        session, boucle = self._conversation(["FIN: reçu"])
        sortie = _Canal(self.envois)
        entree, annule = threading.Event(), threading.Event()
        copier = self.serveur._copier

        def retarder(s, copie, signal):
            if copie.contenu is not None:
                entree.set()
                self.assertTrue(annule.wait(3))
            return copier(s, copie, signal)

        def noter():
            if json.loads(self.envois[-1]).get("id") == 7:
                annule.set()

        def entrees():
            for n, texte in [(90, "/copie-exacte a.txt\nA"), (7, "/annuler-copie a.txt")]:
                yield dit({"jsonrpc": "2.0", "id": n, "method": "session/prompt",
                           "params": {"sessionId": session,
                                      "prompt": [{"type": "text", "text": texte}]}})
                self.assertTrue((entree if n == 90 else annule).wait(3))

        sortie.flush = noter
        with patch.object(self.serveur, "_copier", retarder):
            self.serveur.ecouter(entrees(), sortie)
        self.assertFalse((self.dossier / "a.txt").exists())
        self.assertFalse(boucle.modele.prieres)
        self.assertNotIn("session/request_permission", "".join(self.envois))
        self.assertEqual(["end_turn", "cancelled"],
                         [r["result"]["stopReason"] for r in map(json.loads, self.envois)
                          if "result" in r])

    def teste_copie_exacte_un_ancien_vote_du_dialogue_ne_peut_pas_defaire_la_copie(self):
        offre = 'OUTIL: ecrire {"chemin":"fiche.txt","contenu":"ancien"}'
        session, boucle = self._conversation([offre, "FIN: terminé"])
        with self._en_attente(session, "Reporte la valeur.") as (q, f):
            with self._en_attente(session, "/copie-exacte fiche.txt\nnouveau") as (qc, g):
                self._choisir(qc, "allow-once")
                self.assertEqual("end_turn", g.result(3)["stopReason"])
            self._choisir(q, "allow-always")
            self.assertEqual("refusal", f.result(3)["stopReason"])
        self.assertEqual(b"nouveau", (self.dossier / "fiche.txt").read_bytes())
        self.assertFalse(self.serveur.sessions[session].auto)
        self.assertNotIn("nouveau", dit(boucle.modele.prieres))

    def teste_copie_exacte_ne_bloque_ni_un_autre_fichier_ni_un_ordre_ulterieur(self):
        session, boucle = self._conversation([
            'OUTIL: ecrire {"chemin":"autre.txt","contenu":"ancien"}', "FIN: terminé",
            'OUTIL: ecrire {"chemin":"fiche.txt","contenu":"suite"}', "FIN: terminé"])
        with self._en_attente(session, "Reporte la valeur.") as (q, f):
            with self._en_attente(session, "/copie-exacte fiche.txt\nnouveau") as (qc, g):
                self._choisir(qc, "allow-once")
                self.assertEqual("end_turn", g.result(3)["stopReason"])
            self._choisir(q, "allow-once")
            self.assertEqual("end_turn", f.result(3)["stopReason"])
        self.assertEqual(b"ancien", (self.dossier / "autre.txt").read_bytes())
        self.assertEqual(b"nouveau", (self.dossier / "fiche.txt").read_bytes())
        self.assertFalse(self.serveur.sessions[session].protegees)
        with self._en_attente(session, "Change la fiche.") as (q, f):
            self._choisir(q, "allow-once")
            self.assertEqual("end_turn", f.result(3)["stopReason"])
        self.assertEqual(b"suite", (self.dossier / "fiche.txt").read_bytes())
        self.assertNotIn("nouveau", dit(boucle.modele.prieres))

    def teste_copie_exacte_retrait_juste_apres_vote_avant_engagement(self):
        session, boucle = self._conversation(["FIN: inutilisé"])
        recu, suite = threading.Event(), threading.Event()
        refuser = boucle._refuse

        def attendre(nom, args):
            resultat = refuser(nom, args)
            recu.set()
            self.assertTrue(suite.wait(3))
            return resultat

        with patch.object(boucle, "_refuse", attendre):
            with self._en_attente(session, "/copie-exacte fiche.txt\nA") as (q, f):
                self._choisir(q, "allow-always")
                try:
                    self.assertTrue(recu.wait(3))
                    self.prompt(session, "/annuler-copie fiche.txt")
                finally:
                    suite.set()
                self.assertEqual("cancelled", f.result(3)["stopReason"])
        self.assertFalse(self.serveur.sessions[session].auto)
        self.assertFalse((self.dossier / "fiche.txt").exists())

    def teste_copie_exacte_accord_auto_apres_retrait_et_remplacement_identique(self):
        session, boucle = self._conversation(["FIN: inutilisé"])
        texte = "/copie-exacte a.txt\nA"
        with self._en_attente(session, texte) as (avant, f):
            with self._en_attente(session, texte) as (apres, g):
                self._choisir(avant, "allow-always")
                self.assertEqual("cancelled", f.result(3)["stopReason"])
                self.assertFalse(g.done())
                self._choisir(apres, "reject-once")
                self.assertEqual("refusal", g.result(3)["stopReason"])
        self.assertFalse(self.serveur.sessions[session].auto)
        self.assertFalse((self.dossier / "a.txt").exists())
        self.assertFalse(boucle.modele.prieres)

    def teste_copie_exacte_octets_au_seuil_et_absence_de_droits(self):
        session, boucle = self._conversation(["FIN: inutilisé"])
        self.serveur.sessions[session].auto.add("ecrire")
        texte = "/copie-exacte x.txt\nA "
        boucle.seuil_debordement = len(texte)
        self.assertEqual("end_turn", self.prompt(session, texte)["stopReason"])
        self.assertEqual(b"A ", (self.dossier / "x.txt").read_bytes())
        self.assertEqual("refusal", self.prompt(session, texte + " ")["stopReason"])
        boucle.harnais.golem.inscription.permissions.remove("ecrire")
        self.assertEqual("refusal", self.prompt(session, texte.replace("A ", "B"))["stopReason"])
        self.assertEqual(b"A ", (self.dossier / "x.txt").read_bytes())
        self.assertFalse(boucle.modele.prieres)

    def teste_un_outil_est_annonce_une_fois_avec_sa_cible(self):
        session = self._ouvrir_ecriture()
        with self._en_attente(session) as (demande, futur):
            params = demande["params"]
            geste = params["toolCall"]
            self.assertEqual("edit", geste["kind"])
            self.assertIn("geste.txt", geste["title"])
            self.assertNotIn("bonjour", dit(geste))
            self.assertEqual([{"path": str((self.dossier / "geste.txt").resolve())}],
                             geste["locations"])
            self.assertEqual("pending", geste["status"])
            self.assertEqual(
                {"allow-once": "allow_once", "allow-always": "allow_always",
                 "reject-once": "reject_once", "reject-always": "reject_always"},
                {o["optionId"]: o["kind"] for o in params["options"]})
            self._choisir(demande, "allow-once")
            self.assertEqual("end_turn", futur.result(3)["stopReason"])
        mises = [json.loads(b)["params"].get("update", {}) for b in self.envois]
        appel, = [u for u in mises if u.get("sessionUpdate") == "tool_call"]
        self.assertEqual(geste["toolCallId"], appel["toolCallId"])
        self.assertEqual("edit", appel["kind"])
        self.assertEqual("completed", appel["status"])
        self.assertIn("geste.txt", appel["rawOutput"])
        self.assertEqual(geste["locations"], appel["locations"])

    def teste_la_cible_effective_reste_lisible_apres_accord_de_session(self):
        debut = "notes/" + "p" * 132
        noms = [debut + "-a.txt", debut + "-b.txt"]
        session = self._ouvrir_ecriture([
            'OUTIL: ecrire ' + dit({"chemin": nom, "contenu": "texte-test-709"})
            for nom in noms
        ] + ["FIN: fait."])
        with self._en_attente(session) as (demande, premier):
            self._choisir(demande, "allow-always")
            self.assertEqual(premier.result(3)["stopReason"], "end_turn")
        self.assertEqual(self.prompt(session, "suite")["stopReason"], "end_turn")
        self.assertEqual(1, sum("session/request_permission" in s for s in self.envois))
        cartes = [json.loads(e)["params"]["update"] for e in self.envois
                  if "session/update" in e and "toolCallId" in e]
        self.assertEqual(len(cartes), 3)
        self.assertEqual(cartes[1]["rawOutput"], cartes[2]["rawOutput"])
        self.assertNotIn("texte-test-709", dit(cartes))
        for carte, nom in zip(cartes[1:], noms):
            cible = self.dossier / nom
            self.assertEqual(carte["locations"], [{"path": str(cible.resolve())}])
            self.assertEqual(cible.read_text(), "texte-test-709")
        bilan = self._actions(session)
        self.assertEqual(2, bilan.count("Écriture signalée"))
        self.assertEqual(2, bilan.count("Contenu non relu"))
        self.assertLess(bilan.index(noms[0]), bilan.index(noms[1]))
        self.assertNotIn("geste.txt", bilan)
        self.assertNotIn("texte-test-709", bilan)

    def teste_la_carte_ne_publie_pas_un_emplacement_hors_session(self):
        identifiant = self.ouvre()
        session = self.serveur.sessions[identifiant]
        with self.serveur._suivre(session, threading.Event()):
            suivi = session.tour.suivi
            suivi.appel = "1"
            suivi.cible = session.racine.parent / "ailleurs.txt"
            self.serveur._etat_outil(session, {
                "toolCallId": "1", "sessionUpdate": "tool_call", "kind": "edit",
                "status": "completed", "title": "écriture",
            })
        self.assertNotIn("locations", json.loads(self.envois[-1])["params"]["update"])

    def teste_deux_courses_n_ajoutent_pas_de_fragments_en_trop(self):
        self.serveur = acp.ServeurACP(
            lambda cible: monter(cible, ["FIN: une.", "FIN: deux."]))
        self.serveur._canal = _Canal(self.envois)
        identifiant = self.ouvre()
        self.prompt(identifiant)
        premier = len(self.fragments())
        self.prompt(identifiant)
        second = len(self.fragments()) - premier
        self.assertEqual(premier, second,
                         "brancher deux fois doublerait les fragments")

    def teste_annuler_libere_le_geste_et_la_session(self):
        session = self._ouvrir_ecriture()
        with self._en_attente(session) as (demande, futur):
            self.traite("session/cancel", {"sessionId": session})
            self.assertEqual("cancelled", futur.result(3)["stopReason"])
            self._choisir(demande, "allow-always")
        self.assertFalse((self.dossier / "geste.txt").exists())
        self.assertFalse(self.serveur.sessions[session].auto)
        self.assertFalse(self.serveur._attente)
        self.assertEqual("end_turn", self.prompt(session, "suite")["stopReason"])

    def teste_l_etat_vit_dans_le_dossier_de_session(self):
        identifiant = self.ouvre()
        self.prompt(identifiant)
        self.assertTrue((self.dossier / "etat.json").exists())

    # ── Le client ne voit pas la source ───────────────────────────────

    def teste_aucun_mot_de_la_source_n_atteint_le_client(self):
        identifiant = self.ouvre()
        rendu = self.prompt(identifiant)
        dit_client = "".join(self.envois) + dit(rendu)
        for mot in ("NEFESH", "tikkun", "kavanah", "partzuf", "qelipah"):
            self.assertNotIn(mot, dit_client)
        self.assertIn("mémoire des faits", dit(rendu))

    # ── Le texte du prompt ────────────────────────────────────────────

    def teste_texte_du_prompt_joue_les_blocs_de_contenu(self):
        texte = acp.texte_du_prompt({"prompt": [
            {"type": "text", "text": "lis ceci"},
            {"type": "resource_link", "name": "note", "uri": "file:/x/n.md"},
            {"type": "image"},
        ]})
        self.assertIn("lis ceci", texte)
        self.assertIn("file:/x/n.md", texte)
        self.assertIn("[image reçue, pas encore lue]", texte)

    # ── Le canal entier ───────────────────────────────────────────────

    def teste_ecouter_traverse_le_canal_entier(self):
        sortie = io.StringIO()

        def demandes():
            yield json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}) + "\n"
            yield json.dumps({"jsonrpc": "2.0", "id": 2, "method": "session/new",
                              "params": {"cwd": str(self.dossier)}}) + "\n"
            session = json.loads(sortie.getvalue().splitlines()[-1])["result"]["sessionId"]
            yield json.dumps({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                              "params": {"sessionId": session,
                                         "prompt": [{"type": "text", "text": "fais"}]}}) + "\n"

        code = self.serveur.ecouter(demandes(), sortie)
        self.assertEqual(0, code)
        rendus = [json.loads(l) for l in sortie.getvalue().split("\n") if l.strip()]
        methodes = [r.get("method") for r in rendus]
        self.assertIn("session/update", methodes)
        identifiants = [r["id"] for r in rendus if r.get("id") is not None]
        self.assertEqual([1, 2, 3], identifiants)

    def teste_une_ligne_illisible_renvoie_une_erreur_de_lecture(self):
        sortie = io.StringIO()
        self.serveur.ecouter(io.StringIO("pas du JSON\n"), sortie)
        erreur = json.loads(sortie.getvalue().strip())["error"]
        self.assertEqual(-32700, erreur["code"])


    # ── L'accord du client avant un geste

    def teste_le_client_approuve_avant_le_geste(self):
        session = self._ouvrir_ecriture()
        cible = self.dossier / "geste.txt"
        with self._en_attente(session) as (demande, futur):
            self.assertFalse(cible.exists())
            anciens = [o["id"] for o in demande["params"]["toolCall"]["options"]]
            self.assertEqual(anciens, [o["optionId"] for o in demande["params"]["options"]])
            self._choisir(demande, "allow-once")
            self.assertEqual("end_turn", futur.result(3)["stopReason"])
        self.assertEqual("bonjour", cible.read_text())

    def teste_le_refus_du_client_empêche_le_geste(self):
        session = self._ouvrir_ecriture()
        with self._en_attente(session) as (demande, futur):
            self._choisir(demande, "reject-once")
            self.assertEqual("end_turn", futur.result(3)["stopReason"])
        self.assertFalse((self.dossier / "geste.txt").exists())

    def teste_le_silence_garde_le_choix_ouvert(self):
        for option in ("reject-once", "allow-once"):
            with self._cas(option), patch.object(acp, "DELAIS_PERMISSION", 0.02):
                session = self._ouvrir_ecriture()
                cible = self.dossier / "geste.txt"
                delai = threading.Event()
                self.serveur._diagnostic = lambda texte: delai.set()
                with self._en_attente(session) as (demande, futur):
                    self.assertTrue(delai.wait(3))
                    self.assertFalse(futur.done())
                    self.assertFalse(cible.exists())
                    self._choisir(demande, option)
                    futur.result(3)
                    self._choisir(demande, "allow-always")
                self.assertEqual(option == "allow-once", cible.exists())
                self.assertFalse(self.serveur._attente)
                self.assertFalse(self.serveur.sessions[session].auto)

    def teste_aucun_accord_implicite_ou_hors_question(self):
        session = self._ouvrir_ecriture()
        with self._en_attente(session) as (demande, futur):
            identifiant = demande["id"]
            accord = {"outcome": {"outcome": "selected", "optionId": "allow-once"}}
            for mauvais in (True, float(identifiant), str(identifiant), identifiant+1, []):
                self.serveur.traite({"jsonrpc": "2.0", "id": mauvais, "result": accord})
            for invalide in (None, {}, [], {"outcome": True},
                             {"outcome": {"optionId": "allow-once"}},
                             {"outcome": {"outcome": "selected"}},
                             {"outcome": {"outcome": "selected", "optionId": "oui"}},
                             {"outcome": {"outcome": "selected", "optionId": []}}):
                self.serveur.traite({"jsonrpc": "2.0", "id": identifiant, "result": invalide})
            self.assertFalse(futur.done())
            self._choisir(demande, "reject-once")
            self._choisir(demande, "allow-always")
            futur.result(3)
        self.assertFalse((self.dossier / "geste.txt").exists())
        self.assertFalse(self.serveur._attente)
        self.assertFalse(self.serveur.sessions[session].auto)

    def teste_reponse_annulee_ou_erreur_ne_donne_pas_un_accord(self):
        for reponse in ({"result": {"outcome": {"outcome": "cancelled"}}},
                        {"error": {"code": -32601, "message": "indisponible"}}):
            with self._cas(next(iter(reponse))):
                session = self._ouvrir_ecriture()
                with self._en_attente(session) as (demande, futur):
                    self.serveur.traite({"jsonrpc": "2.0", "id": demande["id"], **reponse})
                    self.assertEqual("cancelled", futur.result(3)["stopReason"])
                self.assertFalse((self.dossier / "geste.txt").exists())
                self.assertFalse(self.serveur._attente)

    def teste_deux_gestes_successifs_ont_chacun_un_seul_choix(self):
        session = self._ouvrir_ecriture([
            'OUTIL: ecrire {"chemin": "autre.txt", "contenu": "suite"}', "FIN: fini."])
        with self._en_attente(session) as (premier, f):
            self._choisir(premier, "allow-once")
            f.result(3)
        with self._en_attente(session) as (second, f):
            self.assertNotEqual(premier["id"], second["id"])
            self.assertNotEqual(premier["params"]["toolCall"]["toolCallId"],
                                second["params"]["toolCall"]["toolCallId"])
            self.assertIn("autre.txt", second["params"]["toolCall"]["title"])
            self._choisir(premier, "allow-once")
            self._choisir(second, "reject-once")
            f.result(3)
        self.assertEqual(2, sum("session/request_permission" in s for s in self.envois))
        self.assertTrue((self.dossier / "geste.txt").exists())
        self.assertFalse((self.dossier / "autre.txt").exists())

    def teste_deux_sessions_reponses_inverses(self):
        a = self._ouvrir_ecriture()
        autre = self.dossier / "autre"
        b = self.avec_reponse("session/new", {"cwd": str(autre)})["result"]["sessionId"]
        with self._en_attente(a) as (qa, fa), self._en_attente(b) as (qb, fb):
            self.assertNotEqual(qa["id"], qb["id"])
            self._choisir(qb, "allow-once")
            fb.result(3)
            self.assertFalse(fa.done())
            self._choisir(qa, "reject-once")
            fa.result(3)
        self.assertFalse((self.dossier / "geste.txt").exists())
        self.assertTrue((autre / "geste.txt").is_file())

    def teste_un_accord_permanent_ne_resout_pas_une_autre_question_ouverte(self):
        self.serveur = construire_serveur([
            'OUTIL: ecrire {"chemin": "a.txt", "contenu": "un"}',
            'OUTIL: ecrire {"chemin": "b.txt", "contenu": "deux"}',
            "FIN: terminé.", "FIN: terminé.",
        ])
        self.serveur._canal = _Canal(self.envois)
        session = self.ouvre()
        with self._en_attente(session, "A") as (qa, fa), self._en_attente(session, "B") as (qb, fb):
            self._choisir(qb, "allow-always")
            fb.result(3)
            self.assertFalse(fa.done())
            self._choisir(qa, "reject-once")
            fa.result(3)
        self.assertFalse((self.dossier / "a.txt").exists())
        self.assertEqual("deux", (self.dossier / "b.txt").read_text())

    def teste_geste_revalide_avant_effet_et_memorisation(self):
        for cause in ("droit", "arrêt", "cible"):
            with self._cas(cause):
                session = self._ouvrir_ecriture()
                etat = self.serveur.sessions[session]
                with self._en_attente(session) as (demande, futur):
                    if cause == "droit":
                        etat.boucle.harnais.golem.inscription.permissions.remove("ecrire")
                    elif cause == "arrêt":
                        etat.boucle.harnais.golem.desactiver()
                    else:
                        (self.dossier / "geste.txt").symlink_to("destination.txt")
                    self._choisir(demande, "allow-always")
                    futur.result(3)
                self.assertFalse((self.dossier / "geste.txt").exists())
                self.assertFalse((self.dossier / "destination.txt").exists())
                self.assertFalse(etat.auto)

    def teste_fermer_le_canal_interrompt_une_attente(self):
        session = self._ouvrir_ecriture()
        question = threading.Event()
        sortie = _Canal(self.envois)
        sortie.flush = question.set

        def entrees():
            yield dit({"jsonrpc": "2.0", "id": 8, "method": "session/prompt",
                       "params": {"sessionId": session,
                                  "prompt": [{"type": "text", "text": "écris"}]}})
            self.assertTrue(question.wait(3))
            self.assertIn("session/request_permission", self.envois[0])
            # Fin de l'entrée sans décision.

        self.assertEqual(0, self.serveur.ecouter(entrees(), sortie))
        self.assertEqual("cancelled", json.loads(self.envois[-1])["result"]["stopReason"])
        self.assertFalse((self.dossier / "geste.txt").exists())
        self.assertFalse(self.serveur._attente)

    @contextmanager
    def _sans_reponse(self, session, boucle, consigne, reponse="FIN: noté"):
        """Retenir le seul retour de la consigne. Les autres appels restent libres."""
        recu, liberer = threading.Event(), threading.Event()
        prier = boucle.modele.prier

        def repondre(messages):
            if messages[-1]["content"] != consigne:
                return prier(messages)
            recu.set()
            if not liberer.wait(5):
                raise TimeoutError("La demande suivante attend le retour précédent.")
            if isinstance(reponse, Exception):
                raise reponse
            return reponse

        with patch.object(boucle.modele, "prier", repondre), ThreadPoolExecutor(1) as pool:
            futur = pool.submit(self.prompt, session, consigne)
            try:
                self.assertTrue(recu.wait(3))
                yield futur
            finally:
                liberer.set()
                futur.result(3)

    def teste_la_derniere_consigne_precede_le_geste_meme_sans_reponse(self):
        debut = "Départ du train lundi."
        tache = "Note le jour du départ s’il est connu, sinon demande-le."
        for cas, texte, jour in [
            ("retrait", "Je retire la date du train.", None),
            ("voisin", "Je retire la date du bateau.", "lundi"),
            ("remplacement", "Le train part mardi.", "mardi"),
        ]:
            with self._cas(cas):
                session, boucle = self._conversation(["FIN: compris", "FIN: inscrit"])
                self.prompt(session, debut)
                cible = self.dossier / "jour.txt"
                appels = []
                prier = boucle.modele.prier

                def lire(messages):
                    if messages[-1]["content"] != tache:
                        return prier(messages)
                    appels.append(messages.copy())
                    valeur = None
                    for m in messages:
                        if m["role"] == "user":
                            valeur = {debut: "lundi", "Je retire la date du train.": None,
                                      "Le train part mardi.": "mardi"}.get(m["content"], valeur)
                    if valeur is None:
                        return "FIN: Quel jour part le train ?"
                    return "OUTIL: ecrire " + dit({"chemin": cible.name, "contenu": valeur})

                with patch.object(boucle.modele, "prier", lire), \
                        self._sans_reponse(session, boucle, texte) as en_cours:
                    # Autorisation permanente. Aucun message après la demande de fiche.
                    self.serveur.sessions[session].auto.add("ecrire")
                    resultat = self.prompt(session, tache)
                    self.assertFalse(en_cours.done())
                    self.assertEqual("end_turn", resultat["stopReason"])
                    self.assertEqual(jour, cible.read_text() if cible.exists() else None)
                    if jour is None:
                        self.assertEqual("Quel jour part le train ?", self.fragments()[-1])
                    self.assertEqual(1, len(appels))
                    self.assertEqual([("user", debut), ("assistant", "compris"),
                                      ("user", texte), ("user", tache)],
                                     [(m["role"], m["content"]) for m in appels[0][1:]])

    def teste_une_panne_ne_retablit_pas_la_consigne_precedente(self):
        for cas, retour in [("panne", runtime.ModeleError("indisponible")), ("vide", "FIN:")]:
            with self._cas(cas):
                session, boucle = self._conversation(["FIN: oui", "FIN: lu", "FIN: suite"])
                self.prompt(session, "Gardons la date.")
                texte = "La date est retirée."
                with self._sans_reponse(session, boucle, texte, retour) as attente:
                    self.prompt(session, "Question indépendante")
                    pendant = list(boucle.modele.prieres[-1])
                self.assertEqual("refusal", attente.result()["stopReason"])
                self.prompt(session, "Quelle date ?")
                for messages in [pendant, boucle.modele.prieres[-1]]:
                    self.assertEqual(["Gardons la date.", texte, "Question indépendante"],
                                     [m["content"] for m in messages if m["role"] == "user"][:3])
                    self.assertNotIn("indisponible", dit(messages))
                self.assertEqual(3, len(boucle.modele.prieres))

    def teste_une_consigne_annulee_est_exclue_des_son_annulation(self):
        session, boucle = self._conversation(["FIN: suite", "FIN: fin"])
        with self._sans_reponse(session, boucle, "Consigne annulée") as attente:
            self.traite("session/cancel", {"sessionId": session})
            self.prompt(session, "Première suite")
        self.assertEqual("cancelled", attente.result()["stopReason"])
        self.prompt(session, "Deuxième suite")
        self.assertNotIn("Consigne annulée", dit(boucle.modele.prieres))

    def teste_demande_recue_avant_le_demarrage_de_son_fil(self):
        session, boucle = self._conversation(["FIN: lu", "FIN: compris", "FIN: suite"])
        pret = threading.Event()
        sortie = _Canal(self.envois)
        traiter = self.serveur._prompt

        def retarder(cible, params, signal, rang):
            if rang == 1 and not pret.wait(3):
                raise TimeoutError("La question indépendante est bloquée.")
            return traiter(cible, params, signal, rang)

        def entrees():
            for identifiant, texte in [(301, "Je retire la date."), (12, "Quel jour ?")]:
                yield dit({"jsonrpc": "2.0", "id": identifiant, "method": "session/prompt",
                           "params": {"sessionId": session,
                                      "prompt": [{"type": "text", "text": texte}]}})
            self.assertTrue(pret.wait(3))

        def noter():
            if json.loads(self.envois[-1]).get("id") == 12:
                pret.set()

        sortie.flush = noter
        with patch.object(self.serveur, "_prompt", retarder):
            self.serveur.ecouter(entrees(), sortie)
        self.assertEqual(["Je retire la date.", "Quel jour ?"],
                         [m["content"] for m in boucle.modele.prieres[0][1:]])
        self.assertEqual(["Je retire la date."], [m["content"] for m in boucle.modele.prieres[1][1:]])

    def teste_deux_consignes_identiques_et_une_reponse_pendant_la_selection(self):
        session, boucle = self._conversation(["FIN: lu", "FIN: fin"])
        with self._sans_reponse(session, boucle, "Lundi"):
            self.prompt(session, "Mardi")
            # La deuxième occurrence du même texte est une vraie modification.
            with self._sans_reponse(session, boucle, "Lundi"):
                self.prompt(session, "Quelle date ?")
                self.assertEqual(["Lundi", "Mardi", "lu", "Lundi", "Quelle date ?"],
                                 [m["content"] for m in boucle.modele.prieres[-1][1:]])
        # La réponse arrive entre la copie des demandes et la projection.
        with boucle._verrou_fil:
            fil, *_ = boucle._historique_session.avant(5, {1: "Lundi", 3: "Lundi"})
        self.assertEqual(["Lundi", "noté", "Mardi", "lu", "Lundi", "noté", "Quelle date ?", "fin"],
                         [m["content"] for m in fil])

    def teste_coupe_au_retour_de_lecture_preserve_la_tache_et_son_resultat(self):
        session, boucle = self._conversation([
            "FIN: accord", 'OUTIL: lire {"chemin":"cle.txt"}', "FIN: résultat"])
        self.prompt(session, "Utilise la première date.")
        resultat = "r" * 490
        (self.dossier / "cle.txt").write_text(resultat)
        consigne = "Je retire la date. " + "x" * 500
        boucle.seuil_debordement = len(boucle.prompt_constitution()) + 950
        with self._sans_reponse(session, boucle, consigne):
            self.assertEqual("end_turn", self.prompt(session, "Lis la clé.")["stopReason"])
            avant, apres = boucle.modele.prieres[-2:]
            self.assertEqual(consigne, avant[-2]["content"])
            self.assertEqual("Lis la clé.", apres[1]["content"])
            self.assertEqual("OBSERVATION: " + resultat, apres[-1]["content"])
            self.assertIn("Historique incomplet", apres[0]["content"])
            self.assertEqual(["system", "user", "assistant", "user"], [m["role"] for m in apres])
            self.assertLessEqual(sum(len(m["content"]) for m in apres), boucle.seuil_debordement)

    def teste_le_retrait_trop_long_ne_laisse_pas_passer_une_valeur_devinee(self):
        session, boucle = self._conversation([
            "FIN: accord", 'OUTIL: ecrire {"chemin":"train.txt","contenu":"lundi"}',
            'OUTIL: lire {"chemin":"quai.txt"}', "FIN: quai 5"])
        self.prompt(session, "Départ lundi.")
        (self.dossier / "quai.txt").write_text("quai 5")
        self.serveur.sessions[session].auto.add("ecrire")
        with self._sans_reponse(session, boucle, "Je retire le jour. " + "x" * 900):
            boucle.seuil_debordement = len(boucle.prompt_constitution()) + 600
            rendu = self.prompt(session, "Inscris la date convenue.")
            self.assertFalse((self.dossier / "train.txt").exists())
            self.assertEqual("refusal", rendu["stopReason"])
            self.assertNotIn("Départ lundi", dit(boucle.modele.prieres[-1]))
            self.assertIn("suspendue", self.fragments()[-1])
            self.assertEqual("end_turn", self.prompt(session, "Lis le quai.")["stopReason"])
            self.assertEqual("OBSERVATION: quai 5", boucle.modele.prieres[-1][-1]["content"])

    def teste_la_consigne_ne_quitte_pas_sa_session_et_les_appels_restent_isoles(self):
        session, boucle = self._conversation(["FIN: sans rapport"])
        autre = self.ouvre()
        modele = boucle.modele
        modele._persistant = True
        with patch.object(modele, "reconstruire_contexte", create=True) as reprise, \
                patch.object(modele, "prier_isole", create=True, return_value="FIN: question") as lire:
            with self._sans_reponse(session, boucle, "Consigne locale"):
                self.prompt(autre, "Demande extérieure")
                self.prompt(session, "Ici ?")
                self.assertEqual(["Consigne locale", "Ici ?"],
                                 [m["content"] for m in lire.call_args.args[0][1:]])
                self.assertNotIn("Consigne locale", dit(self.serveur.sessions[autre].boucle.modele.prieres))
            self.prompt(session, "Suite")
            reprise.assert_called_once()
            self.assertEqual(["Consigne locale", "noté", "Ici ?", "question", "Suite"],
                             [m["content"] for m in modele.prieres[-1][1:]])

    def teste_retrait_suivi_d_une_autre_demande_avant_accord(self):
        offre = 'OUTIL: ecrire {"chemin":"bon.txt","contenu":"lundi"}'
        session, boucle = self._conversation([
            "FIN: compris", offre, "FIN: bien reçu", "FIN: douze",
            "FIN: Quelle date retenir pour le départ ?", "FIN: suite",
        ])
        self.prompt(session, "Départ lundi.")
        cible = self.dossier / "bon.txt"
        cible.write_text("brouillon")
        with self._en_attente(session, "Inscris la date du départ.") as (q, f):
            self.prompt(session, "La date du départ ne tient plus.")
            self.prompt(session, "Combien font six et six ?")
            self._choisir(q, "allow-always")
            self.assertEqual("refusal", f.result(3)["stopReason"])
        self.assertEqual("brouillon", cible.read_text())
        self.assertNotIn("ecrire", self.serveur.sessions[session].auto)
        self.assertIn("Quelle date retenir pour le départ ?", self.fragments()[-1])
        self.assertEqual(5, len(boucle.modele.prieres))
        verification = boucle.modele.prieres[-1]
        self.assertEqual([m["content"] for m in verification if m["role"] == "user"], [
            "Départ lundi.", "La date du départ ne tient plus.",
            "Combien font six et six ?", "Inscris la date du départ."])
        self.assertNotIn("douze", dit(verification))
        self.assertEqual("end_turn", self.prompt(session, "Suite")["stopReason"])
        suite = boucle.modele.prieres[-1]
        self.assertEqual(boucle.modele.prieres[1][0], suite[0])
        self.assertNotIn(offre, str(suite))
        self.assertEqual(1, str(suite).count("La date du départ ne tient plus."))

    def teste_un_accord_ne_change_ni_de_cible_ni_de_contenu(self):
        offre = 'OUTIL: ecrire {"chemin":"bon.txt","contenu":"lundi"}'
        for nom, reponse in (
                ("date", offre.replace("lundi", "mardi")),
                ("cible", offre.replace("bon", "autre")),
                ("outil", 'OUTIL: lire {"chemin":"bon.txt"}'),
                ("illisible", "OUTIL: ecrire {"),
                ("affirmation", "FIN: Déjà écrit !"),
                ("vide", "")):
            with self._cas(nom):
                session, boucle = self._conversation([offre, "FIN: OK", reponse])
                with self._en_attente(session) as (q, f):
                    self.prompt(session, "Le départ passe à mardi.")
                    self._choisir(q, "allow-always")
                    self.assertEqual("refusal", f.result(3)["stopReason"])
                self.assertFalse((self.dossier / "bon.txt").exists())
                self.assertFalse((self.dossier / "autre.txt").exists())
                self.assertNotIn("ecrire", self.serveur.sessions[session].auto)
                self.assertIn("Écriture suspendue", self.fragments()[-1])
                self.assertNotIn("Déjà écrit", str(self.envois))
                self.assertEqual(3, len(boucle.modele.prieres))
                self.assertFalse(any("tool_call" in ligne for ligne in self.envois))

    def teste_retrait_recu_sur_le_canal_avant_le_demarrage_de_son_fil(self):
        offre = 'OUTIL: ecrire {"chemin":"bon.txt","contenu":"lundi"}'
        session, boucle = self._conversation([offre, "FIN: Quelle date ?", "FIN: D’accord"])
        traiter = self.serveur._prompt
        question, termine = threading.Event(), threading.Event()
        sortie = _Canal(self.envois)

        def noter():
            message = json.loads(self.envois[-1])
            if message.get("method") == "session/request_permission":
                question.set()
            if message.get("id") == 77 and "result" in message:
                termine.set()

        def retarder(cible, params, signal, rang):
            if acp.texte_du_prompt(params) == "Plus de date.":
                self.assertTrue(termine.wait(3))
            return traiter(cible, params, signal, rang)

        def entrees():
            for numero, texte in [(77, "Note la date."), (12, "Plus de date.")]:
                yield dit({"jsonrpc": "2.0", "id": numero, "method": "session/prompt",
                           "params": {"sessionId": session,
                                      "prompt": [{"type": "text", "text": texte}]}})
                self.assertTrue(question.wait(3))
            yield dit({"jsonrpc": "2.0", "id": json.loads(self.envois[0])["id"],
                       "result": {"outcome": {"outcome": "selected", "optionId": "allow-once"}}})
            self.assertTrue(termine.wait(3))

        sortie.flush = noter
        with patch.object(self.serveur, "_prompt", retarder):
            self.serveur.ecouter(entrees(), sortie)
        self.assertIn("Plus de date.", dit(boucle.modele.prieres[1]))
        self.assertIn("Quelle date ?", self.fragments()[0])
        self.assertFalse((self.dossier / "bon.txt").exists())
        self.assertFalse(self.serveur.sessions[session].repond)

    def teste_reexamen_sans_verrou_et_derniere_verification_avant_effet(self):
        offre = 'OUTIL: ecrire {"chemin":"bon.txt","contenu":"lundi"}'
        for cause in ("message", "annulation", "droit", "cible", "fermeture"):
            with self._cas(cause):
                session, boucle = self._conversation([offre, "FIN: reçu", offre, "FIN: OK"])
                entree, suite = threading.Event(), threading.Event()
                prier = boucle.modele.prier

                def bloquer(messages):
                    reponse = prier(messages)
                    entree.set()
                    self.assertTrue(suite.wait(3))
                    return reponse

                with self._en_attente(session) as (q, f):
                    self.prompt(session, "Le quai reste libre.")
                    with patch.object(boucle.modele, "prier", bloquer):
                        self._choisir(q, "allow-always")
                        self.assertTrue(entree.wait(3))
                    try:
                        if cause == "message":
                            self.assertEqual("end_turn", self.prompt(session, "Plus de départ.")["stopReason"])
                        elif cause == "annulation":
                            self.traite("session/cancel", {"sessionId": session})
                        elif cause == "fermeture":
                            self.serveur._fermer()
                        elif cause == "droit":
                            boucle.harnais.golem.inscription.permissions.remove("ecrire")
                        else:
                            (self.dossier / "bon.txt").symlink_to("destination.txt")
                    finally:
                        suite.set()
                    raison = "cancelled" if cause in ("annulation", "fermeture") else "refusal"
                    self.assertEqual(raison, f.result(3)["stopReason"])
                self.assertFalse((self.dossier / "bon.txt").exists())
                self.assertFalse((self.dossier / "destination.txt").exists())
                self.assertFalse(self.serveur.sessions[session].auto)
                self.assertEqual(4 if cause == "message" else 3, len(boucle.modele.prieres))

    def teste_aucun_repli_sur_un_contexte_partiel_ou_une_session_persistante(self):
        offre = 'OUTIL: ecrire {"chemin":"bon.txt","contenu":"lundi"}'
        for cause in ("trop-long", "cumul", "persistant", "panne", "rejet"):
            with self._cas(cause):
                session, boucle = self._conversation([offre, "FIN:" if cause == "rejet" else "FIN: OK"])
                with self._en_attente(session, "Inscris la date.") as (q, f):
                    texte = "La date est retirée."
                    if cause in ("trop-long", "cumul"):
                        boucle.seuil_debordement = len(boucle.prompt_constitution()) + 100
                    if cause == "trop-long":
                        texte += "x" * boucle.seuil_debordement
                    self.prompt(session, texte)
                    if cause == "persistant":
                        boucle.modele._persistant = True
                    self._choisir(q, "allow-always")
                    self.assertEqual("refusal", f.result(3)["stopReason"])
                self.assertFalse((self.dossier / "bon.txt").exists())
                self.assertFalse(self.serveur.sessions[session].auto)
                nombre = {"trop-long": 1, "cumul": 2, "persistant": 2}.get(cause, 3)
                self.assertEqual(nombre, len(boucle.modele.prieres))
                if cause == "rejet":
                    self.assertIn(texte, dit(boucle.modele.prieres[-1]))

    def teste_reexamen_isole_preserve_les_observations_sans_rejouer_la_lecture(self):
        offre = 'OUTIL: ecrire {"chemin":"bon.txt","contenu":"lundi"}'
        session, boucle = self._conversation([
            'OUTIL: lire {"chemin":"date.txt"}', offre, "FIN: OK", "FIN: inscrit"])
        (self.dossier / "date.txt").write_text("lundi")
        with self._en_attente(session, "Recopie la date.") as (q, f):
            self.prompt(session, "Le quai est libre.")
            boucle.modele._persistant = True
            with patch.object(boucle.modele, "prier_isole", create=True, return_value=offre) as isoler:
                self._choisir(q, "allow-always")
                self.assertEqual("end_turn", f.result(3)["stopReason"])
        isoler.assert_called_once()
        copie = isoler.call_args.args[0]
        self.assertEqual("Le quai est libre.", copie[1]["content"])
        self.assertEqual(boucle.modele.prieres[1][1:], copie[2:])
        self.assertEqual("OBSERVATION: lundi", copie[-1]["content"])
        self.assertEqual(4, len(boucle.modele.prieres))
        self.assertEqual(2, sum("tool_call" in e for e in self.envois))
        self.assertEqual("lundi", (self.dossier / "bon.txt").read_text())
        self.assertIn("ecrire", self.serveur.sessions[session].auto)

    def teste_message_d_une_autre_session_sans_reexamen(self):
        session = self._ouvrir_ecriture()
        autre = self.avec_reponse("session/new", {"cwd": str(self.dossier / "autre")})["result"]["sessionId"]
        second = self.serveur.sessions[autre].boucle
        with self._en_attente(session) as (q, f):
            with patch.object(second.modele, "prier", return_value="FIN: compris"):
                self.prompt(autre, "Je retire tout.")
            self._choisir(q, "allow-once")
            self.assertEqual("end_turn", f.result(3)["stopReason"])
        self.assertEqual(2, len(self.serveur.sessions[session].boucle.modele.prieres))
        self.assertEqual("bonjour", (self.dossier / "geste.txt").read_text())

    def teste_lecture_pendant_une_attente(self):
        (self.dossier / "repere.txt").write_text("ARDOISE")
        self.serveur = construire_serveur([
            'OUTIL: ecrire {"chemin": "geste.txt", "contenu": "bonjour"}',
            'OUTIL: lire {"chemin": "repere.txt"}', "FIN: ARDOISE",
            'OUTIL: ecrire {"contenu":"bonjour","chemin":"geste.txt"}',
            "FIN: terminé.", "FIN: suite.",
        ])
        self.serveur._canal = _Canal(self.envois)
        session = self.ouvre()
        with self._en_attente(session, "écris") as (demande, premier):
            self.assertEqual("end_turn", self.prompt(session, "lis")["stopReason"])
            self.assertFalse(premier.done())
            self.assertFalse((self.dossier / "geste.txt").exists())
            self.assertEqual(["ARDOISE"], self.fragments())
            self._choisir(demande, "allow-once")
            premier.result(3)
        self.assertEqual("bonjour", (self.dossier / "geste.txt").read_text())
        avis = [json.loads(b)["params"].get("update", {}) for b in self.envois]
        outils = [u for u in avis if u.get("sessionUpdate") == "tool_call"]
        self.assertEqual(["read", "edit"], [o["kind"] for o in outils])
        self.assertNotIn("locations", outils[0])
        self.assertEqual(demande["params"]["toolCall"]["locations"], outils[1]["locations"])
        self.assertEqual("ARDOISE", outils[0]["rawOutput"])
        self.assertEqual(demande["params"]["toolCall"]["toolCallId"], outils[1]["toolCallId"])
        boucle = self.serveur.sessions[session].boucle
        self.assertEqual([m["content"] for m in boucle._fil], ["lis", "ARDOISE", "écris", "terminé."])
        self.assertEqual("end_turn", self.prompt(session, "suite")["stopReason"])
        self.assertEqual(boucle.modele.prieres[-1][1:], [
            {"role": "user", "content": "écris"},
            {"role": "assistant", "content": "terminé."},
            {"role": "user", "content": "lis"},
            {"role": "assistant", "content": "ARDOISE"},
            {"role": "user", "content": "suite"},
        ])

    def teste_deux_confirmations_meme_texte_et_ordre_de_fin_inverse(self):
        self.serveur = construire_serveur([
            'OUTIL: ecrire {"chemin": "a.txt", "contenu": "A"}',
            'OUTIL: ecrire {"chemin": "b.txt", "contenu": "B"}',
            "FIN: OK", "OK", "FIN: suite.",
        ])
        self.serveur._canal = _Canal(self.envois)
        session = self.ouvre()
        boucle = self.serveur.sessions[session].boucle
        with self._en_attente(session, "A") as (qa, fa), self._en_attente(session, "B") as (qb, fb):
            self._choisir(qb, "allow-once")
            fb.result(3)
            self.assertFalse(fa.done())
            self.assertEqual([m["content"] for m in boucle._fil], ["B", "OK"])
            self._choisir(qa, "reject-once")
            fa.result(3)
        self.assertFalse((self.dossier / "a.txt").exists())
        self.assertEqual("B", (self.dossier / "b.txt").read_text())
        self.assertEqual([m["content"] for m in boucle._fil], ["B", "OK", "A", "OK"])
        self.assertEqual("end_turn", self.prompt(session, "C")["stopReason"])
        self.assertEqual([m["content"] for m in boucle.modele.prieres[-1][1:]],
                         ["A", "OK", "B", "OK", "C"])

    def teste_annuler_la_demande_en_attente_conserve_la_lecture_terminee(self):
        self.serveur = construire_serveur([
            'OUTIL: ecrire {"chemin": "a.txt", "contenu": "A"}',
            "FIN: b", "FIN: c",
        ])
        self.serveur._canal = _Canal(self.envois)
        session = self.ouvre()
        with self._en_attente(session, "A") as (question, futur):
            self.assertEqual("end_turn", self.prompt(session, "B")["stopReason"])
            self.traite("session/cancel", {"sessionId": session})
            self.assertEqual("cancelled", futur.result(3)["stopReason"])
            self._choisir(question, "allow-once")
        self.assertEqual("end_turn", self.prompt(session, "C")["stopReason"])
        modele = self.serveur.sessions[session].boucle.modele
        self.assertEqual([m["content"] for m in modele.prieres[-1][1:]], ["B", "b", "C"])
        self.assertFalse((self.dossier / "a.txt").exists())

    def teste_rappel_du_choix_limite_a_la_session_et_a_l_outil(self):
        for option in ("reject-always", "allow-always"):
            with self._cas(option):
                session = self._ouvrir_ecriture([
                    'OUTIL: ecrire {"chemin": "autre.txt", "contenu": "suite"}',
                    "FIN: fin.", 'OUTIL: executer {"commande": "pwd"}', "FIN: fin.",
                ])
                with self._en_attente(session) as (demande, futur):
                    self._choisir(demande, option)
                    futur.result(3)
                with ThreadPoolExecutor(1) as pool:
                    try:
                        suite = pool.submit(self.prompt, session, "écris encore")
                        self.assertEqual("end_turn", suite.result(3)["stopReason"])
                    finally:
                        self.traite("session/cancel", {"sessionId": session})
                for nom in ("geste.txt", "autre.txt"):
                    self.assertEqual(option == "allow-always", (self.dossier / nom).exists())
                self.assertEqual(1, sum("session/request_permission" in s for s in self.envois))
                with self._en_attente(session, "commande") as (commande, futur):
                    self.assertIn("pwd", commande["params"]["toolCall"]["title"])
                    self._choisir(commande, "reject-once")
                    futur.result(3)
                autre = self.ouvre()
                with self._en_attente(autre) as (nouvelle, futur):
                    self._choisir(nouvelle, "reject-once")
                    futur.result(3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
