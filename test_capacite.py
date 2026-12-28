"""Contrats locaux de taille. Aucun client ni compteur distant."""
import json
import unittest
from unittest.mock import Mock, patch

import golem
from capacite import Fenetre, RefusContexte
from noyau import HarnaisKabbalistique, Inscription
from runtime import BoucleAgent, ModeleAPI, ModeleCLI, Outils


def demande(texte):
    return [{"role": "user", "content": texte}]


def boucle(modele, outils=None):
    h = HarnaisKabbalistique(Inscription(
        portee="test", permissions=["lire"], duree="un essai", proprietaire="test"))
    return BoucleAgent(h, modele, outils or Outils())


class TestCapacite(unittest.TestCase):
    def test_egalite_acceptee_et_refus_avant_transport(self):
        def taille(corps):
            return len(corps["messages"][-1]["content"].encode())

        transport = Mock(return_value={"choices": [{"message": {"content": "FIN: OK"}}]})
        m = ModeleAPI(model="m", max_tokens=8, transport=transport,
                      fenetre=Fenetre(32, taille))
        for t in ("a" * 23, "a" * 24):
            self.assertEqual(m.prier(demande(t)), "FIN: OK")
        with self.assertRaisesRegex(RefusContexte, "25"):
            m.prier(demande("a" * 23 + "é"))
        self.assertEqual(transport.call_count, 2)

    def test_compteur_isole_du_corps_et_reserve_lue_sur_la_requete(self):
        def compter(c):
            self.assertTrue(c["stream"])
            self.assertEqual(c["reasoning_effort"], "low")
            c["messages"][0]["content"] = "altéré"
            c["max_tokens"] = 0
            return 7

        def flux(url, entetes, c):
            self.assertEqual(c["messages"], demande("original"))
            self.assertEqual(c["max_tokens"], 3)
            yield 'data: {"choices":[{"delta":{"content":"OK"},"finish_reason":"stop"}]}'

        m = ModeleAPI(model="m", max_tokens=3, effort="low", transport_stream=flux,
                      fenetre=Fenetre(10, compter))
        self.assertEqual(m.prier(demande("original"), sur_delta=lambda _: None), "OK")
        m.max_tokens = 4
        with self.assertRaises(RefusContexte):
            m.prier(demande("original"), sur_delta=lambda _: None)

    def test_reserve_effective_anthropic_et_conversion_code_assist(self):
        for proto in ("anthropic", "code-assist"):
            compte = Mock(return_value=4)
            transport = Mock()
            m = ModeleAPI(model="m", protocole=proto, transport=transport,
                          max_tokens=9 if proto == "code-assist" else None,
                          fenetre=Fenetre(12, compte))
            with self.assertRaises(RefusContexte):
                m.prier([{"role": "system", "content": "cadre"},
                         {"role": "assistant", "content": "a"}] + demande("b"))
            transport.assert_not_called()
            corps = compte.call_args[0][0]
            if proto == "anthropic":
                self.assertEqual(corps["system"], "cadre")
                self.assertEqual(corps["max_tokens"], 4096)
            else:
                self.assertEqual(corps["request"]["contents"][0]["role"], "model")
                self.assertEqual(corps["request"]["generationConfig"]["maxOutputTokens"], 9)

    def test_echec_de_compte_sans_fuite_ni_faux_doublon(self):
        for essai in (-1, 1.5, True, None, OSError("information confidentielle")):
            transport = Mock(return_value={"choices": [{"message": {"content": "FIN: OK"}}]})
            compteur = Mock(side_effect=[essai, 1])
            m = ModeleAPI(model="m", transport=transport, max_tokens=8, fenetre=Fenetre(10, compteur))
            b = boucle(m)
            r = b.tourner("Même texte")
            self.assertFalse(r.termine or r.envoi_incertain)
            self.assertTrue(r.debordement)
            self.assertIn("compteur", r.avis or "")
            self.assertNotIn("confidentielle", str(r))
            self.assertEqual(r.tours, 0)
            transport.assert_not_called()
            self.assertTrue(b.tourner("Même texte").termine)
            transport.assert_called_once()

    def test_contrat_invalide_ou_sans_reserve(self):
        for limite in json.loads("[0, -1, true, 2.5]"):
            with self.assertRaises(ValueError):
                Fenetre(limite, len)
        with self.assertRaises(ValueError):
            Fenetre(1, json.loads("null"))
        for reserve in json.loads("[null, 0, false, -1, 2.5]"):
            transport = Mock()
            m = ModeleAPI(model="m", transport=transport, max_tokens=reserve,
                          fenetre=Fenetre(10, lambda c: 1))
            with self.assertRaisesRegex(RefusContexte, "réserve"):
                m.prier(demande("a"))
            transport.assert_not_called()

    def test_refus_apres_outil_et_voisin(self):
        c = Mock(side_effect=[1, 20, 1])
        retours = ['OUTIL: lire {"chemin":"fiche"}', "FIN: Oui"]
        transport = Mock(side_effect=[{"choices": [{"message": {"content": t}}]} for t in retours])
        m = ModeleAPI(model="m", transport=transport, max_tokens=1, fenetre=Fenetre(20, c))
        outils = Outils()
        lecture = Mock(return_value="la fiche")
        outils.enregistrer("lire", "lecture", lecture)
        b = boucle(m, outils)
        r = b.tourner("Lis")
        self.assertEqual(r.tours, 1)
        self.assertTrue(r.debordement and r.outil_appele)
        self.assertIn("Vérifie", r.avis or "")
        self.assertIn("la fiche", c.call_args[0][0]["messages"][-1]["content"])
        self.assertTrue(b.tourner("Lis").envoi_incertain)
        self.assertTrue(b.tourner("Autre").termine)
        lecture.assert_called_once()
        self.assertEqual(transport.call_count, 2)

    def test_processus_persistant_et_isole(self):
        compteur = Mock(side_effect=len)
        m = ModeleCLI(["agy"], "m", max_tokens=2, fenetre=Fenetre(16, compteur))
        proc = Mock()
        proc.poll.return_value = None
        proc.stdin.write.side_effect = len
        proc.stdout.readline.return_value = json.dumps({"event": "result", "result": {"response": "OK"}})
        m._proc = proc
        self.addCleanup(m.fermer)
        self.assertEqual(m.prier(demande("abcd")), "OK")
        with self.assertRaises(RefusContexte):
            m.prier(demande("12345"))
        with patch("runtime.subprocess.run") as run:
            with self.assertRaises(RefusContexte):
                m.prier_isole(demande("z" * 15))
            run.assert_not_called()
        self.assertEqual(m.prier(demande("1234")), "OK")
        self.assertEqual([x[0][0] for x in compteur.call_args_list],
                         ["abcd", "abcd\n\nOK\n\n12345", "z" * 15, "abcd\n\nOK\n\n1234"])
        self.assertEqual(proc.stdin.write.call_count, 2)

    def test_cli_court_et_inconnu(self):
        runner = Mock(return_value=(0, "OK", ""))
        m = ModeleCLI(["local"], "m", runner=runner, max_tokens=1, fenetre=Fenetre(3, len))
        with self.assertRaises(RefusContexte):
            m.prier(demande("abc"))
        runner.assert_not_called()
        self.assertEqual(m.prier(demande("ab")), "OK")
        self.assertEqual(ModeleCLI(["local"], "m", runner=runner).prier(demande("abc")), "OK")

    def test_premiere_mesure_apres_ouverture_sans_compteur(self):
        m = ModeleCLI(["agy"], "m", max_tokens=1)
        proc = Mock()
        proc.poll.return_value = None
        proc.stdin.write.side_effect = len
        proc.stdout.readline.return_value = json.dumps({"event": "result", "result": {"response": "OK"}})
        m._proc = proc
        self.addCleanup(m.fermer)
        self.assertEqual(m.prier(demande("commence")), "OK")
        self.assertFalse(m._echanges)
        m.fenetre = Fenetre(128, len)
        with self.assertRaisesRegex(RefusContexte, "incomplet"):
            m.prier(demande("suite"))
        proc.stdin.write.assert_called_once()

    def test_options_positives_avant_ouverture(self):
        for option in ("--max-tokens", "--seuil-debordement"):
            with patch("sys.stderr"), patch("golem._config.charger_env") as ouvrir:
                with self.assertRaises(SystemExit) as exc:
                    golem.principal([option, "0", "--modele", "simule", "--demo"])
                self.assertEqual(exc.exception.code, 2)
                ouvrir.assert_not_called()
