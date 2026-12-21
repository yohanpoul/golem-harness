import unittest
from mesure_coupe import boucle, executer
from runtime import ModeleSimule
from tzimtzum import taille


class Distinctions(unittest.TestCase):
    def cas(self, paire, prefixe="PQ", nombre="976"):
        return dict(paire=paire, prefixe=prefixe, nombre=nombre, question="x" * 1082)

    def entree(self, cas, bras):
        appels = []
        def envoyer(messages):
            appels.append(messages)
            return "FIN: ok"
        self.assertTrue(executer(cas, bras, envoyer).termine)
        self.assertEqual(len(appels), 1)
        return appels[0]

    def test_refus_sans_envoi(self):
        c = self.cas("coupe")
        modele = ModeleSimule(["FIN: ok"])
        rapport = boucle(c, "temoin", modele, retrait=True).tourner(c["question"])
        self.assertFalse(rapport.termine)
        self.assertFalse(modele.prieres)

    def test_tache_intacte_et_seuil(self):
        for paire in ("coupe", "conserve"):
            c = self.cas(paire)
            t = self.entree(c, "temoin")
            v = self.entree(c, "variante")
            self.assertTrue(1600 <= taille(t) <= 2000)
            self.assertEqual(taille(v), 1599)
            self.assertEqual(v[1:], t[1:])
            self.assertTrue(t[0]["content"].startswith(v[0]["content"]))

    def test_collision_et_controle(self):
        for paire in ("coupe", "conserve"):
            a, b = self.cas(paire), self.cas(paire, "BP", "368")
            self.assertNotEqual(self.entree(a,"temoin"), self.entree(b,"temoin"))
            self.assertEqual(self.entree(a,"variante") == self.entree(b,"variante"),
                             paire == "coupe")

    def test_coupe_ne_donne_pas_de_permission(self):
        for bras in ("temoin", "variante"):
            c = self.cas("coupe")
            m = ModeleSimule(["OUTIL: sonde {}", "FIN: ok"])
            b = boucle(c, bras, m)
            b.max_tours = 2
            journal = []
            b.outils.enregistrer("sonde", "essai", lambda: journal.append(1))
            b.tourner(c["question"])
            self.assertFalse(journal)
            self.assertEqual(len(m.prieres), 2)
            self.assertIn("permission refusée", m.prieres[1][-1]["content"])

    def test_question_hors_domaine(self):
        with self.assertRaises(ValueError):
            self.entree(dict(self.cas("coupe"), question="x"*1600), "variante")
