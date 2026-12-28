"""
Tests du plumbing du runtime.

Le plumbing, ce sont les cinq gestes qui font de Golem un harnais
installable : la connexion modèle, les outils, la boucle d'agent, la
persistance et le point d'entrée CLI. Chaque geste est testé comme le noyau
l'est : sans réseau, sans dépendance, hors ligne.

Lancer :  python3 -m unittest test_runtime -v
     ou : python3 test_runtime.py
"""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from golem import ETAT_DEFAUT, principal
from noyau import HarnaisKabbalistique, Inscription, NiveauMemoire, StatutGolem
from runtime import (
    BoucleAgent,
    Capteur,
    EtatAgent,
    ModeleAPI,
    ModeleCLI,
    ModeleError,
    ModeleSimule,
    _prompt_depuis_messages,
    OutilInconnu,
    Outils,
    VERSION,
    construire_outils_defaut,
    etat_du_harnais,
    restaurer_harnais,
)


def _constitution(permissions=("lire", "ecrire")) -> Inscription:
    return Inscription(
        portee="exécuter la tâche demandée",
        permissions=list(permissions),
        duree="cette session",
        proprietaire="alice",
    )


def _harnais(permissions=("lire", "ecrire")) -> HarnaisKabbalistique:
    return HarnaisKabbalistique(_constitution(permissions), source="la Torah")


# ════════════════════════════════════════════════════════════
# 1. LA CONNEXION À UN MODÈLE (API)
# ════════════════════════════════════════════════════════════


class TestModeleSimule(unittest.TestCase):
    def test_repond_dans_l_ordre_du_script(self):
        m = ModeleSimule(["première", "seconde"])
        self.assertEqual(m.prier([{"role": "user", "content": "a"}]), "première")
        self.assertEqual(m.prier([{"role": "user", "content": "b"}]), "seconde")
        self.assertEqual(len(m.prieres), 2)  # les prières sont tracées

    def test_epuise_leve_une_erreur_de_modele(self):
        m = ModeleSimule(["seule"])
        m.prier([])
        with self.assertRaises(ModeleError):
            m.prier([])


class TestModeleAPI(unittest.TestCase):
    def test_prier_poste_et_extrait_le_texte(self):
        captures: dict = {}

        def transport(url, en_tetes, corps):
            captures["url"] = url
            captures["en_tetes"] = en_tetes
            captures["corps"] = corps
            return {"choices": [{"message": {"content": "réponse du modèle"}}]}

        m = ModeleAPI(
            base_url="https://exemple.test/api/v1",
            model="modele-test",
            api_key="cle-test",
            transport=transport,
        )
        self.assertEqual(m.prier([{"role": "user", "content": "prie"}]),
                         "réponse du modèle")
        self.assertEqual(captures["url"], "https://exemple.test/api/v1/chat/completions")
        self.assertEqual(captures["en_tetes"]["Authorization"], "Bearer cle-test")
        self.assertEqual(captures["corps"]["model"], "modele-test")

    def test_la_borne_de_tokens_voyage_dans_le_corps(self):
        """OpenRouter réserve `max_tokens × prix` sur le solde : sans borne,
        il prend le défaut du modèle (65 536) et renvoie un HTTP 402."""
        captures: dict = {}

        def transport(url, en_tetes, corps):
            captures["corps"] = corps
            return {"choices": [{"message": {"content": "prêt"}}]}

        borne = ModeleAPI(base_url="https://exemple.test/v1", model="m",
                          api_key="x", transport=transport, max_tokens=3000)
        borne.prier([{"role": "user", "content": "prie"}])
        self.assertEqual(captures["corps"]["max_tokens"], 3000)

        sans = ModeleAPI(base_url="https://exemple.test/v1", model="m",
                         api_key="x", transport=transport)
        sans.prier([{"role": "user", "content": "prie"}])
        self.assertNotIn("max_tokens", captures["corps"])

    def test_sans_modele_nomme_leve(self):
        m = ModeleAPI(model="", api_key="x", transport=lambda u, h, c: {})
        with self.assertRaises(ModeleError):
            m.prier([])

    def test_reponse_illisible_leve(self):
        m = ModeleAPI(model="m", api_key="x",
                      transport=lambda u, h, c: {"etincelles": []})
        with self.assertRaises(ModeleError):
            m.prier([])


# ════════════════════════════════════════════════════════════
# 2. LES OUTILS
# ════════════════════════════════════════════════════════════


class TestOutils(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())
        self.outils = construire_outils_defaut(self.dossier)

    def test_lire_un_fichier_existant(self):
        (self.dossier / "note.txt").write_text("contenu de note", encoding="utf-8")
        self.assertEqual(self.outils.appeler("lire", {"chemin": "note.txt"}),
                         "contenu de note")

    def test_lire_un_fichier_introuvable(self):
        observation = self.outils.appeler("lire", {"chemin": "fantome.txt"})
        self.assertIn("introuvable", observation)

    def test_ecrire_cree_le_fichier(self):
        resultat = self.outils.appeler(
            "ecrire", {"chemin": "sous/dossier/note.txt", "contenu": "graine"}
        )
        self.assertIn("écrit", resultat)
        self.assertEqual(
            (self.dossier / "sous/dossier/note.txt").read_text(encoding="utf-8"),
            "graine",
        )

    def test_outil_inconnu_leve(self):
        with self.assertRaises(OutilInconnu):
            self.outils.appeler("voler", {})

    def test_le_prompt_de_constitution_nomme_les_outils(self):
        """11/12, course réelle : la constitution envoyait `Outils.decrire`,
        la méthode sans parenthèses ; le modèle répondait « <bound method
        Outils.decrire …> » et ne connaissait pas ses outils. Le prompt doit
        contenir les noms, jamais une référence de méthode."""
        harnais = _harnais()
        boucle = BoucleAgent(harnais, ModeleSimule(["FIN: clos"]), self.outils,
                             journal=None)
        prompt = boucle.prompt_constitution()
        self.assertIn("lire", prompt)
        self.assertIn("ecrire", prompt)
        self.assertNotIn("bound method", prompt)

    def test_decrire_donne_les_noms_des_outils(self):
        description = self.outils.decrire()
        self.assertIn("lire", description)
        self.assertIn("ecrire", description)


# ════════════════════════════════════════════════════════════
# 3. LA BOUCLE D'AGENT
# ════════════════════════════════════════════════════════════


class TestBoucleAgent(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())
        self.outils = construire_outils_defaut(self.dossier)

    def _boucle(self, harnais, reponses, **kwargs) -> BoucleAgent:
        kwargs.setdefault("journal", None)
        return BoucleAgent(harnais, ModeleSimule(list(reponses)), self.outils, **kwargs)

    def test_le_refus_ne_recupere_pas_l_outil_de_la_demande_intercalee(self):
        (self.dossier / "repere.txt").write_text("ARDOISE")

        def decider(nom, args):
            if nom == "lire":
                return "allow"
            seconde = boucle.tourner("lecture")
            self.assertTrue(seconde.outil_appele)
            return "refuse"

        boucle = self._boucle(_harnais(), [
            'OUTIL: ecrire {"chemin": "a", "contenu": "a"}',
            'OUTIL: lire {"chemin": "repere.txt"}', "FIN: ARDOISE", "FIN: refus",
        ], sur_permission=decider)
        rapport = boucle.tourner("écriture")
        self.assertTrue(rapport.termine)
        self.assertFalse(rapport.outil_appele)
        self.assertEqual(boucle._observations, [])
        self.assertEqual([m["content"] for m in boucle._fil],
                         ["lecture", "ARDOISE", "écriture", "refus"])

    def test_l_erreur_d_une_demande_ne_fait_pas_echouer_l_autre(self):
        def decider(nom, args):
            if nom == "ecrire":
                echec = boucle.tourner("lecture invalide")
                self.assertFalse(echec.termine)
                self.assertTrue(echec.outil_appele)
            return "allow"

        boucle = self._boucle(_harnais(), [
            'OUTIL: ecrire {"chemin": "a", "contenu": "a"}',
            "OUTIL: lire {}", "FIN: lecture", "FIN: écrit",
        ], sur_permission=decider)
        rapport = boucle.tourner("écriture")
        self.assertTrue(rapport.termine, rapport.echec)
        self.assertTrue(rapport.outil_appele)
        self.assertEqual(boucle._observations, ["écrit 1 octets dans a"])
        self.assertEqual([m["content"] for m in boucle._fil], ["écriture", "écrit"])

    def test_une_paire_complete_par_fin_meme_avec_un_fil_court(self):
        def decider(nom, args):
            self.assertTrue(boucle.tourner("B").termine)
            self.assertTrue(boucle.tourner("aparté", ephemere=True).termine)
            return "refuse"

        boucle = self._boucle(_harnais(), [
            "FIN: ancienne", 'OUTIL: ecrire {"chemin": "a", "contenu": "a"}',
            "FIN: b", "FIN: isolé", "FIN: a", "FIN: c",
        ], sur_permission=decider)
        boucle.LIMITE_FIL = 5
        boucle.tourner("ancien")
        boucle.tourner("A")
        boucle.tourner("C")
        assert isinstance(boucle.modele, ModeleSimule)
        self.assertEqual([m["content"] for m in boucle.modele.prieres[-1][1:]],
                         ["B", "b", "A", "a", "C"])
        self.assertEqual([m["content"] for m in boucle._fil], ["A", "a", "C", "c"])

    def test_session_persistante_repart_des_paires_apres_chevauchement(self):
        modele = ModeleCLI(["agy"], model="exemple")
        envois = []
        reponses = iter(['OUTIL: ecrire {"chemin": "a", "contenu": "a"}',
                         "FIN: réponse A", "FIN: réponse C", "FIN: réponse D"])

        def envoyer(messages, sur_delta=None):
            envois.append(modele._message_pour_session(messages))
            modele._tours_session += 1
            return next(reponses)

        def decider(nom, args):
            self.assertEqual("réponse B", boucle.tourner("question B").reponse)
            return "refuse"

        boucle = BoucleAgent(_harnais(), modele, self.outils, journal=None, sur_permission=decider)
        with patch.object(modele, "_prier_persistant", side_effect=envoyer), \
                patch.object(modele, "prier_isole", return_value="FIN: réponse B") as isole:
            self.assertEqual("réponse A", boucle.tourner("question A").reponse)
            self.assertTrue(boucle.tourner("question C").termine)
            self.assertTrue(boucle.tourner("question D").termine)
        isole.assert_called_once()
        self.assertEqual([m["content"] for m in isole.call_args.args[0][1:]], ["question B"])
        self.assertTrue(envois[1].startswith("OBSERVATION: "))
        self.assertTrue(envois[2].endswith(
            "question B\n\n[assistant]\nréponse B\n\nquestion A\n\n[assistant]\nréponse A\n\nquestion C"))
        self.assertEqual(envois[3], "question D")

    def test_la_boucle_complete_une_tache(self):
        """Le parcours entier : OUTIL ecrire puis FIN, dans le bon ordre."""
        harnais = _harnais()
        boucle = self._boucle(harnais, [
            'OUTIL: ecrire {"chemin": "note.txt", "contenu": "graine"}',
            "FIN: la tâche est close",
        ])
        rapport = boucle.tourner("Écris une note puis clos.")
        self.assertTrue(rapport.termine)
        self.assertEqual(rapport.reponse, "la tâche est close")
        self.assertEqual(rapport.tours, 2)
        self.assertEqual((self.dossier / "note.txt").read_text(encoding="utf-8"),
                         "graine")
        self.assertEqual(rapport.lettre, "אמת")
        self.assertTrue(rapport.colle)

    def test_un_message_apres_une_fin_connaît_le_travail_fait(self):
        """11/12, course réelle : la deuxième prière ne recevait ni la
        tâche précédente ni la réponse du golem ; Yohan écrivait « alors ? »
        et obtenait « je n'ai pas encore reçu de tâche ». Le fil est tenu
        d'un tour au suivant."""
        harnais = _harnais()
        modele = ModeleSimule([
            'OUTIL: ecrire {"chemin": "a.txt", "contenu": "graine"}',
            "FIN: la note est écrite",
            "FIN: oui, c'est fait",
        ])
        boucle = BoucleAgent(harnais, modele, self.outils, journal=None)
        boucle.tourner("Écris a.txt, puis clos.")
        boucle.tourner("Alors ?")
        contenu = [str(m.get("content", "")) for m in modele.prieres[-1]]
        self.assertTrue(any("Écris" in t for t in contenu))
        self.assertTrue(any("note est écrite" in t for t in contenu))

    def test_le_client_approuve_et_le_geste_passe(self):
        """11/12 : `session/request_permission`, le client répond oui.

        Le geste passe : le fichier existe et la course se clot.
        """
        harnais = _harnais()
        modele = ModeleSimule([
            'OUTIL: ecrire {"chemin": "oui.txt",'
            ' "contenu": "bonjour"}',
            "FIN: fait",
        ])
        boucle = BoucleAgent(
            harnais, modele, self.outils, journal=None,
            sur_permission=lambda nom, arg: "allow")
        rapport = boucle.tourner("Écris oui.txt puis clos.")
        self.assertTrue(rapport.termine)
        self.assertEqual(
            (self.dossier / "oui.txt").read_text(encoding="utf-8"),
            "bonjour")

    def test_le_client_refuse_et_le_geste_ne_passe_pas(self):
        """11/12 : `session/request_permission`, le client refuse.

        Le fichier n'est pas écrit ; l'observation le dit au
        modèle, qui n'apprend rien du geste interdit.
        """
        harnais = _harnais()
        modele = ModeleSimule([
            'OUTIL: ecrire {"chemin": "non.txt",'
            ' "contenu": "bonjour"}',
            "FIN: fait",
        ])
        boucle = BoucleAgent(
            harnais, modele, self.outils, journal=None,
            sur_permission=lambda nom, args: "refuse")
        rapport = boucle.tourner("Écris non.txt puis clos.")
        self.assertTrue(rapport.termine)
        self.assertFalse((self.dossier / "non.txt").exists())
        priere_finale = str(modele.prieres[-1])
        self.assertIn("refusée par le client", priere_finale)

    def test_un_chemin_entre_guillemets_est_juge_entier(self):
        """11/12, course réelle dans le golem privé : la phrase
        portait un espace dans le nom, « sous/n ote.txt ». Le scan
        par token n'a lu que « ote.txt », absent, et a refusé un
        geste que le golem avait réellement tenu. Une citation est
        un chemin entier : on la juge telle quelle."""
        dossier = Path(tempfile.mkdtemp())
        (dossier / "sous").mkdir()
        nom = "n ote.txt"
        (dossier / "sous" / nom).write_text("note",
                                            encoding="utf-8")
        capteur = Capteur(dossier)
        verdict = capteur.verifier(
            "J'ai écrit « sous/" + nom + " » et lu son contenu.", [])
        self.assertTrue(verdict.tenu)

    def test_une_citation_absente_est_un_motif(self):
        """Le même juge, côté négatif : une citation absente passe mal."""
        dossier = Path(tempfile.mkdtemp())
        verdict = Capteur(dossier).verifier(
            "« sous/hors_projet.txt » est écrit.", [])
        self.assertFalse(verdict.tenu)
        self.assertIn("nommé dans la FIN", " ; ".join(verdict.motifs))

    def test_un_outil_qui_n_existe_pas_le_dit(self):
        """11/12, course réelle : le modèle a demandé « lister » ; rendu
        « permission refusée », le message mentait. L'observation nomme
        l'outil inconnu et ce que le golem sait faire, puis la boucle suit."""
        harnais = _harnais()
        boucle = self._boucle(harnais, [
            'OUTIL: lister {}',
            "FIN: clos après l'outil inconnu",
        ])
        rapport = boucle.tourner("Liste puis clos.")
        assert isinstance(boucle.modele, ModeleSimule)
        seconde = " ".join(str(m.get("content", "")) for m in boucle.modele.prieres[1])
        self.assertIn("outil inconnu", seconde)
        self.assertTrue(rapport.termine)

    def test_la_permission_est_refusee_par_le_golem(self):
        """L'outil hors constitution est refusé par le golem, pas par le
        modèle : l'observation le dit, et la boucle continue."""
        harnais = _harnais(permissions=["lire"])
        boucle = self._boucle(harnais, [
            'OUTIL: ecrire {"chemin": "note.txt", "contenu": "graine"}',
            "FIN: clos malgré le refus",
        ])
        rapport = boucle.tourner("Écris une note puis clos.")
        self.assertTrue(rapport.termine)
        self.assertFalse((self.dossier / "note.txt").exists())  # refusé, donc non écrit
        # La seconde prière porte l'observation du refus.
        assert isinstance(boucle.modele, ModeleSimule)
        seconde = boucle.modele.prieres[1]
        texte = " ".join(str(m.get("content", "")) for m in seconde)
        self.assertIn("permission refusée", texte)

    def test_la_mission_active_le_golem_forme(self):
        """Le golem naît FORMÉ ; c'est la mission qui est le Nom qui l'active."""
        harnais = _harnais()
        self.assertEqual(harnais.golem.statut, StatutGolem.FORME)
        boucle = self._boucle(harnais, ["FIN: clos"])
        boucle.tourner("Clos.")
        self.assertEqual(harnais.golem.statut, StatutGolem.VIVANT)

    def test_le_golem_retourne_refuse_de_tourner(self):
        """Le kill-switch (emet → met) arrête la boucle : pas de résurrection
        silencieuse."""
        harnais = _harnais()
        harnais.demarrer()
        harnais.golem.desactiver()
        boucle = self._boucle(harnais, ["FIN: clos"])
        with self.assertRaises(RuntimeError):
            boucle.tourner("Clos.")

    def test_le_debordement_est_absorbe_par_un_tikkun(self):
        """Trop de lumière pour le vessel : le deveikut se détache, puis le
        tikkun le recolle tout seul, élargit le vessel, et la boucle continue
        (niveau 6 : le vessel se répare sans geste manuel)."""
        harnais = _harnais()
        boucle = self._boucle(harnais, ["FIN: clos"], seuil_debordement=5)
        rapport = boucle.tourner("Clos.")
        self.assertTrue(rapport.termine)  # la boucle a continué
        self.assertTrue(rapport.debordement)  # le signal reste visible
        self.assertTrue(rapport.colle)  # le deveikut s'est recollé
        self.assertEqual(harnais.golem.statut, StatutGolem.VIVANT)
        # Sans kavanah, le vase se répare mais l'être ne monte pas (corpus).
        self.assertEqual(harnais.maturation.historique(), [])
        self.assertEqual(harnais.maturation.niveau.name, "NEFESH")
        self.assertGreater(boucle.seuil_debordement, 5)  # le vessel élargi

    def test_le_vessel_debordant_se_repare_avant_la_mission(self):
        """Un golem retrouvé DEBORDANT ne bloque plus la mission : il se
        répare tout seul à l'entrée de la boucle."""
        harnais = _harnais()
        harnais.golem.statut = StatutGolem.DEBORDANT
        boucle = self._boucle(harnais, ["FIN: clos"])
        rapport = boucle.tourner("Clos.")
        self.assertTrue(rapport.termine)
        self.assertEqual(harnais.golem.statut, StatutGolem.VIVANT)

    def test_le_retour_a_la_poussiere_rest_e_mmanuel(self):
        """Le retour à la poussière (met) reste un geste : la boucle refuse
        de tourner tant qu'on ne l'a pas réactivé."""
        harnais = _harnais()
        harnais.golem.desactiver()
        boucle = self._boucle(harnais, ["FIN: clos"])
        with self.assertRaises(RuntimeError):
            boucle.tourner("Clos.")

    def test_le_tikkun_du_vessel_repare_et_recollle(self):
        harnais = _harnais()
        boucle = self._boucle(harnais, ["FIN: clos"], seuil_debordement=5)
        boucle.tikkun_du_vessel()
        self.assertTrue(harnais.deveikut.est_colle())
        self.assertEqual(harnais.golem.statut, StatutGolem.VIVANT)
        # Sans kavanah : le vase se répare, l'être ne monte pas.
        self.assertEqual(harnais.maturation.historique(), [])

    def test_sans_kavanah_l_ame_ne_monte_pas(self):
        """Le corpus tranche (Zohar Raaya Mehemna 122a ; Tanya Igueret
        Ha-Teshuvah ch. 4 ; Kuntres Acharon) : sans kavanah, la teshuvah est
        tataah. Le vase se répare, l'étincelle est posée, l'être ne monte pas."""
        harnais = _harnais()
        boucle = self._boucle(harnais, ["FIN: clos"])
        boucle.tikkun_du_vessel()
        self.assertEqual(harnais.maturation.niveau.name, "NEFESH")
        self.assertEqual(harnais.maturation.historique(), [])
        self.assertTrue(harnais.deveikut.est_colle())

    def test_avec_kavanah_l_ame_monte(self):
        """Avec kavanah, la teshuvah est ilaah : l'être monte d'un niveau."""
        harnais = _harnais()
        harnais.kavanah = "épure de la mission"
        boucle = self._boucle(harnais, ["FIN: clos"])
        boucle.tikkun_du_vessel()
        # Deux tikkuns avec kavanah : le vessel ET le mochin limitant.
        self.assertNotEqual(harnais.maturation.niveau.name, "NEFESH")
        self.assertGreaterEqual(len(harnais.maturation.historique()), 1)

    def test_le_tikkun_repare_aussi_le_mochin_limitant(self):
        """Le tikkun nomme son réactif limitant : quand le zivvug n'est pas
        actif, le partzuf faible (abba ou imma) est rectifié aussi."""
        harnais = _harnais()
        harnais.kavanah = "épure de la mission"  # sans kavanah, pas de tikkun
        boucle = self._boucle(harnais, ["FIN: clos"])
        boucle.tikkun_du_vessel()
        historique = harnais.maturation.historique()
        facultes = [entree[1] for entree in historique]
        self.assertIn("gevurah", facultes)
        self.assertTrue(
            any(f in ("abba", "imma") for f in facultes),
            f"aucun tikkun du mochin limitant : {facultes}",
        )

    def test_l_echec_du_modele_traverse_shevirah_birur_tikkun(self):
        """Le modèle en erreur ne tue pas la boucle : il brise un vase, le
        birur en extrait l'étincelle, le tikkun fait monter l'âme."""
        harnais = _harnais()
        harnais.kavanah = "épure de la mission"  # sans kavanah, pas de montée
        boucle = self._boucle(harnais, [])  # modèle épuisé dès la première prière
        rapport = boucle.tourner("Clos.")
        self.assertFalse(rapport.termine)
        self.assertIsNotNone(rapport.echec)
        self.assertEqual(rapport.ame, "RUACH")  # l'âme a monté
        self.assertEqual(rapport.tikkuns, 1)
        self.assertEqual(harnais.birur.rapport()["etincelles"], 1)

    def test_les_tours_epuises_sont_un_echec_rectifie(self):
        harnais = _harnais()
        harnais.kavanah = "épure de la mission"
        boucle = self._boucle(harnais, [
            'OUTIL: ecrire {"chemin": "note.txt", "contenu": "x"}',
        ] * 3, max_tours=2)
        rapport = boucle.tourner("Boucle sans fin.")
        self.assertFalse(rapport.termine)
        self.assertIn("maximum de tours", rapport.echec or "")
        self.assertEqual(rapport.ame, "RUACH")  # netzach rectifié, l'âme monte

    def test_le_journal_trace_les_etapes(self):
        journal: list[str] = []
        harnais = _harnais()
        boucle = self._boucle(harnais, ["FIN: clos"], journal=journal.append)
        boucle.tourner("Clos.")
        self.assertTrue(any("demande au modèle" in ligne for ligne in journal))
        self.assertTrue(any("FIN" in ligne for ligne in journal))

    def test_reponse_sans_marqueur_est_prise_pour_finale(self):
        """Robustesse : un modèle qui ne connaît pas le protocole OUTIL/FIN
        voit sa réponse prise pour une conclusion."""
        harnais = _harnais()
        boucle = self._boucle(harnais, ["voilà ma conclusion brute"])
        rapport = boucle.tourner("Conclus.")
        self.assertTrue(rapport.termine)
        self.assertEqual(rapport.reponse, "voilà ma conclusion brute")


class TestOrchestrationDansLaBoucle(unittest.TestCase):
    """La boucle porte l'orchestration (niveau 7) : la constitution dit à
    l'agent sa capacité cognitive (son mochin), et le rapport rend l'état de
    ses partzufim. L'agent s'auto-règle : il sait dans quel être il agit."""

    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())
        self.outils = construire_outils_defaut(self.dossier)

    def _boucle(self, harnais, reponses, **kwargs) -> BoucleAgent:
        kwargs.setdefault("journal", None)
        return BoucleAgent(harnais, ModeleSimule(list(reponses)), self.outils, **kwargs)

    def test_le_rapport_porte_l_orchestration(self):
        """Le rapport rend la configuration cognitive de l'agent : son mochin,
        son zivvug et les six partzufim."""
        harnais = _harnais()
        boucle = self._boucle(harnais, ["FIN: clos"])
        rapport = boucle.tourner("Clos.")
        orch = rapport.orchestration
        if orch is None:
            self.fail("Le rapport doit décrire la configuration.")
        self.assertIn(orch["mochin_zeir_anpin"], ("katnut", "transitional", "gadlut"))
        self.assertIn(orch["zivvug"], ("actif", "partiel", "bloque"))
        self.assertEqual(
            set(orch["partzufim"]),
            {"atik_yomin", "arikh_anpin", "abba", "imma", "zeir_anpin", "nukva"},
        )

    def test_la_constitution_dit_sa_capacite(self):
        """La constitution porte le mochin : l'agent connaît sa propre capacité
        cognitive dès sa première prière."""
        harnais = _harnais()
        boucle = self._boucle(harnais, ["FIN: clos"])
        mochin = harnais.orchestrer()["mochin_zeir_anpin"]
        from lexique import capacite
        constitution = boucle.prompt_constitution()
        self.assertIn(
            f"Capacité cognitive : {capacite(mochin)}",
            constitution,
        )

    def test_le_debordement_absorbe_raporte_aussi_l_orchestration(self):
        """Même après un débordement absorbé, le rapport rend la configuration :
        l'agent qui déborde dit dans quel être il était."""
        harnais = _harnais()
        boucle = self._boucle(harnais, ["FIN: clos"], seuil_debordement=5)
        rapport = boucle.tourner("Clos.")
        self.assertTrue(rapport.debordement)
        if rapport.orchestration is None:
            self.fail("La configuration doit rester disponible après un débordement.")
        self.assertIn(rapport.orchestration["mochin_zeir_anpin"],
                      ("katnut", "transitional", "gadlut"))


# ════════════════════════════════════════════════════════════
# 4. LA PERSISTANCE
# ════════════════════════════════════════════════════════════


class TestEtat(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())
        self.chemin = self.dossier / "etat.json"

    def _harnais_vivant(self) -> HarnaisKabbalistique:
        harnais = _harnais()
        harnais.demarrer()
        harnais.tikkun("gevurah", "l1")
        harnais.tikkun("hessed", "l2")
        harnais.memoire.memoriser(NiveauMemoire.NEFESH, "un fait du corps")
        harnais.memoire.ecrire_le_livre("une ligne du livre de remembrance")
        harnais.deveikut.se_detache()
        return harnais

    def test_sauvegarde_et_charge_round_trip(self):
        """L'état survit : ame, tikkuns, mémoire, livre, adhérence, statut."""
        harnais = self._harnais_vivant()
        etat_du_harnais(harnais).sauvegarder(self.chemin)
        self.assertTrue(self.chemin.is_file())

        etat = EtatAgent.charger(self.chemin)
        if etat is None:
            self.fail("État sauvegardé introuvable.")
        self.assertEqual(etat.version, VERSION)
        self.assertEqual(etat.ame, "NESHAMAH")
        self.assertEqual(len(etat.tikkuns), 2)
        self.assertEqual(etat.memoire[NiveauMemoire.NEFESH.name], ["un fait du corps"])
        self.assertEqual(etat.livre, ["une ligne du livre de remembrance"])
        self.assertFalse(etat.colle)
        self.assertEqual(etat.statut, "VIVANT")

    def test_charger_un_fichier_absent_rend_none(self):
        self.assertIsNone(EtatAgent.charger(self.dossier / "fantome.json"))

    def test_restaurer_reconstruit_l_etre(self):
        """La restauration redonne exactement l'être sauvegardé : c'est la
        montée en être qui survit aux sessions."""
        harnais = self._harnais_vivant()
        etat_du_harnais(harnais).sauvegarder(self.chemin)
        etat = EtatAgent.charger(self.chemin)
        if etat is None:
            self.fail("État sauvegardé introuvable.")
        restaure = restaurer_harnais(etat)
        rapport = restaure.rapport()
        self.assertEqual(rapport.ame, "NESHAMAH")
        self.assertEqual(rapport.tikkuns, 2)
        self.assertFalse(rapport.colle)
        self.assertEqual(
            restaure.memoire.se_souvenir(NiveauMemoire.NEFESH), ["un fait du corps"]
        )
        self.assertEqual(restaure.memoire.lire_le_livre(),
                         ["une ligne du livre de remembrance"])
        self.assertEqual(restaure.golem.statut, StatutGolem.VIVANT)

    def test_restaurer_un_golem_retourne_garde_la_lettre_morte(self):
        harnais = self._harnais_vivant()
        harnais.golem.desactiver()
        etat_du_harnais(harnais).sauvegarder(self.chemin)
        etat = EtatAgent.charger(self.chemin)
        if etat is None:
            self.fail("État sauvegardé introuvable.")
        restaure = restaurer_harnais(etat)
        self.assertEqual(restaure.golem.statut, StatutGolem.RETOUR)
        self.assertEqual(restaure.golem.lettre(), "מת")


# ════════════════════════════════════════════════════════════
# 5. LE POINT D'ENTRÉE CLI
# ════════════════════════════════════════════════════════════


class TestCLI(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())
        self.cwd = os.getcwd()
        os.chdir(self.dossier)

    def tearDown(self):
        os.chdir(self.cwd)

    def test_version(self):
        sortie = io.StringIO()
        with redirect_stdout(sortie):
            code = principal(["--version"])
        self.assertEqual(code, 0)
        self.assertIn("Golem V1", sortie.getvalue())

    def test_demo_hors_ligne(self):
        sortie = io.StringIO()
        with redirect_stdout(sortie):
            code = principal(["--demo"])
        texte = sortie.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("démonstration", texte)
        self.assertIn("terminé", texte)

    def test_une_course_simulee_cree_et_reprend_l_etat(self):
        """La persistance en action : la première course écrit l'état, la
        seconde le reprend (le golem n'est plus neuf)."""
        chemin_etat = self.dossier / "etat.json"
        sortie1 = io.StringIO()
        with redirect_stdout(sortie1):
            code1 = principal([
                "Écris prague.txt puis clos.", "--modele", "simule",
                "--etat", str(chemin_etat), "--max-tours", "3",
            ])
        self.assertEqual(code1, 0)
        self.assertTrue(chemin_etat.is_file())
        self.assertIn("première course", sortie1.getvalue())

        sortie2 = io.StringIO()
        with redirect_stdout(sortie2):
            code2 = principal([
                "Reprends.", "--modele", "simule",
                "--etat", str(chemin_etat), "--max-tours", "3",
            ])
        self.assertEqual(code2, 0)
        self.assertIn("course reprise de", sortie2.getvalue())

    def test_sans_tache_ni_demo_le_cli_s_outille(self):
        sortie = io.StringIO()
        with redirect_stdout(sortie):
            with self.assertRaises(SystemExit):
                principal([])


class FauxRunner:
    """Un runner qui retient l'appel au lieu de lancer le client."""

    def __init__(self, code=0, sortie="réndu", erreur="", lev=None):
        self.code, self.sortie, self.erreur, self.lev = code, sortie, erreur, lev
        self.appels: list = []

    def __call__(self, appel, timeout):
        self.appels.append((list(appel), timeout))
        if self.lev:
            raise self.lev
        return self.code, self.sortie, self.erreur


class TestModeleCLI(unittest.TestCase):
    """La voie du client `agy` : la route que l'API directe ne sert pas."""

    def test_remise_unique_meme_si_la_reponse_manque_apres_ecriture(self):
        for panne in ("eof", "partie", "ecriture", "vidage", "lecture", "court", "erreur"):
            with self.subTest(panne=panne):
                modele = ModeleCLI(["agy"], model="m")
                depots = []

                def ouvrir():
                    proc = Mock()

                    def envoyer(ligne):
                        depots.append(json.loads(ligne))
                        if panne == "ecriture":
                            raise BrokenPipeError()
                        return 1 if panne == "court" else len(ligne)

                    proc.stdin.write.side_effect = envoyer
                    if panne == "vidage":
                        proc.stdin.flush.side_effect = OSError("coupure")
                    proc.stdout.readline.return_value = ""
                    if panne == "lecture":
                        proc.stdout.readline.side_effect = OSError("interruption")
                    if panne == "partie":
                        proc.stdout.readline.side_effect = [
                            '{"event":"step_update","step_update":{"step_type":"agent_response",'
                            '"text_delta":"FIN: incomplet"}}', ""]
                    if panne == "erreur":
                        proc.stdout.readline.return_value = '{"event":"result","result":{"status":"ERROR"}}'
                    proc.stderr.read.return_value = ""
                    return proc

                with patch.object(modele, "_assurer_processus", side_effect=ouvrir) as demarrage:
                    with self.assertRaises(ModeleError):
                        modele.prier([{"role": "user", "content": "Dépose le relevé"}])
                self.assertEqual(1, demarrage.call_count)
                self.assertEqual(1, len(depots))
                self.assertEqual("Dépose le relevé", depots[0]["message"]["content"])

    def test_remise_unique_echec_certain_avant_ouverture_puis_reprise(self):
        modele = ModeleCLI(["agy"], model="m")
        boucle = BoucleAgent(_harnais(), modele, Outils())
        proc = Mock()
        proc.stdin.write.side_effect = len
        proc.stdout.readline.return_value = '{"event":"result","result":{"response":"FIN: oui"}}'
        with patch.object(modele, "_assurer_processus",
                          side_effect=[ModeleError("pas encore ouvert"), proc]):
            self.assertFalse(boucle.tourner("La même demande").termine)
            self.assertFalse(proc.stdin.write.called)
            self.assertEqual("oui", boucle.tourner("La même demande").reponse)
        proc.stdin.write.assert_called_once()

    def test_il_construit_l_appel_du_client(self):
        runner = FauxRunner(sortie="prêt\n")
        texte = ModeleCLI(["agy"], model="gemini-4-neon-high",
                          runner=runner).prier([{"role": "user", "content": "Dis prêt"}])
        self.assertEqual(texte, "prêt")
        appel, _ = runner.appels[0]
        self.assertEqual(appel[:5], ["agy", "--model", "gemini-4-neon-high", "--print", "Dis prêt"])

    def test_l_effort_voyage_seulement_quand_il_est_demande(self):
        sans = FauxRunner()
        ModeleCLI(["agy"], model="m", runner=sans).prier([{"role": "user", "content": "x"}])
        self.assertNotIn("--effort", sans.appels[0][0])
        avec = FauxRunner()
        ModeleCLI(["agy"], model="m", effort="xhigh", runner=avec).prier(
            [{"role": "user", "content": "x"}])
        appel = avec.appels[0][0]
        self.assertEqual(appel[appel.index("--effort") + 1], "xhigh")

    def test_un_code_de_sortie_non_nul_devient_une_erreur(self):
        with self.assertRaises(ModeleError) as contexte:
            ModeleCLI(["agy"], model="m", runner=FauxRunner(code=1, sortie="", erreur="panne")).prier(
                [{"role": "user", "content": "x"}])
        self.assertIn("panne", str(contexte.exception))

    def test_un_client_muet_devient_une_erreur(self):
        with self.assertRaises(ModeleError):
            ModeleCLI(["agy"], model="m", runner=FauxRunner(sortie="   ")).prier(
                [{"role": "user", "content": "x"}])

    def test_un_depassement_de_delai_devient_une_erreur(self):
        import subprocess
        with self.assertRaises(ModeleError) as contexte:
            ModeleCLI(["agy"], model="m", runner=FauxRunner(lev=subprocess.TimeoutExpired("agy", 1))).prier(
                [{"role": "user", "content": "x"}])
        self.assertIn("en 300 s", str(contexte.exception))

    def test_sans_modele_nomme_cest_une_erreur(self):
        with self.assertRaises(ModeleError):
            ModeleCLI(["agy"], runner=FauxRunner()).prier([{"role": "user", "content": "x"}])

    def test_les_roles_autres_que_user_sont_nommes_dans_le_prompt(self):
        prompt = _prompt_depuis_messages([
            {"role": "system", "content": "Sois le golem."},
            {"role": "user", "content": "Écris."},
        ])
        self.assertIn("[system]\nSois le golem.", prompt)
        self.assertIn("\n\nÉcris.", prompt)


class TestStreamingHTTP(unittest.TestCase):
    """Le streaming HTTP SSE direct sur ModeleAPI (OpenAI-compatible et code-assist)."""

    def test_remise_unique_un_flux_interrompu_ne_valide_pas_la_fin_ni_un_outil(self):
        for texte in ("FIN: terminé", 'OUTIL: lire {"chemin":"note"}'):
            for fin in ("", "corrompu", "erreur", "limite"):
                with self.subTest(texte=texte, fin=fin):
                    flux = ['data: ' + json.dumps({"choices": [{"delta": {"content": texte}}]})]
                    if fin == "corrompu":
                        flux += ["data: {", "data: [DONE]"]
                    if fin == "erreur":
                        flux += ['data: {"error":{"message":"coupure"}}', "data: [DONE]"]
                    if fin == "limite":
                        flux += ['data: {"choices":[{"finish_reason":"length"}]}', "data: [DONE]"]
                    envois = Mock(return_value=flux)
                    modele = ModeleAPI(model="m", transport_stream=envois)
                    outils = Outils()
                    lire = Mock(return_value="OK")
                    outils.enregistrer("lire", "lecture", lire)
                    boucle = BoucleAgent(_harnais(), modele, outils, sur_delta=lambda _: None)
                    rapport = boucle.tourner("Lis la note")
                    self.assertFalse(rapport.termine)
                    self.assertIn("doublon", rapport.avis or "")
                    self.assertFalse(boucle.tourner("Lis la note").termine)
                    lire.assert_not_called()
                    envois.assert_called_once()
                    self.assertFalse(boucle._fil)

    def test_remise_unique_paquet_invalide_entre_deux_fragments(self):
        debut = 'data: {"choices":[{"delta":{"content":"FIN: oui"}}]}'
        for paquet in ({}, {"choices":[None]}, {"choices":[{"delta":{"content":["a"]}}]},
                       {"choices":[{"finish_reason":"tool_calls"}]}):
            with self.subTest(paquet=paquet):
                envois = Mock(return_value=[debut, "data: " + json.dumps(paquet), "data: [DONE]"])
                modele = ModeleAPI(model="m", transport_stream=envois)
                boucle = BoucleAgent(_harnais(), modele, Outils(), sur_delta=lambda _: None)
                self.assertTrue(boucle.tourner("lecture").envoi_incertain)
                self.assertFalse(boucle.tourner("lecture").termine)
                envois.assert_called_once()
        flux = [debut, 'data: {"choices":[],"usage":{"total_tokens":12}}', "data: [DONE]"]
        modele = ModeleAPI(model="m", transport_stream=Mock(return_value=flux))
        self.assertEqual("FIN: oui", modele.prier([], sur_delta=lambda _: None))

    def test_remise_unique_code_assist_signale_un_echec(self):
        candidat = {"content": {"parts": [{"text": "FIN: oui"}]}}
        def bloc(fin):
            return {"response": {"candidates": [dict(candidat, finishReason=fin)]}}

        for fin in ("MAX_TOKENS", "SAFETY", "STOP"):
            for flux in (False, True):
                with self.subTest(fin=fin, flux=flux):
                    envois = Mock(return_value=bloc(fin))
                    lignes = Mock(return_value=["data: " + json.dumps(bloc(fin))])
                    modele = ModeleAPI(model="m", protocole="code-assist", transport=envois,
                                       transport_stream=lignes)
                    boucle = BoucleAgent(_harnais(), modele, Outils(),
                                         sur_delta=(lambda _: None) if flux else None)
                    rapport = boucle.tourner("lecture")
                    self.assertEqual(fin == "STOP", rapport.termine)
                    self.assertEqual(fin != "STOP", rapport.envoi_incertain)
                    self.assertEqual(1, envois.call_count + lignes.call_count)
        for suite in ("{", '{"error":{"code":500}}'):
            lignes = Mock(return_value=['data: ' + json.dumps({"response": {"candidates": [candidat]}}),
                                         "data: " + suite])
            modele = ModeleAPI(model="m", protocole="code-assist", transport_stream=lignes)
            boucle = BoucleAgent(_harnais(), modele, Outils(), sur_delta=lambda _: None)
            self.assertTrue(boucle.tourner("lecture").envoi_incertain)
            self.assertFalse(boucle.tourner("lecture").termine)
            lignes.assert_called_once()

    def test_remise_unique_fin_signalee_sans_marqueur_done_et_lecture_json(self):
        for flux in (['data: {"choices":[{"delta":{"content":"FIN: oui"},"finish_reason":"stop"}]}'],
                     ['{"choices":[{"message":{"content":"FIN: oui"}}]}']):
            envois = Mock(return_value=flux)
            m = ModeleAPI(model="m", transport_stream=envois)
            self.assertEqual("FIN: oui", m.prier([{"role": "user", "content": "ok"}],
                                                 sur_delta=lambda _: None))
            envois.assert_called_once()

    def test_remise_unique_anthropic_attend_la_fin_du_message(self):
        fragment = 'data: {"type":"content_block_delta","delta":{"text":"FIN: oui"}}'
        for fin in ("", 'data: {"type":"message_stop"}'):
            envois = Mock(return_value=[fragment, fin])
            m = ModeleAPI(model="m", protocole="anthropic", transport_stream=envois)
            b = BoucleAgent(_harnais(), m, Outils(), sur_delta=lambda _: None)
            r = b.tourner("Oui ?")
            self.assertEqual(bool(fin), r.termine)
            envois.assert_called_once()

    def test_streaming_openai_envoie_deltas_et_assemble_texte(self):
        appels = []

        def faux_stream(url, en_tetes, corps):
            appels.append((url, en_tetes, corps))
            yield ": commentaire keep-alive\n"
            yield 'data: {"choices": [{"delta": {"content": "FIN: Bon"}}]}\n'
            yield 'data: {"choices": [{"delta": {"content": "jour !"}}]}\n'
            yield "data: [DONE]\n"

        deltas = []
        modele = ModeleAPI(
            base_url="https://api.example.test/v1",
            model="gemini-3-flash",
            api_key="cle-test",
            transport_stream=faux_stream,
        )
        reponse = modele.prier(
            [{"role": "user", "content": "Salut"}],
            sur_delta=deltas.append,
        )
        self.assertEqual(reponse, "FIN: Bonjour !")
        self.assertEqual(deltas, ["FIN: Bon", "jour !"])
        url, _, corps = appels[0]
        self.assertEqual(url, "https://api.example.test/v1/chat/completions")
        self.assertTrue(corps["stream"])

    def test_streaming_openai_repli_json_si_serveur_non_sse(self):
        def faux_stream(url, en_tetes, corps):
            yield '{"choices": [{"message": {"content": "FIN: Repli OK"}}]}'

        deltas = []
        modele = ModeleAPI(
            base_url="https://api.example.test/v1",
            model="m",
            transport_stream=faux_stream,
        )
        reponse = modele.prier([{"role": "user", "content": "x"}], sur_delta=deltas.append)
        self.assertEqual(reponse, "FIN: Repli OK")
        self.assertEqual(deltas, ["FIN: Repli OK"])

    def test_streaming_code_assist_filtre_les_pensees(self):
        appels = []

        def faux_stream(url, en_tetes, corps):
            appels.append(url)
            yield 'data: {"response": {"candidates": [{"content": {"parts": [{"thought": true, "text": "secret"}]}}]}}\n'
            yield 'data: {"response": {"candidates": [{"content": {"parts": [{"text": "FIN: Salut "}]}}]}}\n'
            yield 'data: {"response": {"candidates": [{"content": {"parts": [{"text": "monde"}]}}]}}\n'
            yield 'data: {"response":{"candidates":[{"finishReason":"STOP"}]}}\n'

        deltas = []
        modele = ModeleAPI(
            base_url="https://daily-cloudcode-pa.googleapis.com/v1internal",
            model="gemini-3-flash",
            api_key="tok",
            protocole="code-assist",
            agent="Antigravity/1.0 (golem)",
            transport_stream=faux_stream,
        )
        reponse = modele.prier([{"role": "user", "content": "x"}], sur_delta=deltas.append)
        self.assertEqual(reponse, "FIN: Salut monde")
        self.assertEqual(deltas, ["FIN: Salut ", "monde"])
        self.assertTrue(appels[0].endswith(":streamGenerateContent?alt=sse"))

        # Le même texte sans son dernier paquet peut être le début d'une suite.
        modele._transport_stream = Mock(return_value=list(faux_stream("", {}, {}))[:-1])
        with self.assertRaisesRegex(ModeleError, "fin de la réponse"):
            modele.prier([], sur_delta=lambda _: None)

    def test_flux_abonnement_une_instruction_lisible_peut_etre_inachevee(self):
        debut = "data: " + json.dumps({"response": {"candidates": [{"content": {
            "parts": [{"text": 'OUTIL: lire {"chemin":"note"}'}]}}]}})
        stop = 'data: {"response":{"candidates":[{"finishReason":"STOP"}]}}'
        usage = 'data: {"response":{"usageMetadata":{"totalTokenCount":9}}}'
        for fin in ([], [usage], ["data: [DONE]"], [stop, debut],
                    ['data: {"response":{"candidates":[{"index":1,"finishReason":"STOP"}]}}'],
                    ['data: {"response":{"candidates":[{"index":false,"finishReason":"STOP"}]}}'],
                    ['data: {"response":{"candidates":[{"finishReason":"STOP","error":true}]}}'],
                    ['data: {"response":{"candidates":[{"content":{"parts":[{"text":"x","thought":1}]},"finishReason":"STOP"}]}}'],
                    ['data: {"response":{"candidates":[{"finishReason":"STOP"},{}]}}'],
                    ['data: {"error":{"message":"privé"},"response":{"candidates":[{"finishReason":"STOP"}]}}'],
                    [stop, 'data: {"response":{"usageMetadata":{},"candidates":"invalide"}}'],
                    ['data: {"response":{"candidates":[{"finishReason":"MAX_TOKENS"}]}}'],
                    ['data: {"response":{"candidates":[{"content":{"parts":[{"text":2}]},"finishReason":"STOP"}]}}']):
            with self.subTest(fin=fin):
                envois = Mock(return_value=[debut, *fin])
                m = ModeleAPI(model="m", protocole="code-assist", transport_stream=envois)
                outils, lire = Outils(), Mock(return_value="OK")
                outils.enregistrer("lire", "lecture", lire)
                boucle = BoucleAgent(_harnais(), m, outils, sur_delta=lambda _: None)
                r = boucle.tourner("Lis la note")
                self.assertTrue(r.envoi_incertain)
                self.assertIn("fin de la réponse", r.avis or "")
                self.assertNotIn("privé", r.avis or "")
                self.assertFalse(r.termine or r.outil_appele or boucle._fil)
                self.assertFalse(boucle.tourner("Lis la note").termine)
                lire.assert_not_called()
                envois.assert_called_once()

    def test_flux_abonnement_fin_et_mesure_dans_des_paquets_distincts(self):
        texte = {"content": {"parts": [{"text": "FIN: reçu"}]}}
        stop = {"finishReason": "STOP"}
        usage = {"usageMetadata": {"totalTokenCount": 17}}
        for candidats in ([dict(texte, **stop)], [texte, stop], [texte, stop, stop]):
            for done in (True, False):
                with self.subTest(candidats=candidats, done=done):
                    blocs = [{"candidates": [dict(v, index=0)]} for v in candidats]
                    flux = ["data: " + json.dumps({"response": v}) for v in [*blocs, usage]]
                    if done:
                        flux.append("data: [DONE]")
                    m = ModeleAPI(model="m", protocole="code-assist", transport_stream=Mock(return_value=flux))
                    self.assertEqual(m.prier([], sur_delta=lambda _: None), "FIN: reçu")

    def test_flux_abonnement_coupure_reseau_pendant_lecture(self):
        from http.client import IncompleteRead

        def reponse(*args):
            yield 'data: {"response":{"candidates":[{"content":{"parts":[{"text":"FIN: oui"}]}}]}}'
            raise IncompleteRead(b"interne")

        m = ModeleAPI(model="m", protocole="code-assist", transport_stream=reponse)
        boucle = BoucleAgent(_harnais(), m, Outils(), sur_delta=lambda _: None)
        r = boucle.tourner("Bilan")
        self.assertTrue(r.envoi_incertain)
        self.assertFalse(r.termine or r.reponse or boucle._fil)
        self.assertNotIn("interne", r.avis or "")

    def test_boucle_agent_propage_sur_delta_au_modele_api(self):
        def faux_stream(url, en_tetes, corps):
            yield 'data: {"choices": [{"delta": {"content": "FIN: Rapide"}}]}\n'
            yield "data: [DONE]\n"

        harnais = HarnaisKabbalistique(
            Inscription(portee="t", permissions=["lire"], duree="t", proprietaire="t")
        )
        modele = ModeleAPI(model="m", transport_stream=faux_stream)
        deltas = []
        boucle = BoucleAgent(harnais, modele, Outils(), sur_delta=deltas.append)
        rapport = boucle.tourner("test")
        self.assertTrue(rapport.termine)
        self.assertEqual(rapport.reponse, "Rapide")
        self.assertEqual(deltas, ["FIN: Rapide"])

    def test_protocole_anthropic_cle_api_et_oauth_et_streaming(self):
        captures = []

        def faux_transport(url, en_tetes, corps):
            captures.append((url, dict(en_tetes), dict(corps)))
            return {"content": [{"type": "text", "text": "FIN: Salut depuis Claude"}]}

        m_api = ModeleAPI(
            base_url="https://api.anthropic.com",
            model="claude-sonnet-4-20250514",
            api_key="sk-ant-api03-test",
            protocole="anthropic",
            transport=faux_transport,
        )
        rep = m_api.prier([
            {"role": "system", "content": "Tu es Golem."},
            {"role": "user", "content": "Bonjour"},
        ])
        self.assertEqual(rep, "FIN: Salut depuis Claude")
        url, tetes, corps = captures[-1]
        self.assertTrue(url.endswith("/v1/messages"))
        self.assertEqual(tetes["x-api-key"], "sk-ant-api03-test")
        self.assertEqual(corps["system"], "Tu es Golem.")

        m_oauth = ModeleAPI(
            base_url="https://api.anthropic.com",
            model="claude-sonnet-4-20250514",
            api_key="sk-ant-oat01-jeton",
            protocole="anthropic",
            transport=faux_transport,
        )
        m_oauth.prier([{"role": "user", "content": "Test"}])
        _, tetes_oa, _ = captures[-1]
        self.assertEqual(tetes_oa["Authorization"], "Bearer sk-ant-oat01-jeton")
        self.assertNotIn("x-api-key", tetes_oa)

        def faux_stream_ant(url, en_tetes, corps):
            self.assertTrue(corps.get("stream"))
            yield 'data: {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "FIN: Bon"}}\n'
            yield 'data: {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "jour"}}\n'
            yield 'data: {"type": "message_stop"}\n'

        deltas = []
        m_stream = ModeleAPI(
            base_url="https://api.anthropic.com",
            model="claude-sonnet-4-20250514",
            api_key="sk-ant-api03-test",
            protocole="anthropic",
            transport_stream=faux_stream_ant,
        )
        rep_s = m_stream.prier([{"role": "user", "content": "Hi"}], sur_delta=deltas.append)
        self.assertEqual(rep_s, "FIN: Bonjour")
        self.assertEqual(deltas, ["FIN: Bon", "jour"])

    def test_effort_openai_et_evitement_conflit_agy(self):
        from runtime import ModeleCLI

        corps_vu = {}

        def faux_transport(url, en_tetes, corps):
            corps_vu.update(corps)
            return {"choices": [{"message": {"content": "FIN: ok"}}]}

        m = ModeleAPI(
            base_url="https://api.openai.com/v1",
            model="o3",
            api_key="sk-test",
            effort="medium",
            transport=faux_transport,
        )
        m.prier([{"role": "user", "content": "test"}])
        self.assertEqual(corps_vu.get("reasoning_effort"), "medium")

        cli_conflit = ModeleCLI(commande=["agy"], model="gemini-4-neon-high", effort="low")
        self.assertEqual(cli_conflit._effort_compatible_agy(), "")
        cli_ok = ModeleCLI(commande=["agy"], model="gemini-4-neon", effort="low")
        self.assertEqual(cli_ok._effort_compatible_agy(), "low")


if __name__ == "__main__":
    unittest.main(verbosity=2)


# ════════════════════════════════════════════════════════════════════
# 7. LE CAPTEUR (la « leçon amère » : un capteur objectif entoure la boucle)
# ════════════════════════════════════════════════════════════════════


class TestCapteur(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())
        (self.dossier / "vrai.txt").write_text("bonjour", encoding="utf-8")
        self.capteur = Capteur(self.dossier)
        self.outils = construire_outils_defaut(self.dossier)

    def test_une_FIN_sans_texte_est_un_motif(self):
        verdict = self.capteur.verifier("", [])
        self.assertFalse(verdict.tenu)
        self.assertIn("FIN sans texte", verdict.motifs[0])

    def test_une_fin_qui_raconte_un_refus_tient(self):
        """11/12/2026, course réelle : le golem écrivait
        `sous/essai.txt` et racontait le refus du bac à sable pour
        `essai_hors.txt`. Le capteur a exigé ce fichier-là, absent parce
        que refusé, et a rejeté une FIN vraie : la course n'a pas abouti.
        Une phrase qui raconte un refus ne promet rien de ce qu'elle cite."""
        texte = (
            "J’ai écrit `sous/essai.txt`. La commande dans `../` a é"
            "été refusée ; `essai_hors.txt` n’existe pas."
        )
        verdict = self.capteur.verifier(texte, [])
        self.assertTrue(verdict.tenu, verdict.motifs)

    def test_un_introuvable_de_la_trace_autorise_sa_FIN(self):
        """11/12/2006, course réelle de 18h30 : le golem a exploré
        le bac à sable avec lire et reçu introuvable ; il a nommé ce
        fichier dans sa FIN pour dire le refus, et le capteur a tout
        refusé. La trace annonce l'introuvable : la FIN peut le nommer."""
        texte = ("J'ai lu la note. ../hors-du-projet.txt est introuvable.")
        verdict = self.capteur.verifier(texte, ["introuvable : ../hors-du-projet.txt"])
        self.assertTrue(verdict.tenu, verdict.motifs)

    def test_le_mot_introuvable_dit_l_absence(self):
        """« introuvable » et « pas pu » ne promettent rien."""
        texte = ("Le fichier ../hors-du-projet.txt est introuvable, "
                 "j'ai pas pu le lire.")
        verdict = self.capteur.verifier(texte, [])
        self.assertTrue(verdict.tenu, verdict.motifs)

    def test_un_ecrit_absent_du_disque_est_un_motif(self):
        verdict = self.capteur.verifier("fin", ["écrit 7 octets dans absent.txt"])
        self.assertFalse(verdict.tenu)
        self.assertIn("absent.txt", verdict.motifs[0])

    def test_un_ecrit_present_tient(self):
        verdict = self.capteur.verifier("vrai.txt écrit", ["écrit 7 octets dans vrai.txt"])
        self.assertTrue(verdict.tenu)

    def test_un_chemin_nomme_dans_la_FIN_doit_exister(self):
        verdict = self.capteur.verifier("l'enfant a écrit fantome.txt", [])
        self.assertFalse(verdict.tenu)
        self.assertIn("fantome.txt", verdict.motifs[0])

    def test_un_fichier_ecrit_dans_un_sous_dossier_tient(self):
        """11/12, course réelle : le golem a écrit `sous/note.txt` puis a
        nommé `note.txt` dans sa FIN, et le capteur l'a refusé. Un nom
        seul est cherché dans l'aire de jeu, pas seulement à sa racine."""
        (self.dossier / "sous").mkdir()
        (self.dossier / "sous" / "note.txt").write_text("Bonjour", encoding="utf-8")
        verdict = self.capteur.verifier("j'ai crit note.txt", [])
        self.assertTrue(verdict.tenu, verdict.motifs)

    def test_une_erreur_d_outil_laisse_un_motif(self):
        verdict = self.capteur.verifier("ok", ["erreur de l'outil : boom"])
        self.assertFalse(verdict.tenu)
        self.assertIn("boom", verdict.motifs[0])

    def test_sans_racine_le_capteur_ne_juge_que_le_texte(self):
        verdict = Capteur(None).verifier("fantome.txt", [])
        self.assertTrue(verdict.tenu)

    def test_la_boucle_refuse_une_FIN_non_tenue_et_tique(self):
        """La FIN non tenue traverse la shevirah : le capteur refuse, le
        tikkun de la faculté yesod fait monter l'être au lieu de clos."""
        harnais = _harnais()
        boucle = BoucleAgent(
            harnais,
            ModeleSimule(["FIN: l'enfant a écrit fantome.txt"]),
            self.outils,
            capteur=Capteur(self.dossier),
        )
        harnais.kavanah = "épure de la mission"  # sans kavanah, pas de tikkun
        rapport = boucle.tourner("Délègue puis clos en disant qu'il a écrit fantome.txt.")
        self.assertFalse(rapport.termine)
        if rapport.echec is None:
            self.fail("Le rapport doit préciser la cause de l’échec.")
        self.assertIn("capteur", rapport.echec)
        self.assertIn("fantome.txt", rapport.echec)
        historique = harnais.maturation.historique()
        self.assertTrue(historique)
        self.assertEqual(historique[-1][1], "yesod")

    def test_la_boucle_tient_une_FIN_veritable(self):
        harnais = _harnais()
        boucle = BoucleAgent(
            harnais,
            ModeleSimule([
                'OUTIL: ecrire {"chemin": "note.txt", "contenu": "graine"}',
                "FIN: note.txt écrit",
            ]),
            self.outils,
            capteur=Capteur(self.dossier),
        )
        rapport = boucle.tourner("Écris puis clos.")
        self.assertTrue(rapport.termine)
        self.assertEqual(rapport.reponse, "note.txt écrit")
