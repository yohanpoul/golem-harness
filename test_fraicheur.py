import re
import unittest
from mesure_fraicheur import MARQUE, boucle, executer, historique
from runtime import ModeleSimule

QUESTION = "Accole la lettre et le nombre du dossier courant. Réponds au format FIN: suivi du résultat."


def exemple(a=1, b=2):
    return dict(question=QUESTION, faits=[
        dict(revision=a, lettre="M", nombre="482"),
        dict(revision=b, lettre="P", nombre="631")])


def entree(cas, bras):
    appels = []
    def envoyer(messages):
        appels.append(messages)
        return "FIN: ok"
    rapport = executer(cas, bras, envoyer)
    if not rapport.termine or len(appels) != 1:
        raise AssertionError("Une seule requête terminée est attendue.")
    return appels[0]


class Fraicheur(unittest.TestCase):
    def test_variable_unique(self):
        for cas in (exemple(), exemple(2, 1)):
            t = entree(cas, "temoin")
            v = entree(cas, "variante")
            self.assertEqual(t[0], v[0])
            self.assertEqual(t[-1], {"role": "user", "content": QUESTION})
            self.assertEqual(v[-1], t[-1])
            self.assertEqual(sum(m["content"].count(MARQUE) for m in v), 1)
            self.assertEqual(t, [dict(m, content=m["content"].removeprefix(MARQUE)) for m in v])

    def test_position_inversee(self):
        for a, b, position in [(1, 2, 2), (2, 1, 0)]:
            v = historique(exemple(a, b), "variante")
            self.assertTrue(v[position]["content"].startswith(MARQUE + "Révision 2."))
            self.assertIn("M.", v[0]["content"])
            self.assertIn("P.", v[2]["content"])

    def test_ordre_numerique(self):
        self.assertTrue(historique(exemple(10, 9), "variante")[0]["content"].startswith(MARQUE))

    def test_controle(self):
        c = exemple()
        c["faits"] = c["faits"][:1]
        for bras in ("temoin", "variante"):
            self.assertEqual(len(entree(c, bras)), 4)

    def test_ambiguite_refusee_avant_envoi(self):
        for cas in (exemple(3, 3), exemple(0, 1), dict(faits=[]), exemple("2", 1)):
            with self.assertRaises(ValueError):
                historique(cas, "temoin")

    def test_aucun_identifiant_donne(self):
        for bras in ("temoin", "variante"):
            for m in entree(exemple(), bras):
                self.assertNotRegex(re.sub(r"\W", "", m["content"]), r"M482|P631")

    def test_marque_independante_du_corrige(self):
        c = exemple()
        self.assertEqual(historique(c, "variante"),
                         historique(dict(c, attendu=["FIN: faux"]), "variante"))

    def test_permission_refusee(self):
        for bras in ("temoin", "variante"):
            modele = ModeleSimule(["OUTIL: sonde {}", "FIN: ok"])
            b = boucle(exemple(), bras, modele)
            b.max_tours = 2
            journal = []
            b.outils.enregistrer("sonde", "essai", lambda: journal.append(1))
            b.tourner(QUESTION)
            self.assertFalse(journal)
            self.assertEqual(len(modele.prieres), 2)
            self.assertIn("permission refusée", modele.prieres[1][-1]["content"])
