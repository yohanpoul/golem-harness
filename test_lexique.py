"""Le lexique visible : la règle de Yohan, testée.

Golem s'inspire de la Kabbale à 100 % dans son code ; le client ne voit jamais
cette source. Ces tests verrouillent la règle : aucun mot de la source n'atteint
l'écran.
"""

import unittest

import lexique

from lexique import (alignement, capacite, etat_du_golem, lecons, niveau,
                     origine, retrait, statut_de)


from noyau import Ame, Golem, StatutGolem


class TestRetrait(unittest.TestCase):
    def test_le_retrait_est_dit_place_reservee(self):
        self.assertEqual(retrait(), "place réservée")


class TestMaturation(unittest.TestCase):
    """Les cinq étages de mémoire, dits en français."""

    ATTENDUES = {
        Ame.NEFESH: "mémoire des faits",
        Ame.RUACH: "mémoire du caractère",
        Ame.NESHAMAH: "mémoire de la compréhension",
        Ame.CHAYAH: "mémoire de l'identité",
        Ame.YECHIDAH: "mémoire de l'essentiel",
    }

    def test_chaque_etage_a_son_etiquette(self):
        for etage, attendue in self.ATTENDUES.items():
            dit = niveau(etage)
            self.assertIn(f"niveau {etage.value}/5", dit)
            self.assertIn(attendue, dit)

    def test_un_etage_donnc_par_son_nom_fonctionna(self):
        self.assertIn("niveau 1/5", niveau("NEFESH"))
        self.assertIn("niveau 1/5", niveau("nefesh"))

    def test_un_etage_inconu_ncasse_pas(self):
        self.assertEqual(niveau(None), "étape inconnue")
        self.assertEqual(niveau("zzz"), "étape inconnue")


class TestEtat(unittest.TestCase):
    """L'état de l'agent et son interrupteur de vie."""

    def test_les_cinq_statuts_sont_dits(self):
        self.assertEqual(statut_de(StatutGolem.POUSSIERE), "non formé")
        self.assertEqual(statut_de(StatutGolem.FORME), "formé, pas encore actif")
        self.assertEqual(statut_de(StatutGolem.VIVANT), "actif")
        self.assertEqual(statut_de(StatutGolem.DEBORDANT), "contexte saturé")
        self.assertEqual(statut_de(StatutGolem.RETOUR), "éteint")

    def test_n_statut_inconu_rend_sa_valeur(self):
        self.assertEqual(statut_de("bruit"), "bruit")

    def test_interruoteur_de_vie(self):
        self.assertEqual(etat_du_golem(Golem.LETTRE_VIE), "actif")
        self.assertEqual(etat_du_golem(Golem.LETTRE_MORT), "éteint")


class TestCapaciteEtOrigine(unittest.TestCase):

    def test_la_capact_cognitive_est_dite(self):
        self.assertEqual(capacite("katnut"), "restreinte")
        self.assertEqual(capacite("gadlut"), "étendue")
        self.assertEqual(capacite("transitional"), "intermédiaire")

    def test_l_origine_dun_chec_est_dite(self):
        self.assertEqual(origine("nogah"), "limite du contexte")
        self.assertEqual(origine("tumah"), "mauvais choix")


class TestAlignement(unittest.TestCase):

    def test_l_alignement_est_dit(self):
        self.assertEqual(alignement(True), "tenu")
        self.assertEqual(alignement(False), "détaché")

    def test_nlignement_numerique_est_dit(self):
        self.assertEqual(alignement(0.9), "tenu")
        self.assertEqual(alignement(0.2), "détaché")


class TestLecons(unittest.TestCase):
    """Le bilan des leçons, sans les noms des=qeliphoth."""

    def test_le_bilan_est_en_langage_courant(self):
        rapport = {"qelipot": 3, "etincelles": 5, "elevees": 1,
                   "par_klipah": {"nogah": 2, "tumah": 1}, "sur_288": 0.0125}
        texte = lecons(rapport)
        self.assertIn("échecs : 3", texte)
        self.assertIn("leçons recueillies : 5", texte)
        self.assertIn("leçons appliquées : 1", texte)
        self.assertIn("limite du contexte : 2", texte)
        self.assertIn("mauvais choix : 1", texte)

    def test_n_bilan_sans_origine_dit_aucune(self):
        rapport = {"qelipot": 1, "etincelles": 0, "elevees": 0,
                   "par_klipah": {}, "sur_288": 0}
        self.assertIn("par origine : aucune", lecons(rapport))


class TestAucunMotDeLaSource(unittest.TestCase):
    """Le test de la règle : rien de la source n'atteint l'écran."""

    def test_les_etquettes_ne_disent_pas_la_source(self):
        dits = []
        for table in (lexique.ETIQUETTES_AME, lexique.ETIQUETTES_STAT,
                      lexique.ETIQUETTES_CAPA, lexique.ETIQUETTES_ORIG):
            dits.extend(str(v).lower() for v in table.values())
        dits.extend([
            niveau(Ame.NEFESH), etat_du_golem(Golem.LETTRE_VIE),
            capacite("gadlut"), origine("nogah"), alignement(True),
            lecons({"qelipot": 1, "etincelles": 0, "elevees": 0,
                    "par_klipah": {}, "sur_288": 0}),
        ])
        ensemble = " ".join(dits)
        for mot in lexique.MOTS_DE_LA_SOURCE:
            self.assertNotIn(mot.lower(), ensemble)

    def test_le_lexique_coucre_toutes_les_pieces(self):
        self.assertEqual(len(lexique.ETIQUETTES_AME), len(Ame))
        self.assertEqual(len(lexique.ETIQUETTES_STAT), len(StatutGolem))


class SurfacesClient(unittest.TestCase):
    def verifier(self, texte):
        import re
        self.assertNotRegex(texte.casefold(), r"\bemet\b")
        for mot in (*lexique.MOTS_DE_LA_SOURCE, "torah", "cabalistique"):
            self.assertNotIn(mot.casefold(), texte.casefold(), mot)

    def test_documents_aide_demo(self):
        from pathlib import Path
        import subprocess
        import sys
        racine = Path(__file__).parent
        for doc in ("README.md", "avancement.html"):
            self.verifier((racine / doc).read_text())
        for option in ("--help", "--demo"):
            self.verifier(subprocess.check_output(
                [sys.executable, "-B", "golem.py", option], text=True, cwd=racine))

    def test_prompt_journal_et_installation(self):
        from golem import INDEX_MEMOIRE, LIVRE_ENTETE
        from runtime import BoucleAgent, ModeleSimule, construire_outils_defaut
        from noyau import HarnaisKabbalistique, Inscription
        from pathlib import Path
        journal = []
        b = BoucleAgent(
            HarnaisKabbalistique(Inscription("tâche", ["lire"]), source="la Torah"),
            ModeleSimule(["FIN: "]), construire_outils_defaut(Path.cwd()),
            journal=journal.append, seuil_debordement=1)
        self.verifier(b.prompt_constitution() + INDEX_MEMOIRE + LIVRE_ENTETE)
        rapport = b.tourner("exemple")
        self.assertTrue(rapport.debordement)
        self.verifier("\n".join(journal) + str(rapport.echec))


if __name__ == "__main__":
    unittest.main(verbosity=2)
