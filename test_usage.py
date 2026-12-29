"""Le bilan suit la tentative, même si deux tours partagent leur modèle."""
from __future__ import annotations

import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

from capacite import Fenetre
from noyau import HarnaisKabbalistique, Inscription
from runtime import BoucleAgent, ModeleAPI, ModeleCLI, Outils


def boucle(modele, flux=False):
    h = HarnaisKabbalistique(Inscription(
        portee="test", permissions=[], duree="essai", proprietaire="test"))
    return BoucleAgent(h, modele, Outils(), sur_delta=(lambda _: None) if flux else None)


def reponse(usage=None):
    return {"choices": [{"message": {"content": "FIN: OK"}}], "usage": usage}


def compte(n):
    return {"prompt_tokens": n, "completion_tokens": 2, "total_tokens": n + 2}


def lignes(*objets):
    return ["data: " + json.dumps(o) for o in objets]


class TestUsage(unittest.TestCase):
    def test_refus_sans_remise_puis_egalite_avec_mesure_unique(self):
        transport = Mock(return_value=reponse(compte(51)))
        taille = Mock(side_effect=[11, 10])
        b = boucle(ModeleAPI(model="m", max_tokens=5, fenetre=Fenetre(15, taille), transport=transport))
        self.assertEqual(b.tourner("A").appels, ())
        a, = b.tourner("A").appels
        self.assertEqual((a.estimation, a.reserve, a.entree, a.sortie, a.total), (10, 5, 51, 2, 53))
        self.assertEqual((transport.call_count, taille.call_count), (1, 2))

    def test_deux_fins_inversees_meme_client_meme_boucle(self):
        bloque, suite = threading.Event(), threading.Event()

        def transport(url, entetes, corps):
            if corps["messages"][-1]["content"] == "A":
                bloque.set()
                if not suite.wait(4):
                    raise AssertionError("second appel non atteint")
                return reponse(compte(30))
            return reponse(compte(85))

        b = boucle(ModeleAPI(model="m", transport=transport))
        with ThreadPoolExecutor(max_workers=2) as pool:
            premier = pool.submit(b.tourner, "A", ephemere=True)
            try:
                self.assertTrue(bloque.wait(4))
                deuxieme = pool.submit(b.tourner, "B", ephemere=True).result(3)
            finally:
                suite.set()
            un = premier.result(3)
        self.assertEqual((un.reponse, deuxieme.reponse), ("OK", "OK"))
        self.assertEqual([[a.total for a in r.appels] for r in (un, deuxieme)], [[32], [87]])

    def test_flux_openai_cache_inclus_et_bilan_repete(self):
        u = dict(compte(18), prompt_tokens_details={"cached_tokens": 13},
                 completion_tokens_details={"reasoning_tokens": 1})
        paquet = {"choices": [], "usage": u}
        source = lignes({"choices": [{"delta": {"content": "FIN: OK"}, "finish_reason": "stop"}]},
                        paquet, paquet)
        flux = Mock(return_value=source)
        r = boucle(ModeleAPI(model="m", transport_stream=flux), True).tourner("A")
        a, = r.appels
        self.assertEqual((a.entree, a.sortie, a.total, a.cache_lu), (18, 2, 20, 13))
        self.assertNotIn("stream_options", flux.call_args.args[2])

    def test_anthropic_amorce_et_deltas_ne_sadditionnent_pas(self):
        debut = {"type": "message_start", "message": {"usage": {
            "input_tokens": 11, "cache_read_input_tokens": 6,
            "cache_creation_input_tokens": 8, "output_tokens": 1}}}
        texte = {"type": "content_block_delta", "delta": {"text": "FIN: OK"}}
        fin = {"type": "message_stop"}
        for chiffres in ([], [3, 5, 5]):
            with self.subTest(chiffres=chiffres):
                deltas = [{"type": "message_delta", "usage": {"output_tokens": n}} for n in chiffres]
                flux = Mock(return_value=lignes(debut, texte, *deltas, fin))
                m = ModeleAPI(model="m", protocole="anthropic", transport_stream=flux)
                a, = boucle(m, True).tourner("A").appels
                self.assertEqual((a.entree, a.reserve), (25, 4096))
                self.assertEqual((a.sortie, a.total), (5, 30) if chiffres else (None, None))

    def test_code_assist_sous_response_et_total_avec_pensees(self):
        rep = {"response": {"candidates": [{"content": {"parts": [{"text": "FIN: OK"}]}}],
                            "usageMetadata": {"promptTokenCount": 13, "cachedContentTokenCount": 2,
                                              "candidatesTokenCount": 5, "thoughtsTokenCount": 4,
                                              "toolUsePromptTokenCount": 3, "totalTokenCount": 25}}}
        m = ModeleAPI(model="m", protocole="code-assist", transport=Mock(return_value=rep))
        a, = boucle(m).tourner("A").appels
        self.assertEqual((a.entree, a.sortie, a.cache_lu, a.total), (13, 5, 2, 25))

    def test_bilan_sans_fin_et_refus_de_relance(self):
        flux = Mock(return_value=lignes(
            {"choices": [{"delta": {"content": "FIN: OK"}}]},
            {"choices": [], "usage": compte(20)}))
        b = boucle(ModeleAPI(model="m", transport_stream=flux), True)
        r = b.tourner("A")
        self.assertTrue(r.envoi_incertain)
        self.assertEqual(r.appels[0].etat, "partiel")
        self.assertEqual(b.tourner("A").appels, ())
        self.assertEqual(flux.call_count, 1)

    def test_reponse_sans_chiffres_apres_declaration_ou_erreur(self):
        transport = Mock(side_effect=[reponse(compte(18)), reponse(), OSError("panne")])
        b = boucle(ModeleAPI(model="m", transport=transport))
        a, c, e = (b.tourner(t).appels[0] for t in ("a", "c", "e"))
        self.assertEqual([x.etat for x in (a, c, e)], ["complet", "absent", "absent"])
        self.assertEqual([x.total for x in (a, c, e)], [20, None, None])

    def test_mesure_douteuse_sans_effet_sur_le_texte(self):
        for valeur in (True, -1, 1.2, "privé", {}, [], 10**80):
            with self.subTest(valeur=valeur):
                u = dict(compte(10), prompt_tokens=valeur)
                m = ModeleAPI(model="m", transport=Mock(return_value=reponse(u)))
                r = boucle(m).tourner("A")
                self.assertEqual(r.reponse, "OK")
                self.assertEqual(r.appels[0].etat, "invalide")
                self.assertNotIn("privé", repr(r.appels))

    def test_programme_local_ne_declare_aucun_jeton(self):
        m = ModeleCLI(["test"], "m", runner=lambda *_: (0, "FIN: OK", ""))
        a, = boucle(m).tourner("A").appels
        self.assertEqual((a.etat, a.total), ("absent", None))

    def test_relecture_compte_ancien_invalide_ou_incomplet(self):
        from usage import Activite
        a, = boucle(ModeleAPI(model="m", transport=lambda *_: reponse(compte(3)))).tourner("A").appels
        suivi = Activite(tours=1, demandes=1, reponses=2, appels=(a,))
        memoire = json.loads(json.dumps(suivi.sauvegarder()))
        self.assertEqual(Activite.restaurer(memoire), suivi)
        self.assertIn("Le tour en cours est exclu", suivi.decrire(True))
        for mauvais in (None, {}, dict(memoire, tours=False), dict(memoire, duree=float("nan")),
                        dict(memoire, appels=[{"protocole": "nom privé"}]),
                        dict(memoire, appels=[dict(memoire["appels"][0], total=54)])):
            ancien = Activite.restaurer(mauvais)
            self.assertTrue(ancien.incomplet)
            self.assertNotIn("privé", ancien.decrire(False))

    def test_cache_non_renseigne_ne_vaut_pas_zero(self):
        paquet = {"content": [{"type": "text", "text": "FIN: OK"}],
                  "usage": {"input_tokens": 9, "output_tokens": 4}}
        m = ModeleAPI(model="m", protocole="anthropic", transport=Mock(return_value=paquet))
        a, = boucle(m).tourner("A").appels
        self.assertEqual((a.hors_cache, a.entree, a.total, a.etat), (9, None, None, "partiel"))
        self.assertIn("entrée hors cache 9", a.decrire(1))

    def test_aucun_double_compte_lors_du_refus_apres_lecture(self):
        retour = reponse(compte(16))
        retour["choices"][0]["message"]["content"] = 'OUTIL: lire {"chemin":"fiche"}'
        transport = Mock(return_value=retour)
        m = ModeleAPI(model="m", max_tokens=6, transport=transport,
                      fenetre=Fenetre(32, Mock(side_effect=[26, 27])))
        h = HarnaisKabbalistique(Inscription(
            portee="test", permissions=["lire"], duree="essai", proprietaire="test"))
        outils = Outils()
        outils.enregistrer("lire", "lecture", lambda chemin: "lu")
        r = BoucleAgent(h, m, outils).tourner("Lis la fiche")
        self.assertTrue(r.debordement and r.outil_appele)
        self.assertEqual([a.total for a in r.appels], [18])
        transport.assert_called_once()
