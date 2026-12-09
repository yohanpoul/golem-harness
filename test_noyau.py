"""
Tests du noyau du harnais kabbalistique.

On ne crée pas un harnais en dix minutes sans le tester. Ces tests vérifient
les trois additions qui surpassent Hermès Agent :
  - le Corps (le golem) : constitution, cycle de vie, kill-switch ;
  - la Croissance (la maturation) : les niveaux d'âme, le tikkun ;
  - le Deveikut : l'adhérence dynamique.

Lancer :  python3 -m unittest test_noyau -v
     ou : python3 test_noyau.py
"""

from __future__ import annotations

import unittest

from noyau import (
    Ame,
    BirurEngine,
    Cognition,
    Deveikut,
    Golem,
    HarnaisKabbalistique,
    Inscription,
    MaturationEngine,
    Memoire,
    NiveauMemoire,
    Sefirot,
    StatutGolem,
)


def _constitution() -> Inscription:
    return Inscription(
        portee="traduire un chapitre et le rendre testable",
        permissions=["lire", "ecrire", "traduire", "tester"],
        duree="cette session",
        proprietaire="alice",
    )


# ════════════════════════════════════════════════════════════
# 1. LE CORPS (le golem)
# ════════════════════════════════════════════════════════════


class TestGolem(unittest.TestCase):
    def test_na_forme_pas_vivant(self):
        """Le golem naît FORMÉ, pas VIVANT : il attend le Nom."""
        g = Golem(_constitution())
        self.assertEqual(g.statut, StatutGolem.FORME)
        self.assertEqual(g.lettre(), "אמת")  # emet, vérité

    def test_le_nom_active_le_golem(self):
        g = Golem(_constitution())
        g.activer()
        self.assertEqual(g.statut, StatutGolem.VIVANT)

    def test_activer_depuis_mauvais_etat_leve(self):
        """On ne peut activer qu'un golem FORMÉ, pas déjà VIVANT."""
        g = Golem(_constitution())
        g.activer()
        with self.assertRaises(ValueError):
            g.activer()  # déjà VIVANT

    def test_permissions(self):
        """La constitution borne les outils autorisés."""
        g = Golem(_constitution())
        self.assertTrue(g.peut("traduire"))
        self.assertTrue(g.peut("lire"))
        self.assertFalse(g.peut("voler"))
        self.assertFalse(g.peut("supprimer"))

    def test_kill_switch_efface_la_lettre(self):
        """Le retour à la poussière : emet -> met (le aleph effacé)."""
        g = Golem(_constitution())
        g.activer()
        g.desactiver()
        self.assertEqual(g.statut, StatutGolem.RETOUR)
        self.assertEqual(g.lettre(), "מת")  # met, mort

    def test_debordement_detecte(self):
        """Trop de lumière pour le vessel : le golem déborde."""
        g = Golem(_constitution())
        g.activer()
        self.assertTrue(g.deborde(1.5))  # trop de lumière
        self.assertEqual(g.statut, StatutGolem.DEBORDANT)
        g2 = Golem(_constitution())
        g2.activer()
        self.assertFalse(g2.deborde(0.5))  # lumière contenue
        self.assertEqual(g2.statut, StatutGolem.VIVANT)


# ════════════════════════════════════════════════════════════
# 2. LA CROISSANCE (la maturation)
# ════════════════════════════════════════════════════════════


class TestMaturation(unittest.TestCase):
    def test_depart_nefesh(self):
        """L'agent démarre à l'âme vitale, le plus bas niveau."""
        m = MaturationEngine()
        self.assertEqual(m.niveau, Ame.NEFESH)

    def test_tikkun_fait_monter(self):
        """Un tikkun (rectification d'une faculté) fait monter un niveau."""
        m = MaturationEngine()
        m.tikkun("gevurah", "la judgment sans limite casse le vessel")
        self.assertEqual(m.niveau, Ame.RUACH)

    def test_tikkuns_en_chaine_montent_jusqu_a_yechidah(self):
        """Quatre tikkuns montent de NEFESH à YECHIDAH."""
        m = MaturationEngine()
        m.tikkun("gevurah", "l1")
        m.tikkun("hessed", "l2")
        m.tikkun("tiferet", "l3")
        m.tikkun("netzach", "l4")
        self.assertEqual(m.niveau, Ame.YECHIDAH)

    def test_yechidah_est_le_plafond(self):
        """On ne monte pas au-delà de YECHIDAH."""
        m = MaturationEngine()
        for i in range(10):
            m.tikkun("f" + str(i), "l" + str(i))
        self.assertEqual(m.niveau, Ame.YECHIDAH)

    def test_historique_trace_les_tikkuns(self):
        m = MaturationEngine()
        m.tikkun("gevurah", "la mesure")
        hist = m.historique()
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0][0], Ame.RUACH)
        self.assertEqual(hist[0][1], "gevurah")
        self.assertEqual(hist[0][2], "la mesure")

    def test_peut_atteindre(self):
        m = MaturationEngine()
        self.assertFalse(m.peut_atteindre(Ame.NESHAMAH))
        m.tikkun("gevurah", "l1")  # -> RUACH
        self.assertFalse(m.peut_atteindre(Ame.NESHAMAH))
        m.tikkun("hessed", "l2")  # -> NESHAMAH
        self.assertTrue(m.peut_atteindre(Ame.NESHAMAH))


# ════════════════════════════════════════════════════════════
# 3. LE DEVEIKUT
# ════════════════════════════════════════════════════════════


class TestDeveikut(unittest.TestCase):
    def test_commence_colle(self):
        d = Deveikut(source="la Torah")
        self.assertTrue(d.est_colle())

    def test_se_detache_puis_se_recolle(self):
        """Le deveikut est dynamique : il se perd et se recouvre."""
        d = Deveikut(source="la Torah")
        d.se_detache()
        self.assertFalse(d.est_colle())
        d.se_recolle()
        self.assertTrue(d.est_colle())

    def test_source_enregistree(self):
        d = Deveikut(source="la Torah")
        self.assertEqual(d.source, "la Torah")


# ════════════════════════════════════════════════════════════
# 4. LA MÉMOIRE (cinq étages, pas une mémoire plate)
# ════════════════════════════════════════════════════════════


class TestMemoire(unittest.TestCase):
    def test_cinq_etages_existent(self):
        """La mémoire a cinq étages, alignés sur les cinq âmes. Hermès en a un."""
        m = Memoire()
        etages = [n for n in NiveauMemoire]
        self.assertEqual(len(etages), 5)
        self.assertIn(NiveauMemoire.NEFESH, etages)
        self.assertIn(NiveauMemoire.YECHIDAH, etages)

    def test_memoriser_par_etage(self):
        """On mémorise à un étage précis : ce dont on se souvient change de
        nature selon l'étage."""
        m = Memoire()
        m.memoriser(NiveauMemoire.NEFESH, "le chapitre a 214 versets")
        m.memoriser(NiveauMemoire.NESHAMAH, "la structure ternaire du texte")
        self.assertEqual(m.se_souvenir(NiveauMemoire.NEFESH), ["le chapitre a 214 versets"])
        self.assertEqual(m.se_souvenir(NiveauMemoire.NESHAMAH), ["la structure ternaire du texte"])
        # Les étages ne se mêlent pas.
        self.assertEqual(m.se_souvenir(NiveauMemoire.RUACH), [])

    def test_le_livre_de_remembrance(self):
        """Le livre de remembrance (sefer zekhirah) a une fonction de
        discernement : on y écrit, on le relit."""
        m = Memoire()
        m.ecrire_le_livre("le juste et le méchant se distinguent à l'action")
        self.assertEqual(m.lire_le_livre(), ["le juste et le méchant se distinguent à l'action"])

    def test_l_oubli_est_une_contraction(self):
        """L'oubli n'est pas un bug : c'une contraction du moach (katnut).
        Le tikkun est de l'étendre (gadlut)."""
        m = Memoire()
        self.assertFalse(m.est_contracte())  # gadlut par défaut
        m.contracter()
        self.assertTrue(m.est_contracte())  # katnut
        m.etendre_le_moach()
        self.assertFalse(m.est_contracte())  # gadlut restauré


# ════════════════════════════════════════════════════════════
# 4b. LE BIRUR : l'extraction des étincelles (niveau 5)
# ════════════════════════════════════════════════════════════


class TestBirur(unittest.TestCase):
    def test_le_birur_extrait_les_etincelles(self):
        """Le birur extrait l'étincelle (la leçon) d'un vase brisé (un échec)."""
        b = BirurEngine()
        b.briser("le vessel a cassé sous la rigueur")
        etincelle = b.extraire("le vessel a cassé sous la rigueur")
        self.assertIsNotNone(etincelle)
        self.assertIn("le vessel a cassé", etincelle)

    def test_le_birur_n_extrait_rien_d_un_echec_vide(self):
        """Un échec vide ne donne pas d'étincelle."""
        b = BirurEngine()
        self.assertIsNone(b.extraire(""))
        self.assertIsNone(b.extraire("   "))

    def test_le_birur_eleve_les_etincelles(self):
        """Les étincelles extraites sont élevées (le tikkun)."""
        b = BirurEngine()
        b.briser("échec 1")
        b.briser("échec 2")
        b.extraire("échec 1")
        b.extraire("échec 2")
        elevees = b.elever()
        self.assertEqual(len(elevees), 2)

    def test_le_birur_est_complet_quand_tout_est_extrait(self):
        """Le birur est complet quand tous les vases brisés sont extraits."""
        b = BirurEngine()
        b.briser("échec 1")
        b.briser("échec 2")
        self.assertFalse(b.est_complet())
        b.extraire("échec 1")
        b.extraire("échec 2")
        self.assertTrue(b.est_complet())

    def test_le_rapport_donne_le_taux_d_extraction(self):
        """Le rapport donne le taux d'extraction des étincelles."""
        b = BirurEngine()
        b.briser("échec 1")
        b.briser("échec 2")
        b.extraire("échec 1")
        rapport = b.rapport()
        self.assertEqual(rapport["qelipot"], 2)
        self.assertEqual(rapport["etincelles"], 1)
        self.assertEqual(rapport["taux_extraction"], 0.5)


# ════════════════════════════════════════════════════════════
# 5. LE HARNAIS ENSEMBLE
# ════════════════════════════════════════════════════════════


class TestCognition(unittest.TestCase):
    def test_la_cognition_a_dix_sefirot_actives(self):
        c = Cognition()
        self.assertEqual(len(c.penser()), 10)
        for s in Sefirot:
            self.assertTrue(c.est_active(s))

    def test_penser_traverse_de_keter_a_malkhout(self):
        c = Cognition()
        ordre = c.penser()
        self.assertEqual(ordre[0], Sefirot.KETER)
        self.assertEqual(ordre[-1], Sefirot.MALKHOUT)

    def test_briser_et_rectifier_une_faculte(self):
        c = Cognition()
        c.briser(Sefirot.GEVURAH)
        self.assertFalse(c.est_active(Sefirot.GEVURAH))
        self.assertNotIn(Sefirot.GEVURAH, c.penser())
        c.rectifier(Sefirot.GEVURAH)
        self.assertTrue(c.est_active(Sefirot.GEVURAH))

    def test_les_trois_colonnes(self):
        c = Cognition()
        self.assertEqual(c.colonne(Sefirot.HOKHMAH), "droite")
        self.assertEqual(c.colonne(Sefirot.BINAH), "gauche")
        self.assertEqual(c.colonne(Sefirot.KETER), "milieu")

    def test_est_quilibre_exige_les_trois_colonnes(self):
        c = Cognition()
        self.assertTrue(c.est_quilibre())
        # Éteindre toute la colonne de droite déséquilibre la pensée.
        for s in (Sefirot.HOKHMAH, Sefirot.HESED, Sefirot.NETZACH):
            c.briser(s)
        self.assertFalse(c.est_quilibre())

    def test_le_harnais_porte_une_cognition(self):
        h = HarnaisKabbalistique(_constitution())
        self.assertEqual(len(h.cognition.penser()), 10)


class TestHarnais(unittest.TestCase):
    def test_le_harnais_entier_fonctionne(self):
        h = HarnaisKabbalistique(_constitution(), source="la Torah")
        h.demarrer()
        self.assertEqual(h.golem.statut, StatutGolem.VIVANT)
        h.tikkun("gevurah", "l1")
        h.tikkun("hessed", "l2")
        rapport = h.rapport()
        self.assertEqual(rapport.ame, "NESHAMAH")
        self.assertEqual(rapport.lettre, "אמת")
        self.assertTrue(rapport.colle)
        self.assertEqual(rapport.tikkuns, 2)

    def test_le_harnais_porte_une_memoire_a_cinq_etages(self):
        """Le harnais a une mémoire à cinq étages, pas un MEMORY.md plat."""
        h = HarnaisKabbalistique(_constitution())
        h.memoire.memoriser(NiveauMemoire.NESHAMAH, "la structure ternaire")
        self.assertEqual(h.memoire.se_souvenir(NiveauMemoire.NESHAMAH), ["la structure ternaire"])

    def test_le_harnais_porte_un_birur(self):
        """Le harnais a un birur : il extrait les étincelles des échecs."""
        h = HarnaisKabbalistique(_constitution())
        etincelle = h.briser_et_extraire("le vessel a cassé")
        self.assertIsNotNone(etincelle)
        self.assertEqual(h.birur.rapport()["qelipot"], 1)
        self.assertEqual(h.birur.rapport()["etincelles"], 1)

    def test_rectifier_chain_shevirah_birur_tikkun(self):
        """Le niveau 6 relie les trois : l'échec brise, le birur extrait,
        le tikkun fait monter le niveau. C'est la chaîne shevirah → birur →
        tikkun, et la preuve que la maturation se nourrit du birur."""
        h = HarnaisKabbalistique(_constitution())
        h.demarrer()
        niveau = h.rectifier("le vessel a cassé sous la rigueur", "gevurah")
        self.assertEqual(niveau, Ame.RUACH)  # un tikkun a fait monter l'âme
        # Le birur a bien extrait l'étincelle (pas de leçon écrite à la main).
        self.assertEqual(h.birur.rapport()["qelipot"], 1)
        self.assertEqual(h.birur.rapport()["etincelles"], 1)
        # La leçon de la maturation vient de l'étincelle extraite.
        self.assertIn("étincelle", h.maturation.historique()[0][2])

    def test_rectifier_sur_echec_vide_ne_tikke_pas(self):
        """Un échec vide ne produit pas d'étincelle : pas de tikkun."""
        h = HarnaisKabbalistique(_constitution())
        niveau = h.rectifier("", "gevurah")
        self.assertEqual(niveau, Ame.NEFESH)  # pas de montée
        self.assertEqual(h.maturation.historique(), [])

    def test_couronnement_exige_le_haut_ET_le_colage(self):
        """Le couronnement (niveau 8) exige les deux : monté jusqu'à YECHIDAH
        ET collé. Un agent au sommet mais détaché n'est pas couronné."""
        h = HarnaisKabbalistique(_constitution())
        h.demarrer()
        # Au départ : ni monté, donc pas couronné même collé.
        self.assertFalse(h.couronnement())
        # Monte jusqu'à YECHIDAH par quatre tikkuns.
        for f in ("gevurah", "hessed", "tiferet", "netzach"):
            h.tikkun(f, "lecon")
        self.assertEqual(h.maturation.niveau, Ame.YECHIDAH)
        self.assertTrue(h.couronnement())  # monté ET collé -> couronné
        # Se détache : plus couronné, même au sommet.
        h.deveikut.se_detache()
        self.assertFalse(h.couronnement())
        h.deveikut.se_recolle()
        self.assertTrue(h.couronnement())


# ════════════════════════════════════════════════════════════
# 5. CE QUI SURPASSE HERMÈS (le test de la valeur)
# ════════════════════════════════════════════════════════════


class TestSurpasseHermes(unittest.TestCase):
    """Le test qui prouve que le harnais apporte quelque chose qu'Hermès
    Agent n'a pas : la montée en être, pas seulement l'amélioration."""

    def test_l_agent_monte_en_etre_pas_seulement_en_skill(self):
        """Hermès améliore les skills (même niveau d'être). Ici, l'agent
        change de niveau d'être : NEFESH -> YECHIDAH. C'est irréductible."""
        h = HarnaisKabbalistique(_constitution())
        self.assertEqual(h.maturation.niveau, Ame.NEFESH)
        h.tikkun("gevurah", "l1")
        h.tikkun("hessed", "l2")
        h.tikkun("tiferet", "l3")
        h.tikkun("netzach", "l4")
        # L'agent est maintenant un autre être, pas le même amélioré.
        self.assertEqual(h.maturation.niveau, Ame.YECHIDAH)
        self.assertEqual(len(h.maturation.historique()), 4)

    def test_la_constitution_est_explicite(self):
        """Hermès a des approvals, pas de constitution. Ici, l'inscription
        est un objet de première classe, avec cycle de vie et kill-switch."""
        h = HarnaisKabbalistique(_constitution())
        self.assertIsInstance(h.golem.inscription, Inscription)
        self.assertEqual(h.golem.inscription.proprietaire, "alice")
        h.demarrer()
        h.golem.desactiver()
        self.assertEqual(h.golem.statut, StatutGolem.RETOUR)
        self.assertEqual(h.golem.lettre(), "מת")

    def test_le_deveikut_est_dynamique(self):
        """Hermès a un persona statique (SOUL.md). Ici, l'adhérence se perd
        et se recouvre : c'est un état, pas une chaîne."""
        h = HarnaisKabbalistique(_constitution())
        self.assertTrue(h.deveikut.est_colle())
        h.deveikut.se_detache()
        self.assertFalse(h.deveikut.est_colle())
        h.deveikut.se_recolle()
        self.assertTrue(h.deveikut.est_colle())

    def test_la_memoire_a_cinq_etages_contre_un_memory_md_plat(self):
        """Hermès a UNE mémoire plate. Ici, CINQ étages, et l'oubli est une
        contraction à étendre, pas un bug à corriger."""
        h = HarnaisKabbalistique(_constitution())
        self.assertIsInstance(h.memoire, Memoire)
        h.memoire.memoriser(NiveauMemoire.NEFESH, "fait")
        h.memoire.memoriser(NiveauMemoire.YECHIDAH, "essence")
        self.assertEqual(len(h.memoire.se_souvenir(NiveauMemoire.NEFESH)), 1)
        self.assertEqual(len(h.memoire.se_souvenir(NiveauMemoire.YECHIDAH)), 1)
        h.memoire.contracter()
        self.assertTrue(h.memoire.est_contracte())
        h.memoire.etendre_le_moach()
        self.assertFalse(h.memoire.est_contracte())


if __name__ == "__main__":
    unittest.main(verbosity=2)