"""test_partzufim.py — les tests de l'orchestration (niveau 7).

On teste les MÉCANISMES (hitkalelut, zivvug, hystérésis, cascade,
orientation) et le branchement des six Partzufim sur le harnais Golem.
"""

from __future__ import annotations

import unittest

from noyau import (
    Ame,
    HarnaisKabbalistique,
    Inscription,
    Sefirot,
    StatutGolem,
)
from partzufim import (
    FACULTES,
    Ordonnanceance,
    Partzuf,
    Regulateur,
    Zivvug,
    abba,
    arikh_anpin,
    atik_yomin,
    imma,
    nukva,
    zeir_anpin,
)


def _harnais() -> HarnaisKabbalistique:
    """Un harnais démarré, prêt à être orchestré."""
    inscription = Inscription(
        portee="tester l'orchestration",
        permissions=["lire", "ecrire"],
        duree="cette session",
        proprietaire="alice",
    )
    harnais = HarnaisKabbalistique(inscription, source="la Torah")
    harnais.demarrer()
    return harnais


def _etat(nom: str, source: str, sante: float):
    """Un EtatPartzuf aux dix facultés égales à `sante` (pour le régulateur)."""
    p = Partzuf()
    p.name = nom
    p.source_sephirah = source
    for f in FACULTES:
        p.poser_faculte(f, sante)
    return p.evalue()


# ════════════════════════════════════════════════════════════════
# La hitkalelut : chaque Partzuf contient un micro-Arbre de dix facultés
# ════════════════════════════════════════════════════════════════


class TestHitkalelut(unittest.TestCase):
    def test_dix_facultes(self):
        p = Partzuf()
        self.assertEqual(set(p.facultes.keys()), set(FACULTES))
        self.assertEqual(len(p.facultes), 10)

    def test_poser_faculte_borne_entre_zero_et_un(self):
        p = Partzuf()
        p.poser_faculte("keter", 5.0)
        self.assertEqual(p.faculte("keter"), 1.0)
        p.poser_faculte("binah", -2.0)
        self.assertEqual(p.faculte("binah"), 0.0)

    def test_remplir_n_ajoute_que_des_facultes_connues(self):
        p = Partzuf()
        p.remplir({"keter": 0.9, "inconnue": 0.5})
        self.assertEqual(p.faculte("keter"), 0.9)
        self.assertNotIn("inconnue", p.facultes)

    def test_overall_tiferet_compte_double(self):
        # tiferet à 1.0 pèse double : il doit monter l'overall plus qu'une
        # autre faculté à 1.0.
        avec_tiferet = Partzuf()
        avec_tiferet.poser_faculte("tiferet", 1.0)
        avec_chokhmah = Partzuf()
        avec_chokhmah.poser_faculte("chokhmah", 1.0)
        self.assertGreater(avec_tiferet.overall, avec_chokhmah.overall)

    def test_mochin_katnut_quand_le_haut_est_trop_faible(self):
        p = Partzuf()
        for f in FACULTES:
            p.poser_faculte(f, 0.2)  # haut = 0.2 < 0.3
        self.assertEqual(p.mochin, "katnut")

    def test_mochin_gadlut_quand_le_haut_est_haut_et_le_bas_vivant(self):
        p = Partzuf()
        for f in FACULTES:
            p.poser_faculte(f, 0.7)  # haut = 0.7 > 0.6, bas = 0.7 > 0.4
        self.assertEqual(p.mochin, "gadlut")

    def test_mochin_transitional_entre_les_deux(self):
        p = Partzuf()
        for f in FACULTES:
            p.poser_faculte(f, 0.45)  # haut = 0.45 : ni < 0.3 ni > 0.6
        self.assertEqual(p.mochin, "transitional")


# ════════════════════════════════════════════════════════════════
# Le ZIVVUG : le couplage Abba <-> Imma, le plus faible limite
# ════════════════════════════════════════════════════════════════


class TestZivvug(unittest.TestCase):
    def test_actif_quand_les_deux_sont_hauts_et_proches(self):
        z = Zivvug()
        etat = z.couple(0.7, 0.7)
        self.assertEqual(etat.etat, "actif")
        self.assertEqual(etat.mochin, 0.7)  # min × coupling = 0.7 × 1.0
        self.assertIsNone(etat.limitant)

    def test_le_plus_faible_limite_le_resultat(self):
        z = Zivvug()
        # Imma faible : c'est elle qui limite, et le delta grand bloque.
        etat = z.couple(0.8, 0.2)
        self.assertEqual(etat.limitant, "imma")
        self.assertEqual(etat.etat, "bloque")  # delta = 0.6 > 0.30
        self.assertEqual(etat.mochin, 0.0)

    def test_bloque_quand_l_un_est_trop_faible(self):
        z = Zivvug()
        etat = z.couple(0.9, 0.25)  # imma < 0.3
        self.assertEqual(etat.etat, "bloque")
        self.assertEqual(etat.mochin, 0.0)

    def test_partiel_entre_actif_et_bloque(self):
        z = Zivvug()
        etat = z.couple(0.7, 0.5)  # delta = 0.2 : ni < 0.15 ni > 0.30
        self.assertEqual(etat.etat, "partiel")
        self.assertAlmostEqual(etat.mochin, 0.5 * 0.8, places=4)

    def test_transfere_mochin(self):
        z = Zivvug()
        self.assertEqual(z.transfere_mochin(0.7, 0.7), 0.7)
        self.assertEqual(z.transfere_mochin(0.8, 0.2), 0.0)

    def test_renforcement_mutuel(self):
        z = Zivvug()
        z.renforcement_mutuel(insight=True)
        z.renforcement_mutuel(causal=True)
        boosts = z.boosts
        self.assertGreater(boosts["imma"], 0.0)  # l'insight booste Imma
        self.assertGreater(boosts["abba"], 0.0)  # la validation booste Abba


# ════════════════════════════════════════════════════════════════
# Le Régulateur : hystérésis + cascade
# ════════════════════════════════════════════════════════════════


class TestRegulateur(unittest.TestCase):
    def test_force_katnut_si_score_trop_bas(self):
        r = Regulateur()
        etats = {"abba": _etat("abba", "chokhmah", 0.3)}  # overall 0.3 < 0.4
        self.assertTrue(r.force_katnut("abba", etats))

    def test_pas_de_force_katnut_si_score_haut(self):
        r = Regulateur()
        etats = {"abba": _etat("abba", "chokhmah", 0.7)}
        self.assertFalse(r.force_katnut("abba", etats))

    def test_cascade_atik_degrade_tombe_sur_tout_l_arbre(self):
        r = Regulateur()
        etats = {
            "atik_yomin": _etat("atik_yomin", "keter", 0.3),  # dégradé (< 0.5)
            "abba": _etat("abba", "chokhmah", 0.7),           # fort seul
        }
        self.assertTrue(r.force_katnut("abba", etats))  # la cascade l'emporte

    def test_imma_katnut_force_zeir_anpin_katnut(self):
        r = Regulateur()
        etats = {
            "imma": _etat("imma", "binah", 0.2),        # imma en katnut
            "zeir_anpin": _etat("zeir_anpin", "tiferet", 0.7),
        }
        self.assertTrue(r.force_katnut("zeir_anpin", etats))

    def test_hysteresis_le_retour_exige_plus_que_la_chute(self):
        r = Regulateur()
        # overall = 0.5 : au-dessus de 0.4 (pas de chute) mais sous 0.6
        # (pas de retour). Le Partzuf reste où il est : pas de flip-flop.
        etats = {"abba": _etat("abba", "chokhmah", 0.5)}
        self.assertFalse(r.peut_revenir_gadlut("abba", etats))

    def test_peut_revenir_gadlut_si_score_haut_et_atik_sain(self):
        r = Regulateur()
        etats = {
            "atik_yomin": _etat("atik_yomin", "keter", 0.8),
            "abba": _etat("abba", "chokhmah", 0.7),
        }
        self.assertTrue(r.peut_revenir_gadlut("abba", etats))

    def test_atik_degrade_bloque_le_retour(self):
        r = Regulateur()
        etats = {
            "atik_yomin": _etat("atik_yomin", "keter", 0.3),  # dégradé
            "abba": _etat("abba", "chokhmah", 0.7),
        }
        self.assertFalse(r.peut_revenir_gadlut("abba", etats))


# ════════════════════════════════════════════════════════════════
# Les six Partzufim se nourrissent du harnais Golem
# ════════════════════════════════════════════════════════════════


class TestSixPartzufim(unittest.TestCase):
    def test_chaque_partzuf_a_sa_sefira_source(self):
        h = _harnais()
        self.assertEqual(atik_yomin(h).source_sephirah, "keter")
        self.assertEqual(arikh_anpin(h).source_sephirah, "keter")
        self.assertEqual(abba(h).source_sephirah, "chokhmah")
        self.assertEqual(imma(h).source_sephirah, "binah")
        self.assertEqual(zeir_anpin(h).source_sephirah, "tiferet")
        self.assertEqual(nukva(h).source_sephirah, "malkuth")

    def test_atik_yomin_reflete_la_sante_du_golem(self):
        h = _harnais()
        self.assertGreater(atik_yomin(h).faculte("keter"), 0.5)  # vivant
        h.golem.desactiver()  # kill-switch
        self.assertLess(atik_yomin(h).faculte("keter"), 0.5)  # tout retombe

    def test_arikh_anpin_monte_avec_l_ame(self):
        h = _harnais()
        bas = arikh_anpin(h).faculte("keter")  # NEFESH
        h.tikkun("binah", "structure")
        h.tikkun("yesod", "lien")
        h.tikkun("malkuth", "acte")
        h.tikkun("hesed", "don")
        haut = arikh_anpin(h).faculte("keter")  # YECHIDAH
        self.assertGreater(haut, bas)

    def test_arikh_anpin_orientation_vient_du_deveikut(self):
        h = _harnais()
        self.assertEqual(arikh_anpin(h).orientation, "panim")  # collé
        h.deveikut.se_detache()
        self.assertEqual(arikh_anpin(h).orientation, "akhor")  # détaché

    def test_abba_se_nourrit_du_birur(self):
        h = _harnais()
        self.assertLess(abba(h).faculte("chokhmah"), 0.5)  # pas d'étincelles
        for _ in range(5):
            h.briser_et_extraire("un échec")
        self.assertGreaterEqual(abba(h).faculte("chokhmah"), 0.9)  # sagesse pleine

    def test_imma_se_nourrit_des_tikkun(self):
        h = _harnais()
        self.assertLess(imma(h).faculte("binah"), 0.5)  # pas de tikkun
        for faculte in ["binah", "yesod", "malkuth", "hesed"]:
            h.tikkun(faculte, "leçon")
        self.assertGreaterEqual(imma(h).faculte("binah"), 0.9)

    def test_zeir_anpin_reflete_la_cognition(self):
        h = _harnais()
        # Les six midot actives valent 1.0.
        self.assertEqual(zeir_anpin(h).faculte("chesed"), 1.0)
        # Une midah brisée tombe à 0.1.
        h.cognition.briser(Sefirot.GEVURAH)
        self.assertEqual(zeir_anpin(h).faculte("gevurah"), 0.1)

    def test_nukva_orientation_vient_du_deveikut(self):
        h = _harnais()
        self.assertEqual(nukva(h).orientation, "panim")
        h.deveikut.se_detache()
        self.assertEqual(nukva(h).orientation, "akhor")


# ════════════════════════════════════════════════════════════════
# L'Ordonnanceance : la greffe complète
# ════════════════════════════════════════════════════════════════


class TestOrdonnanceance(unittest.TestCase):
    def test_ordonner_renvoie_les_six_etats(self):
        h = _harnais()
        o = Ordonnanceance(h)
        etats = o.ordonner()["partzufim"]
        self.assertEqual(
            set(etats.keys()),
            {"atik_yomin", "arikh_anpin", "abba", "imma", "zeir_anpin", "nukva"},
        )

    def test_mochin_de_zeir_anpin_depend_du_zivvug(self):
        h = _harnais()
        o = Ordonnanceance(h)
        ordonnance = o.ordonner()
        z = ordonnance["zivvug"]
        attendu = {"actif": "gadlut", "partiel": "transitional", "bloque": "katnut"}
        self.assertEqual(ordonnance["mochin_zeir_anpin"], attendu[z.etat])

    def test_construire_renvoie_six_partzufim(self):
        h = _harnais()
        partzufim = Ordonnanceance(h).construire()
        self.assertEqual(len(partzufim), 6)
        for p in partzufim.values():
            self.assertIsInstance(p, Partzuf)

    def test_le_harnais_orchestre_via_son_harnais(self):
        # orchestrer() est une méthode du harnais : la greffe est dedans.
        h = _harnais()
        ordonnance = h.orchestrer()
        self.assertIn("partzufim", ordonnance)
        self.assertIn("zivvug", ordonnance)
        self.assertIn("katnutes", ordonnance)


if __name__ == "__main__":
    unittest.main()