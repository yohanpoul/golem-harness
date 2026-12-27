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
        self.assertTrue(resultat["agentCapabilities"]["loadSession"])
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
        rendu = self.prompt("inconnue")
        self.assertEqual("end_turn", rendu["stopReason"])
        self.assertIn("session inconnue", rendu["error"])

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
        self.prompt(session, "suite")
        self.assertFalse((self.dossier / "geste.txt").exists())
        self.assertEqual(["corrige le titre", "écris", "suite"],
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

    def teste_lecture_pendant_une_attente(self):
        (self.dossier / "repere.txt").write_text("ARDOISE")
        self.serveur = construire_serveur([
            'OUTIL: ecrire {"chemin": "geste.txt", "contenu": "bonjour"}',
            'OUTIL: lire {"chemin": "repere.txt"}', "FIN: ARDOISE", "FIN: terminé.",
            "FIN: suite.",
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
        self.assertEqual("ARDOISE", outils[0]["rawOutput"])
        self.assertEqual(demande["params"]["toolCall"]["toolCallId"], outils[1]["toolCallId"])
        boucle = self.serveur.sessions[session].boucle
        self.assertEqual("end_turn", self.prompt(session, "suite")["stopReason"])
        self.assertEqual(boucle.modele.prieres[-1][1:], [
            {"role": "user", "content": "lis"},
            {"role": "assistant", "content": "ARDOISE"},
            {"role": "user", "content": "écris"},
            {"role": "assistant", "content": "terminé."},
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
        self.assertEqual("end_turn", self.prompt(session, "C")["stopReason"])
        self.assertEqual([m["content"] for m in boucle.modele.prieres[-1][1:]],
                         ["B", "OK", "A", "OK", "C"])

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
