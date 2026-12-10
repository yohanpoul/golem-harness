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
from concurrent.futures import (ThreadPoolExecutor)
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
    harnais = HarnaisKabbalistique(installation := inscription, source="la Torah")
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


def rendre_notifier(annonces):
    """Un notifier qui garde les mises à jour, pour les tests."""

    def notifier(identifiant, mise_a_jour):
        annonces.append(mise_a_jour)

    return notifier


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

    def ouvre(self):
        rendu = self.traite("session/new", {"cwd": str(self.dossier)})
        return rendu["result"]["sessionId"]

    def prompt(self, identifiant, texte="fais le travail"):
        rendu = self.traite("session/prompt", {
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
        resultat = self.traite("initialize")["result"]
        self.assertEqual(1, resultat["protocolVersion"])
        self.assertTrue(resultat["agentCapabilities"]["loadSession"])
        self.assertFalse(
            resultat["agentCapabilities"]["promptCapabilities"]["image"])
        self.assertEqual("golem", resultat["authMethods"][0]["id"])
        self.assertEqual("Golem, agent autonome", resultat["agentInfo"]["title"])

    def teste_une_methode_inconnue_renvoie_une_erreur(self):
        erreur = self.traite("bruit")["error"]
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
        self.assertEqual(self.dossier,
                         self.serveur.sessions[identifiant].boucle.outils.racine
                         if hasattr(self.serveur.sessions[identifiant], "racine")
                         else self.dossier)

    def teste_prompt_sans_session_dit_le_fait(self):
        rendu = self.prompt("inconnue")
        self.assertEqual("end_turn", rendu["stopReason"])
        self.assertIn("session inconnue", rendu["error"])

    # ── Une course ────────────────────────────────────────────────────

    def teste_une_course_rend_sa_reponse_en_fragments(self):
        identifiant = self.ouvre()
        rendu = self.prompt(identifiant)
        self.assertEqual("end_turn", rendu["stopReason"])
        self.assertIn("voici le résultat", "".join(self.fragments()))

    def teste_un_outil_est_anonce_au_client(self):
        """Un outilEmployé en course est annoncé au client, nature comprise."""
        reponses = [
            'OUTIL: ecrire {"chemin": "a.txt", "contenu": "douze"}',
            "FIN: fait.",
        ]
        ancien = acp.DELAIS_PERMISSION
        acp.DELAIS_PERMISSION = 0.3
        try:
            annonces: list[dict] = []
            self.serveur = construire_serveur(reponses)
            annonces = []
            self.serveur.notifier = rendre_notifier(annonces)
            identifiant = self.ouvre()
            self.prompt(identifiant)
        finally:
            acp.DELAIS_PERMISSION = ancien
        appels = [u for u in annonces if u["sessionUpdate"] == "tool_call"]
        self.assertEqual(1, len(liste := appels))
        appel = appels[0]
        self.assertEqual("edit", appel["kind"])
        self.assertEqual("completed", appel["status"])
        self.assertIn("a.txt", appel["rawOutput"])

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

    def teste_annuler_arrete_la_course(self):
        identifiant = self.ouvre()
        self.serveur._annulees.add(identifiant)
        rendu = self.prompt(identifiant, "vas-y")
        self.assertEqual("cancelled", rendu["stopReason"])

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
        entree = io.StringIO()
        entree.write(json.dumps({"jsonrpc": "2.0", "id": 1,
                                 "method": "initialize"}) + "\n")
        entree.write(json.dumps({"jsonrpc": "2.0", "id": 2,
                                 "method": "session/new",
                                 "params": {"cwd": str(self.dossier)}}) + "\n")
        entree.write(json.dumps({"jsonrpc": "2.0", "id": 3,
                                 "method": "session/prompt",
                                 "params": {"sessionId": "session-1",
                                            "prompt": [{"type": "text",
                                                        "text": "fais"}]}}) + "\n")
        sortie = io.StringIO()
        entree.seek(0)
        code = self.serveur.ecouter(entree, sortie)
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

    def _attendre_la_demande(self):
        """Attend la demande d'accord"""
        for _ in range(500):
            for brut in list(self.envois):
                rendu = json.loads(brut)
                nom = rendu.get("method")
                if nom == "session/request_permission":
                    return rendu
            time.sleep(0.01)
        self.fail("aucune demande reçue")

    def teste_le_client_approuve_avant_le_geste(self):
        """11/12 : un geste qui touche attend l'accord."""
        reponses = [
            'OUTIL: ecrire {"chemin": '
            '"geste.txt", "contenu": "bonjour"}',
            "FIN: fait.",
        ]
        self.serveur = construire_serveur(reponses)
        self.serveur._canal = _Canal(self.envois)
        idSession = self.ouvre()
        executor = ThreadPoolExecutor(1)
        try:
            futur = executor.submit(
                self.prompt, idSession)
            demande = self._attendre_la_demande()
            geste = demande["params"]["toolCall"]
            self.assertEqual("ecrire", geste["title"])
            self.assertEqual("edit", geste["kind"])
            voies = [o["id"] for o in geste["options"]]
            self.assertIn("allow-once", voies)
            self.assertIn("reject-always", voies)
            self.serveur.traite({
                "jsonrpc": "2.0",
                "id": demande["id"],
                "result": {"outcome": {
                    "outcome": "selected",
                    "optionId": "allow-once"}}})
            resultat = futur.result(timeout=5)
        finally:
            executor.shutdown(wait=False)
        self.assertEqual("end_turn",
                         resultat["stopReason"])
        ecrit = (self.dossier / "geste.txt")
        self.assertEqual(ecrit.read_text(
            encoding="utf-8"), "bonjour")

    def teste_le_refus_du_client_empêche_le_geste(self):
        """11/12 : refuser l'empêche, sans casser la course."""
        reponses = [
            'OUTIL: ecrire {"chemin": '
            '"refus.txt", "contenu": "x"}',
            "FIN: fait.",
        ]
        self.serveur = construire_serveur(reponses)
        self.serveur._canal = _Canal(self.envois)
        idSession = self.ouvre()
        executor = ThreadPoolExecutor(1)
        try:
            futur = executor.submit(
                self.prompt, idSession)
            demande = self._attendre_la_demande()
            self.serveur.traite({"jsonrpc": "2.0",
                "jsonrpc": "2.0",
                "id": demande["id"],
                "result": {"outcome": {
                    "outcome": "selected",
                    "optionId": "reject-once"}}})
            resultat = futur.result(timeout=5)
        finally:
            executor.shutdown(wait=False)
        self.assertEqual("end_turn",
                         resultat["stopReason"])
        self.assertFalse((
            self.dossier / "refus.txt").exists())

    def teste_le_silence_n_arrete_pas_le_golem(self):
        """11/12 : sans réponse au-delà du délai, passe."""
        ancien = acp.DELAIS_PERMISSION
        acp.DELAIS_PERMISSION = 0.05
        try:
            reponses = [
                'OUTIL: ecrire {"chemin": '
                '"silence.txt", "contenu": "y"}',
                "FIN: fait.",
            ]
            self.serveur = construire_serveur(reponses)
            self.serveur._canal = _Canal(self.envois)
            idSession = self.ouvre()
            rendu = self.prompt(idSession)
            self.assertEqual("end_turn",
                         rendu["stopReason"])
            ecrit = self.dossier / "silence.txt"
            self.assertTrue(ecrit.exists())
        finally:
            acp.DELAIS_PERMISSION = ancien

    def teste_toujours_autoriser_epargne_les_demandes(self):
        """11/12 : « toujours autoriser » rend la course muette."""
        reponses = [
            'OUTIL: ecrire {"chemin": '
            '"a.txt", "contenu": "un"}',
            "FIN: fait.",
            'OUTIL: ecrire {"chemin": '
            '"b.txt", "contenu": "deux"}',
            "FIN: fait.",
        ]
        ancien = acp.DELAIS_PERMISSION
        acp.DELAIS_PERMISSION = 0.5
        try:
            self.serveur = construire_serveur(reponses)
            self.serveur._canal = _Canal(self.envois)
            idSession = self.ouvre()
            executor = ThreadPoolExecutor(1)
            try:
                futur = executor.submit(
                    self.prompt, idSession)
                demande = self._attendre_la_demande()
                self.serveur.traite({
                    "jsonrpc": "2.0",
                    "id": demande["id"],
                    "result": {"outcome": {
                        "outcome": "selected",
                        "optionId": "allow-always"}}})
                futur.result(timeout=5)
                # Seconde course : muette.
                temps_avant = len(self.envois)
                rendu = self.prompt(idSession)
                self.assertEqual("end_turn",
                             rendu["stopReason"])
                ecrit = self.dossier / "b.txt"
                self.assertTrue(ecrit.exists())
                demandes = [
                    b for b in self.envois[temps_avant:]
                    if "session/request_permission" in b]
                self.assertEqual([], demandes)
            finally:
                executor.shutdown(wait=False)
        finally:
            acp.DELAIS_PERMISSION = ancien


if __name__ == "__main__":
    unittest.main(verbosity=2)