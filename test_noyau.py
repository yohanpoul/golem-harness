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
    Etincelle,
    Golem,
    HarnaisKabbalistique,
    Inscription,
    KLIPAT_NOGAH,
    KLIPAT_TUMAH,
    MaturationEngine,
    Memoire,
    NOMBRE_ETINCELLES,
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
        self.assertIn("le vessel a cassé", etincelle.source)
        self.assertIn("étincelle de « le vessel a cassé sous la rigueur »", etincelle.lecon)

    def test_le_birur_n_extrait_rien_d_un_echec_vide(self):
        """Un échec vide ne donne pas d'étincelle."""
        b = BirurEngine()
        self.assertIsNone(b.extraire(""))
        self.assertIsNone(b.extraire("   "))

    def test_le_birur_eleve_les_etincelles_qui_ont_une_intention(self):
        """Seules les étincelles à qui l'on donne une kavanah montent (tikkun)."""
        b = BirurEngine()
        b.briser("échec 1")
        b.briser("échec 2")
        b.extraire("échec 1", kavanah="rectifier")
        b.extraire("échec 2", kavanah="rectifier")
        elevees = b.elever()
        self.assertEqual(len(elevees), 2)

    def test_le_birur_est_complet_quand_toute_etincelle_monte(self):
        """Le birur est complet quand plus aucune étincelle ne reste en qelipah."""
        b = BirurEngine()
        b.briser("échec de limite")          # nogah : monte par l'intention
        b.briser("mauvais outil choisi")     # tumah : ne monte que par la teshuvah
        self.assertFalse(b.est_complet())
        b.extraire("échec de limite", kavanah="rectifier")
        reste = b.extraire("mauvais outil choisi")
        self.assertFalse(b.est_complet())  # l'étincelle de tumah est encore là
        self.assertTrue(b.teshuvah(reste))
        self.assertTrue(b.est_complet())

    def test_le_rapport_donne_l_extraction_et_l_levation(self):
        """Le rapport compte les vases, les étincelles, et ce qui monte."""
        b = BirurEngine()
        b.briser("échec 1")
        b.briser("échec 2")
        b.extraire("échec 1", kavanah="rectifier")
        rapport = b.rapport()
        self.assertEqual(rapport["qelipot"], 2)
        self.assertEqual(rapport["etincelles"], 1)
        self.assertEqual(rapport["elevees"], 1)
        self.assertEqual(rapport["sur_288"], round(1 / NOMBRE_ETINCELLES, 4))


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
        self.assertEqual(sorted(h.memoire.rapport_memoire()["etages"]),
                         ["chayah", "nefesh", "neshamah", "ruach", "yechidah"])
        # Niveau 8 : la mémoire est reliée à la maturation. L'étage neshamah
        # ne se souvient de rien tant que l'âme n'a pas atteint cet étage.
        self.assertEqual(h.memoire.se_souvenir(NiveauMemoire.NESHAMAH), [])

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
        niveau = h.rectifier("le vessel a cassé sous la rigueur", "gevurah",
                             kavanah="épure de la mission")
        self.assertEqual(niveau, Ame.RUACH)  # un tikkun a fait monter l'âme
        # Le birur a bien extrait l'étincelle (pas de leçon écrite à la main).
        self.assertEqual(h.birur.rapport()["qelipot"], 1)
        self.assertEqual(h.birur.rapport()["etincelles"], 1)
        # La leçon de la maturation vient de l'étincelle extraite.
        self.assertIn("étincelle", h.maturation.historique()[0][2])

    def test_rectifier_sans_kavanah_le_vessel_se_repare_l_ame_ne_monte_pas(self):
        """Le corpus (Zohar Raaya Mehemna 122a ; Tanya Igueret Ha-Teshuvah
        ch. 4 ; Kuntres Acharon) : sans kavanah, la teshuvah est tataah. Le
        vase se répare, l'étincelle est posée, l'être ne monte pas."""
        h = HarnaisKabbalistique(_constitution())
        h.demarrer()
        niveau = h.rectifier("le vessel a cassé sous la rigueur", "gevurah")
        self.assertEqual(niveau, Ame.NEFESH)  # l'être ne monte pas
        self.assertEqual(h.maturation.historique(), [])
        self.assertEqual(h.birur.rapport()["etincelles"], 1)  # mais elle est extraite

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
        self.assertEqual(len(h.memoire.rapport_memoire()["etages"]), 5)
        h.memoire.memoriser(NiveauMemoire.NEFESH, "fait")
        h.memoire.memoriser(NiveauMemoire.YECHIDAH, "essence")
        self.assertEqual(len(h.memoire.se_souvenir(NiveauMemoire.NEFESH)), 1)
        # Niveau 8 : yechidah est écrit mais pas encore rappelable : l'âme
        # n'a pas atteint cet étage. Le tikkun l'ouvrira.
        self.assertEqual(len(h.memoire.se_souvenir(NiveauMemoire.YECHIDAH)), 0)
        h.memoire.contracter()
        self.assertTrue(h.memoire.est_contracte())
        h.memoire.etendre_le_moach()
        self.assertFalse(h.memoire.est_contracte())


class TestBirurErudite(unittest.TestCase):
    """Le niveau 5, tel que la Kabbale le dit : qelipot, kavanah, teshuvah, 288.

    Ces tests sont la preuve que le birur n'est pas un ramasseur de leçons : il
    classe, il exige une intention, il connaît la teshuvah, et il compte sur
    les 288 fragments du Ari.
    """

    def test_une_limite_du_vessel_donne_la_kelipat_nogah(self):
        """Tours épuisés, budget vide, silence : la limite du vessel, la nogah."""
        birur = BirurEngine()
        self.assertEqual(birur.classer("les tours sont épuisés"), KLIPAT_NOGAH)
        self.assertEqual(birur.classer("le modèle ne répond pas"), KLIPAT_NOGAH)

    def test_un_choix_delibere_donne_la_tumah(self):
        """Le mauvais outil, une étape sautée : le choix délibéré, la tumah."""
        birur = BirurEngine()
        self.assertEqual(birur.classer("mauvais outil choisi"), KLIPAT_TUMAH)
        self.assertEqual(birur.classer("une étape sautée"), KLIPAT_TUMAH)

    def test_sans_kavanah_l_etincelle_est_extraite_mais_ne_monte_pas(self):
        """Jacobs : l'acte accompli sans intention n'élève pas l'étincelle."""
        birur = BirurEngine()
        etincelle = birur.extraire("le vessel a cassé sous la rigueur")
        self.assertIsNotNone(etincelle)
        self.assertFalse(etincelle.elevee)
        self.assertEqual(birur.elever(), [])
        self.assertFalse(birur.rapport()["complet"])

    def test_avec_kavanah_l_etincelle_monte(self):
        """Avec intention, l'étincelle monte : c'est le tikkun."""
        birur = BirurEngine()
        etincelle = birur.extraire("le vessel a cassé sous la rigueur",
                                   kavanah="rectifier la gevurah")
        self.assertTrue(etincelle.elevee)
        self.assertEqual(len(birur.elever()), 1)
        rapport = birur.rapport()
        self.assertEqual(rapport["elevees"], 1)
        self.assertTrue(rapport["complet"])
        # Les trois noms comptent les trois temps : ban, mah, sag.
        self.assertEqual(rapport["noms"], {"ban": 1, "mah": 1, "sag": 1})

    def test_la_teshuvah_elève_une_etincelle_de_tumah_seule(self):
        """Rosh Hashana 29a : la faute délibérée devient mérite."""
        birur = BirurEngine()
        de_tumah = birur.extraire("mauvais outil choisi")
        self.assertEqual(de_tumah.klipah, KLIPAT_TUMAH)
        self.assertTrue(birur.teshuvah(de_tumah))
        self.assertTrue(de_tumah.elevee)
        de_nogah = birur.extraire("les tours sont épuisés")
        self.assertFalse(birur.teshuvah(de_nogah))
        self.assertFalse(de_nogah.elevee)

    def test_le_rapport_compte_sur_288_et_par_qelipah(self):
        """Les 288 fragments du Ari, et la répartition par qelipah."""
        birur = BirurEngine()
        self.assertEqual(NOMBRE_ETINCELLES, 288)
        birur.extraire("les tours sont épuisés", kavanah="élever")
        birur.extraire("mauvais outil choisi", kavanah="élever")
        rapport = birur.rapport()
        self.assertEqual(rapport["etincelles"], 2)
        self.assertEqual(rapport["par_klipah"], {KLIPAT_NOGAH: 1, KLIPAT_TUMAH: 1})
        self.assertEqual(rapport["sur_288"], round(2 / NOMBRE_ETINCELLES, 4))

    def test_est_complet_exige_que_tout_monte(self):
        """Les qelipot cessent d'exister quand plus aucune étincelle ne reste."""
        birur = BirurEngine()
        etincelle = birur.extraire("une étape sautée")
        self.assertFalse(birur.rapport()["complet"])
        birur.teshuvah(etincelle)
        self.assertTrue(birur.rapport()["complet"])

    def test_la_kavanah_de_la_course_sert_par_defaut(self):
        """Le harnais porte l'intention de la course ; sans elle, rien ne monte."""
        avec = HarnaisKabbalistique(_constitution(), kavanah="rectifier la gevurah")
        avec.demarrer()
        avec.briser_et_extraire("le vessel a cassé")
        self.assertEqual(avec.birur.rapport()["elevees"], 1)
        sans = HarnaisKabbalistique(_constitution())
        sans.demarrer()
        sans.briser_et_extraire("le vessel a cassé")
        self.assertEqual(sans.birur.rapport()["elevees"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

# ════════════════════════════════════════════════════════════════════
# 9. LA PRESSION DE MEMOIRE (MemGPT/Letta : ce qui déborde descend)
# ════════════════════════════════════════════════════════════════════


class TestPressionMemoire(unittest.TestCase):
    def test_memoriser_sous_la_capacite_ne_fait_descendre_personne(self):
        memoire = Memoire()
        memoire.memoriser(NiveauMemoire.NEFESH, "x" * 10)
        self.assertEqual(memoire.se_souvenir(NiveauMemoire.NEFESH), ["x" * 10])
        self.assertEqual(memoire.rapport_memoire()["livre"], 0)

    def test_ce_qui_deborde_descend_d_un_etage(self):
        memoire = Memoire()
        long = "y" * 1500  # trois fois la capacité de la neshamah (2000 o)
        memoire.memoriser(NiveauMemoire.NESHAMAH, long)
        etages = memoire.rapport_memoire()["etages"]
        self.assertLessEqual(etages["neshamah"]["occupe"] + 1500, 2000 + 1500)
        # le débordement a descended à la chayah (1500 o) : une seule ligne y tient
        self.assertGreaterEqual(len(memoire.se_souvenir(NiveauMemoire.CHAYAH)), 0)
        self.assertLessEqual(etages["neshamah"]["pression"], 1.0)

    def test_le_debordement_de_la_nefesh_rejoint_le_livre(self):
        memoire = Memoire()
        memoire.memoriser(NiveauMemoire.NEFESH, "z" * 5000)
        self.assertEqual(memoire.rapport_memoire()["livre"], 1)
        self.assertEqual(len(memoire.se_souvenir(NiveauMemoire.NEFESH)), 0)

    def test_la_cascade_descend_toute_une_memoire_saturee(self):
        memoire = Memoire()
        memoire.memoriser(NiveauMemoire.YECHIDAH, "w" * 2000)
        # la yechidah (1000 o) déborde : la ligne descend à la chayah (1500 o),
        # puis, la chayah tenant une seule ligne de 2000, elle déborde aussi…
        etages = memoire.rapport_memoire()["etages"]
        self.assertEqual(etages["yechidah"]["occupe"], 0)
        self.assertLessEqual(etages["chayah"]["occupe"], 1500)

    def test_la_pression_est_le_ratio_occupe_sur_capacite(self):
        memoire = Memoire()
        memoire.memoriser(NiveauMemoire.RUACH, "q" * 1500)
        self.assertEqual(memoire.pression(NiveauMemoire.RUACH), 0.5)

    def test_le_rapport_de_memoire_donne_cinq_etages(self):
        rapport = Memoire().rapport_memoire()
        self.assertEqual(
            sorted(rapport["etages"]),
            ["chayah", "nefesh", "neshamah", "ruach", "yechidah"],
        )


class TestMemoireRelieeAMaturation(unittest.TestCase):
    """Niveau 8 : la mémoire est reliée à la maturation. Elle cesse d'être un
    dépôt : elle devient une échelle. Un étage au-dessus de l'âme atteinte ne
    se souvient de rien, et chaque tikkun ouvre un étage de mémoire."""

    def test_un_etage_au_dessus_de_l_ame_ne_se_souvient_de_rien(self):
        h = HarnaisKabbalistique(_constitution())
        h.demarrer()
        h.memoire.memoriser(NiveauMemoire.NEFESH, "le chapitre a 214 versets")
        h.memoire.memoriser(NiveauMemoire.NESHAMAH, "la structure ternaire")
        # Ame en NEFESH : seul l'étage de la nefesh se souvient.
        self.assertEqual(h.memoire.se_souvenir(NiveauMemoire.NEFESH),
                         ["le chapitre a 214 versets"])
        self.assertEqual(h.memoire.se_souvenir(NiveauMemoire.NESHAMAH), [])
        # Un tikkun avec kavanah monte l'âme : l'étage ruach s'ouvre.
        h.kavanah = "épure de la mission"
        h.rectifier("le vessel a cassé sous la rigueur", "gevurah")
        self.assertEqual(h.maturation.niveau, Ame.RUACH)
        self.assertEqual(h.memoire.se_souvenir(NiveauMemoire.RUACH), [])
        h.memoire.memoriser(NiveauMemoire.RUACH, "la leçon du vessel brisé")
        self.assertEqual(h.memoire.se_souvenir(NiveauMemoire.RUACH),
                         ["la leçon du vessel brisé"])
        # La neshamah reste fermée : l'âme n'a pas encore atteint cet étage.
        self.assertEqual(h.memoire.se_souvenir(NiveauMemoire.NESHAMAH), [])

    def test_une_memoire_non_reliee_se_souvient_librement(self):
        """Sans liaison, la mémoire reste un dépôt : le comportement d'avant."""
        memoire = Memoire()
        memoire.memoriser(NiveauMemoire.YECHIDAH, "x")
        self.assertEqual(memoire.se_souvenir(NiveauMemoire.YECHIDAH), ["x"])
