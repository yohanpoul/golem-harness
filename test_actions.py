"""Vérification locale dans l’éditeur, sur des recherches et des conversations fictives."""
from __future__ import annotations

import json
import re
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import acp
import test_acp


def chercher(motif, chemin="notes"):
    return "OUTIL: chercher " + json.dumps(dict(motif=motif, chemin=chemin))


def references(texte):
    return re.findall(r"\b[0-9]+-[0-9a-f]{12}\b", texte)


class TestVerification(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="actions-"))
        (self.base / "notes").mkdir()
        (self.base / "notes" / "un.txt").write_text("ORME PIN", encoding="utf-8")
        self.sortie = []
        self.serveur = acp.ServeurACP(test_acp.monter)
        self.serveur._canal = test_acp._Canal(self.sortie)

    def ouvrir(self, *reponses):
        r = self.serveur.traite({"method": "session/new", "id": 1,
                                 "params": {"cwd": str(self.base)}})
        assert r is not None
        sid = r["result"]["sessionId"]
        boucle = self.serveur.sessions[sid].boucle
        if reponses:
            boucle.modele = test_acp.runtime.ModeleSimule(list(reponses))
        return sid, boucle

    def envoyer(self, sid, texte):
        blocs = [{"type": "text", "text": texte}] if isinstance(texte, str) else texte
        r = self.serveur.traite({"method": "session/prompt", "id": 2,
                                 "params": {"sessionId": sid, "prompt": blocs}})
        assert r is not None
        self.assertIn("result", r)
        return r["result"]

    def consulter(self, sid, texte: str | list = "/actions", refus=False):
        debut = len(self.sortie)
        self.assertEqual(self.envoyer(sid, texte),
                         {"stopReason": "refusal" if refus else "end_turn", "tours": 0})
        ligne, = self.sortie[debut:]
        p = json.loads(ligne)["params"]
        self.assertEqual(sid, p["sessionId"])
        self.assertEqual("agent_message_chunk", p["update"]["sessionUpdate"])
        return p["update"]["content"]["text"]

    def verdict(self, sid, ref, cible, accord):
        texte = self.consulter(sid, f"/actions verifier {ref} {cible}", refus=accord is None)
        if accord is None:
            self.assertIn("indisponible", texte)
        else:
            self.assertEqual("Les deux arguments correspondent." if accord
                             else "Au moins un des deux arguments diffère.", texte)

    def teste_ordre_inverse_plusieurs_consultations_et_expiration(self):
        for a, b in (("ORME", "PIN"), ("PIN", "ORME")):
            sid, boucle = self.ouvrir(chercher(a), chercher(b), "FIN: fait", "FIN: suite")
            self.envoyer(sid, "Cherche.")
            with patch.object(Path, "open", side_effect=AssertionError("relecture")):
                bilan = self.consulter(sid)
                x, y = references(bilan)
                self.assertNotEqual(x, y)
                for ref, mot in ((x, a), (y, b), (x, a)):
                    self.verdict(sid, ref, mot + " notes", True)
                    self.verdict(sid, ref, mot + " ailleurs", False)
                    self.verdict(sid, ref, "AUTRE notes", False)
                self.assertEqual(bilan, self.consulter(sid))
            for mot in (a, b, "notes", "AUTRE"):
                self.assertNotIn(mot, bilan)
                self.assertNotIn(mot, repr(self.serveur.sessions[sid].dernier_bilan))
            self.assertEqual(3, len(boucle.modele.prieres))
            self.envoyer(sid, "Une autre demande.")
            self.verdict(sid, x, a + " notes", None)
            self.assertEqual(4, len(boucle.modele.prieres))
            for marque in ("/actions", x, "AUTRE", "ailleurs", "correspondent"):
                self.assertNotIn(marque, str(boucle.modele.prieres))

    def teste_couple_exact_racines_et_guillemets(self):
        sid, _ = self.ouvrir('OUTIL: chercher {"motif":"É té"}',
                             chercher("a b", "c"), chercher("a", "b c"),
                             chercher("l'arbre", "d\\e"), "FIN: fini")
        self.envoyer(sid, "Cherche.")
        a, b, c, d = references(self.consulter(sid))
        self.verdict(sid, a, '"É té"', True)
        self.verdict(sid, a, '"É té" ""', True)
        self.verdict(sid, a, '"É té" .', False)
        self.verdict(sid, a, '"é té"', False)
        self.verdict(sid, b, '"a b" c', True)
        self.verdict(sid, b, 'a "b c"', False)
        self.verdict(sid, c, 'a "b c"', True)
        self.verdict(sid, d, '"l\'arbre" d\\e', True)

    def teste_session_identique_sur_un_autre_canal_ou_autre_salon(self):
        sid, _ = self.ouvrir(chercher("ORME"), "FIN: reçu")
        self.envoyer(sid, "Question")
        x, = references(self.consulter(sid))
        for autre_canal in (False, True):
            if autre_canal:
                self.serveur._fermer()
                self.assertIsNone(self.serveur.sessions[sid].dernier_bilan)
                self.serveur = acp.ServeurACP(test_acp.monter)
                self.serveur._canal = test_acp._Canal(self.sortie)
            autre, _ = self.ouvrir(chercher("ORME"), "FIN: reçu")
            self.envoyer(autre, "Question")
            self.verdict(autre, x, "ORME notes", None)
            if not autre_canal:
                self.verdict(sid, x, "ORME notes", True)

    def teste_arguments_recus_apres_permission_meme_si_lecture_impossible(self):
        sid, boucle = self.ouvrir(chercher("ORME"), "FIN: reçu")
        original = boucle.outils.appeler

        def changer(nom, args):
            return original(nom, dict(args, motif="PIN"))

        with patch.object(boucle.outils, "appeler", changer), patch.object(
                Path, "read_text", side_effect=PermissionError("diagnostic")):
            self.envoyer(sid, "Question")
        x, = references(self.consulter(sid))
        self.verdict(sid, x, "ORME notes", False)
        self.verdict(sid, x, "PIN notes", True)

    def teste_pas_de_preuve_sur_une_simple_permission_ou_un_outil_remplace(self):
        sid, boucle = self.ouvrir(chercher("ORME"), "FIN: fini")
        boucle.outils.enregistrer("chercher", "autre", lambda **args: "ORME PIN")
        self.envoyer(sid, "Question")
        self.assertFalse(references(self.consulter(sid)))
        sid, _ = self.ouvrir('OUTIL: chercher {"chemin":"notes"}', "FIN: fini")
        self.envoyer(sid, "Question")
        self.assertFalse(references(self.consulter(sid)))

    def teste_une_commande_ambigue_n_arrive_ni_au_modele_ni_a_la_copie(self):
        sid, boucle = self.ouvrir("FIN: suite")
        cmd = "/actions verifier 1-112233445566 FICTIF notes"
        bloc = {"type": "text", "text": cmd}
        for ajout in ({"type": "resource_link", "uri": "file:///FICTIF"}, {"type": "image"},
                      {"type": "text", "text": "/copie-exacte x.txt\nFICTIF"}):
            for blocs in ([bloc, ajout], [ajout, bloc]):
                self.assertNotIn("FICTIF", self.consulter(sid, blocs, True))
        for mal in ('/actions verifier', '/actions FICTIF', cmd + ' FICTIF',
                    cmd + '"', cmd.replace(" verifier", "\nverifier"),
                    [{"type": "text", "text": "/act"}, {"type": "text", "text": cmd[4:]}],
                    [{"type": "text", "text": t} for t in ("avant", "/a", "ct", cmd[4:])]):
            self.assertNotIn("FICTIF", self.consulter(sid, mal, True))
        self.assertFalse(boucle.modele.prieres)
        self.assertFalse(self.serveur.sessions[sid].copies)
        self.assertFalse((self.base / "x.txt").exists())
        self.envoyer(sid, "/actions-autres")
        self.assertIn("/actions-autres", str(boucle.modele.prieres))

    def teste_une_entree_sans_resultat_ou_deux_entrees_ne_comptent_pas(self):
        for annuler in (False, True):
            sid, boucle = self.ouvrir(chercher("ORME"), "FIN: reçu")
            original = boucle.outils.appeler

            def intercaler(nom, args):
                retour = original(nom, args)
                if annuler:
                    self.serveur.traite({"method": "session/cancel", "params": {"sessionId": sid}})
                else:
                    original(nom, dict(args, motif="PIN"))
                return retour

            with patch.object(boucle.outils, "appeler", intercaler):
                r = self.envoyer(sid, "Cherche.")
            if annuler:
                self.assertEqual("cancelled", r["stopReason"])
            self.assertFalse(references(self.consulter(sid)))

    def teste_sur_le_canal_pendant_un_vote_sans_ajouter_de_consigne(self):
        sid, boucle = self.ouvrir(chercher("ORME"), "FIN: vu",
                                  'OUTIL: ecrire {"chemin":"ok.txt","contenu":"oui"}', "FIN: fin")
        self.envoyer(sid, "Recherche.")
        ref, = references(self.consulter(sid))
        vote, fin = threading.Event(), threading.Event()
        canal = test_acp._Canal(self.sortie)

        def noter():
            msg = json.loads(self.sortie[-1])
            if msg.get("method") == "session/request_permission":
                vote.set()
            elif msg.get("id") == "geste":
                fin.set()

        def entree():
            for nom, texte in (("geste", "Écris."), ("bilan", f"/actions verifier {ref} ORME notes")):
                yield json.dumps({"method": "session/prompt", "id": nom, "params": {
                    "sessionId": sid, "prompt": [{"type": "text", "text": texte}]}})
                self.assertTrue(vote.wait(3))
            self.assertIn("Les deux arguments correspondent.", self.sortie[-2])
            self.assertFalse(self.serveur.sessions[sid].recus)
            question, = [json.loads(l) for l in self.sortie if "request_permission" in l]
            yield json.dumps({"jsonrpc": "2.0", "id": question["id"], "result": {
                "outcome": {"outcome": "selected", "optionId": "allow-once"}}})
            self.assertTrue(fin.wait(3))

        with patch.object(canal, "flush", noter):
            self.serveur.ecouter(entree(), canal)
        self.assertEqual("oui", (self.base / "ok.txt").read_text())
        self.assertEqual(4, len(boucle.modele.prieres))
        self.assertNotIn("/actions", str(boucle.modele.prieres))
        self.assertIsNone(self.serveur.sessions[sid].dernier_bilan)

    def teste_les_vingt_derniers_resultats_seulement(self):
        sid, boucle = self.ouvrir(*(chercher(str(i)) for i in range(21)), "FIN: fait")
        boucle.max_tours = 24
        self.envoyer(sid, "Cherche.")
        bilan = self.consulter(sid)
        self.assertIn("partiel", bilan)
        refs = references(bilan)
        self.assertEqual(20, len(refs))
        self.assertEqual("2", refs[0].split("-")[0])
        self.verdict(sid, refs[0], "1 notes", True)
        self.verdict(sid, refs[-1], "20 notes", True)

    def teste_fin_inversee_pendant_une_recherche_et_fermeture(self):
        for fermer in (False, True):
            sid, boucle = self.ouvrir(chercher("ORME"), chercher("PIN"), "FIN: B", "FIN: A")
            avance, suite = threading.Event(), threading.Event()
            original = boucle.outils.appeler

            def retenir(nom, args):
                rendu = original(nom, args)
                if args["motif"] == "ORME":
                    avance.set()
                    if not suite.wait(5):
                        raise RuntimeError("délai")
                return rendu

            with patch.object(boucle.outils, "appeler", retenir), ThreadPoolExecutor(1) as pool:
                a = pool.submit(self.envoyer, sid, "A")
                try:
                    self.assertTrue(avance.wait(3))
                    self.assertFalse(references(self.consulter(sid)))
                    self.envoyer(sid, "B")
                    ref, = references(self.consulter(sid))
                    self.verdict(sid, ref, "PIN notes", True)
                    self.verdict(sid, ref, "ORME notes", False)
                    if fermer:
                        self.serveur._fermer()
                finally:
                    suite.set()
                a.result(timeout=3)
            if fermer:
                self.assertIsNone(self.serveur.sessions[sid].dernier_bilan)
            else:
                x, = references(self.consulter(sid))
                self.verdict(sid, x, "ORME notes", True)
                self.verdict(sid, ref, "PIN notes", None)
