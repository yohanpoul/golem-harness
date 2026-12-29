"""Commandes du salon, avec la vraie boucle et deux destinataires en mémoire."""
from __future__ import annotations

import tempfile
import unittest
from contextlib import asynccontextmanager
from itertools import product
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import call, patch

import commandes
import config
from noyau import HarnaisKabbalistique, Inscription
from runtime import BoucleAgent, Capteur, ModeleAPI, ModeleSimule, Outils
from ui import TEXTUAL, GolemConversation

if TYPE_CHECKING or TEXTUAL:
    from textual.widgets import Input, OptionList, TextArea


def messages(*corps):
    return [{"role": "assistant" if i % 2 else "user", "content": texte}
            for i, texte in enumerate(corps)]


@unittest.skipUnless(TEXTUAL, "Textual requis pour le salon")
class TestSalon(unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def discussion(self, *script, outils=None):
        outils = outils or Outils()
        h = HarnaisKabbalistique(Inscription(
            portee="test", permissions=outils.noms(), duree="test", proprietaire="test"))
        self.modele = ModeleSimule(list(script))
        self.boucle = BoucleAgent(h, self.modele, outils, journal=lambda ligne: None)
        with tempfile.TemporaryDirectory() as dossier, patch.object(
            commandes, "copier_presse_papiers", return_value=(True, "copié")
        ) as self.copie:
            self.data = Path(dossier)
            self.app = GolemConversation(self.boucle, h, self.data / "etat.json", "simulé")
            async with self.app.run_test(size=(120, 38)) as self.pilot:
                self.sid = self.app._session_id
                yield
                appels = len(self.modele.prieres), self.copie.call_count
                await self.pilot.pause()
                self.assertFalse(self.app._occupe or self.app._file_attente)
            self.assertEqual((len(self.modele.prieres), self.copie.call_count), appels)

    def saisir(self, *textes):
        for texte in textes:
            self.app.query_one("#saisie", TextArea).load_text(texte)
            self.app.action_envoyer()

    async def palette(self, commande):
        await self.pilot.press("ctrl+p")
        ecran = self.app.screen
        ecran.query_one("#filtre-palette", Input).value = commande
        await self.pilot.pause()
        liste = ecran.query_one("#liste-palette", OptionList)
        assert liste.highlighted is not None
        self.assertEqual(liste.get_option_at_index(liste.highlighted).id, commande)
        await self.pilot.press("enter")

    def reception(self, debut, *corps):
        self.assertEqual(len(self.modele.prieres), debut + 1)
        recu = self.modele.prieres[debut]
        self.assertEqual(recu[0]["role"], "system")
        self.assertEqual(recu[1:], messages(*corps))

    def refus(self, debut, motif):
        self.assertEqual(len(self.modele.prieres), debut)
        self.copie.assert_not_called()
        entree = self.app._historique_salon[-1]
        self.assertIn(entree["type"], ("erreur", "note"))
        self.assertRegex(entree["texte"].lower(), motif)

    async def test_statistiques_du_salon_et_de_la_derniere_demande(self):
        async with self.discussion("FIN: OK", "FIN: Autre"):
            self.saisir("Test", "/usage")
            bilan = self.app._historique_salon[-1]["texte"]
            self.assertIn("4 caractères de demande", bilan)
            self.assertIn("aucun bilan de jetons", bilan)
            self.assertNotIn("envoyés", bilan)
            self.saisir("/new", "/usage")
            self.assertNotIn("Appel 1", self.app._historique_salon[-1]["texte"])
            self.saisir("Deuxième", "/usage")
            self.assertIn("8 caractères de demande", self.app._historique_salon[-1]["texte"])
            self.saisir("/resume " + self.sid, "/usage")
            self.assertEqual(self.app._historique_salon[-1]["texte"], bilan)

    async def test_annulation(self):
        # Chaque geste final part d'un salon neuf. Une copie exacte ne prouve
        # ni la provenance de la réponse ni la justesse du prochain contexte.
        for cas, retrait in product(("vide", "succès", "simple"), ("/undo 1", "/rewind 3")):
            voies = ("saisie", "palette") if cas != "simple" else ("sans",)
            fil = ["A", "a"]
            if cas != "vide":
                fil += ["B", "b"]
            if cas != "simple":
                fil += ["B", "r"]
            reponses = fil[1::2]
            gestes = ["N", "/retry", "/copy", "/copy abc", "direct", "via new"]
            gestes += [f"/copy {i}" for i in range(1, len(reponses) + 2)]
            for voie, geste in product(voies, gestes):
                with self.subTest(cas=cas, voie=voie, retrait=retrait, geste=geste):
                    script = ["FIN: a", "FIN:" if cas == "vide" else "FIN: b"]
                    if cas != "simple":
                        script.append("FIN: r")
                    async with self.discussion(*script, "FIN: c", "FIN: suite"):
                        self.saisir("A", "B")
                        if voie == "palette":
                            await self.palette("retry")
                        elif voie == "saisie":
                            self.saisir("/retry")
                        self.reception(len(script) - 1, *fil[:-1])
                        self.saisir("C")
                        self.reception(len(script), *fil, "C")
                        self.assertEqual(self.boucle._fil, messages(*fil, "C", "c"))
                        self.saisir(retrait)
                        self.assertEqual(self.app.query_one("#saisie", TextArea).text, "C")
                        self.assertEqual(self.boucle._fil, messages(*fil))
                        debut = len(script) + 1
                        if geste in ("direct", "via new"):
                            if geste == "via new":
                                self.saisir("/new")
                            self.saisir("/resume " + self.sid)
                            self.assertEqual(self.app._session_id, self.sid)
                            self.assertEqual(self.boucle._fil, messages(*fil))
                            session = config.charger_session(self.data, self.sid)
                            assert session is not None
                            self.assertEqual(session["fil"], messages(*fil))
                            self.assertNotIn("c", [e.get("texte") for e in self.app._historique_salon])
                        if geste.startswith("/copy"):
                            self.saisir(geste)
                            rang = geste.partition(" ")[2] or str(len(reponses))
                            if rang.isdigit() and int(rang) <= len(reponses):
                                self.copie.assert_called_once_with(reponses[int(rang) - 1])
                                self.assertEqual(len(self.modele.prieres), debut)
                            else:
                                self.refus(debut, "numéro|rang")
                        else:
                            relance = geste == "/retry"
                            self.saisir("/retry" if relance else "N")
                            self.reception(debut, *fil, "B" if relance else "N")
                            self.copie.assert_not_called()

    async def test_retour_dans_les_deux_sens(self):
        for cible, geste in product(("Alpha", "Beta"), ("/retry", "/copy", "/copy 1")):
            autre = "Beta" if cible == "Alpha" else "Alpha"
            with self.subTest(cible=cible, geste=geste):
                async with self.discussion("FIN: " + cible, "FIN: " + autre, "FIN: suite"):
                    self.saisir("/title " + cible, cible.upper(), "/new " + autre,
                                autre.upper(), "/resume " + self.sid, geste)
                    self.assertEqual(self.app._session_id, self.sid)
                    if geste == "/retry":
                        self.reception(2, cible.upper(), cible, cible.upper())
                        self.copie.assert_not_called()
                    else:
                        self.assertEqual(len(self.modele.prieres), 2)
                        self.copie.assert_called_once_with(cible)

    async def test_accuse_absent(self):
        for agit, voie in product((False, True), ("saisie", "palette")):
            with self.subTest(agit=agit, voie=voie):
                marques = []

                def marquer():
                    if agit:
                        marques.append(1)
                    raise TimeoutError("accusé absent")

                outils = Outils()
                outils.enregistrer("marquer", "test", marquer)
                async with self.discussion("FIN: a", "OUTIL: marquer {}", "FIN:",
                                           "FIN: surprise", outils=outils):
                    self.saisir("A", "B")
                    self.assertEqual(marques, [1] if agit else [])
                    self.assertIn("accusé absent", self.modele.prieres[2][-1]["content"])
                    if voie == "palette":
                        await self.palette("retry")
                    else:
                        self.saisir("/retry")
                    self.refus(3, "effet|déjà agi")
                    self.saisir("/new", "/resume " + self.sid, "/relancer")
                    self.refus(3, "effet|déjà agi")
                    self.saisir("/undo", "/retry")
                    self.reception(3, "A", "a", "A")

    async def test_copie_et_annexe(self):
        async with self.discussion("FIN: **un**\ndeux", "FIN: annexe", "FIN: suite"):
            self.saisir("/copier")
            self.refus(0, "réponse")
            self.saisir("/retry")
            self.refus(0, "message|demande")
            self.saisir("A", "/btw question")
            for arg in ("0", "-1", "1 2", "²", "9" * 100):
                self.saisir("/copier " + arg)
                self.refus(2, "numéro|rang")
            self.saisir("/copier 1", "/copier 2")
            await self.palette("copy")
            self.assertEqual(self.copie.call_args_list,
                             [call("**un**\ndeux"), call("annexe"), call("annexe")])
            self.saisir("/relancer")
            self.reception(2, "A", "**un**\ndeux", "A")

    async def test_textes_identiques_et_limite(self):
        async with self.discussion("FIN: même", "FIN: même", "FIN: même", "FIN: fin"):
            self.boucle.LIMITE_FIL = 4
            self.saisir("A", "B", "C", "/undo", "/new", "/resume " + self.sid, "/retry")
            self.reception(3, "B", "même", "B")

    async def test_ne_pas_repeupler_le_fil_compacte(self):
        for garder in (0, 1):
            with self.subTest(garder=garder):
                async with self.discussion("FIN: a", "FIN: b", "FIN: fin"):
                    self.saisir("A", "B", f"/compress {garder}", "/new",
                                "/resume " + self.sid, "/undo", "/copy", "N")
                    self.copie.assert_called_once_with("a")
                    self.reception(2, "N")

    async def test_ancienne_session_sans_lien_certain(self):
        historique = [{"type": "utilisateur", "texte": "A"},
                      {"type": "reponse", "texte": "a"},
                      {"type": "utilisateur", "texte": "B"},
                      {"type": "inacheve", "tours": 1},
                      {"type": "utilisateur", "texte": "/retry"},
                      {"type": "reponse", "texte": "r"}]
        for fil in (None, [], messages("A", "a", "A", "r")):
            with self.subTest(fil=fil):
                async with self.discussion("FIN: suite"):
                    config.sauvegarder_session(self.data, "ancien", titre="ancien",
                                               historique=historique, fil=fil)
                    self.saisir("/resume ancien", "/relancer")
                    self.refus(0, "effet|incertain|vérifier")
                    self.saisir("/copier", "/new", "/resume ancien", "N")
                    self.copie.assert_called_once_with("r")
                    attendu = [] if fil == [] else ["A", "a"]
                    self.reception(0, *attendu, "N")

    async def test_aucune_commande_differee(self):
        async with self.discussion("FIN: a", "FIN: b"):
            self.saisir("A")
            self.app._occupe = True
            self.saisir("/retry", "/relancer", "/copy", "/copier 1", "/queue add /retry")
            await self.palette("retry")
            self.assertEqual(len(self.modele.prieres), 1)
            self.assertEqual(self.copie.call_args_list, [call("a"), call("a")])
            self.assertFalse(self.app._file_attente)
            self.app._occupe = False
            self.saisir("B")
            self.reception(1, "A", "a", "B")

    async def test_file_vidangee_a_la_fin_du_tour(self):
        outils = Outils()

        def pendant_le_tour():
            self.saisir("ensuite", "/retry", "/copier", "/queue add /copy 1")
            return "ok"

        outils.enregistrer("attendre", "test", pendant_le_tour)
        async with self.discussion("FIN: a", "OUTIL: attendre {}", "FIN: b",
                                   "FIN: suite", "FIN: fin", outils=outils):
            self.saisir("A", "B")
            self.copie.assert_called_once_with("a")
            self.reception(3, "A", "a", "B", "b", "ensuite")
            self.saisir("/relancer")
            self.reception(4, "A", "a", "B", "b", "ensuite", "suite", "ensuite")

    async def test_refus_avant_appel_ne_prouve_pas_un_effet(self):
        async with self.discussion("OUTIL: inconnu {}", "FIN:", "FIN: suite"):
            self.saisir("A", "/retry")
            self.reception(2, "A")

    async def test_effet_incertain_pendant_la_relance(self):
        outils = Outils()

        def modifier():
            raise TimeoutError("accusé absent")

        outils.enregistrer("modifier", "test", modifier)
        async with self.discussion("FIN: a", "OUTIL: modifier {}", "FIN:",
                                   "FIN: surprise", outils=outils):
            self.saisir("A", "/relancer", "/new", "/resume " + self.sid, "/retry")
            self.assertIn("accusé absent", self.modele.prieres[2][-1]["content"])
            self.refus(3, "effet|déjà agi")
            self.saisir("/copy")
            self.copie.assert_called_once_with("a")

    async def test_exception_apres_appel_puis_nouvelle_application(self):
        appels = []
        outils = Outils()
        outils.enregistrer("modifier", "test", lambda: appels.append(1) or "ok")
        async with self.discussion("FIN: a", outils=outils):
            self.saisir("A")
            with patch.object(self.modele, "prier",
                              side_effect=["OUTIL: modifier {}", RuntimeError("interruption")]):
                self.saisir("/retry")
            self.assertEqual(appels, [1])
            sid = self.sid
            fichier = (self.data / "sessions" / f"{sid}.json").read_bytes()

        async with self.discussion("FIN: surprise"):
            sessions = self.data / "sessions"
            sessions.mkdir(exist_ok=True)
            (sessions / f"{sid}.json").write_bytes(fichier)
            self.saisir("/resume " + sid, "/retry")
            self.refus(0, "effet|déjà agi")
            self.saisir("/copy")
            self.copie.assert_called_once_with("a")

    async def test_rejet_explique_sans_oublier_le_message_humain(self):
        source = "La carte doit rester à Brest."
        correctif = "Correction. La carte va à Lorient."
        suite = "Où va la carte ?"
        for texte in ("", "Livré dans fausse-annonce.txt"):
            for chemin in ([], ["/new", "/resume"], ["/compress 0", "/new", "/resume"]):
                with self.subTest(texte=texte, chemin=chemin):
                    async with self.discussion("FIN: Bien reçu.", "FIN: " + texte, "FIN: Lorient"):
                        self.boucle.capteur = Capteur(self.data)
                        self.saisir(source, correctif)
                        rejet = self.app._historique_salon[-1]
                        self.assertEqual(rejet["type"], "inacheve")
                        self.assertIn("écartée", rejet.get("avis", ""))
                        self.assertNotIn("fausse-annonce", rejet["avis"])
                        self.saisir("/copy")
                        self.copie.assert_called_once_with("Bien reçu.")
                        self.saisir(*(s + " " + self.sid if s == "/resume" else s for s in chemin))
                        self.saisir(suite)
                        self.assertEqual(len(self.modele.prieres), 3)
                        recu = self.modele.prieres[2]
                        self.assertNotIn("fausse-annonce", str(recu))
                        self.assertNotIn("fausse-annonce", str(self.boucle._fil))
                        self.assertEqual([x["content"] for x in recu if x["role"] == "user"],
                                         ([] if "/compress 0" in chemin else [source]) + [correctif, suite])
                        self.assertEqual(recu[-2], {"role": "assistant", "content": rejet["avis"]})
                        self.saisir("/copy")
                        self.copie.assert_called_with("Lorient")

    async def test_rejet_ephemere_et_autre_salon_restent_separes(self):
        async with self.discussion("FIN: ", "FIN: ", "FIN: autre", "FIN: retour"):
            self.saisir("Ma destination est Blois", "/btw Tours ?", "/new", "Autre")
            self.reception(2, "Autre")
            self.saisir("/resume " + self.sid, "Ma destination ?")
            recu = self.modele.prieres[-1]
            self.assertNotIn("Tours ?", str(recu))
            self.assertNotIn("Autre", str(recu))
            self.assertIn("Ma destination est Blois", str(recu))

    async def test_rejet_puis_relance_sans_dupliquer_la_demande(self):
        async with self.discussion("FIN:", "FIN: accord", "FIN: suite"):
            self.saisir("Demande corrigée", "/retry")
            self.reception(1, "Demande corrigée")
            self.saisir("/new", "/resume " + self.sid, "Suite")
            self.reception(2, "Demande corrigée", "accord", "Suite")

    async def test_rejet_un_fragment_brut_ne_devient_pas_visible(self):
        async with self.discussion():
            flux = self.app.query_one("#flux-direct")
            self.app._sur_delta("FIN: Résultat confidentiel non vérifié")
            await self.pilot.pause()
            self.assertNotIn("confidentiel", str(flux.render()))

    async def test_rappel_premiere_question_avec_choix_corrige_apres_coupe(self):
        for salon, valeur in product((False, True), ("20", "40")):
            with self.subTest(salon=salon, valeur=valeur):
                async with self.discussion(*["FIN: reçu"] * 4, "FIN: oui"):
                    choix = f"Pour P7, 50 est caduc. Seuil corrigé obligatoire {valeur}"
                    question = "P7 mesure 30. Faut-il alerter selon le seuil corrigé ?"
                    self.saisir("Pour P7, le seuil est 50.", choix,
                                "Pour P8, le seuil corrigé est 25.", "Contrôle demain.", "/compress 2")
                    if salon:
                        self.saisir("/new", "/resume " + self.sid)
                    avant = self.boucle._fil.copy()
                    self.saisir(question)
                    recu = self.modele.prieres[-1]
                    self.assertEqual([x["content"] for x in recu if x["role"] == "user"], [choix, question])
                    self.assertNotIn("25", str(recu[1:]))
                    self.assertEqual(self.boucle._fil[:-2], avant)

    async def test_rappel_demande_et_correction_dans_les_deux_ordres(self):
        for avant in (True, False):
            with self.subTest(avant=avant):
                async with self.discussion("FIN: OK", "FIN: OK", "FIN: OK", "FIN: réponse"):
                    seuil = "Pour W, le seuil corrigé est 55."
                    question = "W mesure 70. Faut-il alerter ?"
                    suite = "Reformule ma question avec la mesure et le seuil à jour, sans y répondre."
                    utiles = [seuil, question] if avant else [question, seuil]
                    self.saisir(*utiles, "Contrôle demain.", "/compress 0", "/new",
                                "/resume " + self.sid, suite)
                    self.assertEqual([x["content"] for x in self.modele.prieres[-1] if x["role"] == "user"],
                                     [*utiles, suite])

    async def test_rappel_un_retrait_et_une_annulation_ne_sont_pas_le_meme_geste(self):
        async with self.discussion(*["FIN: d’accord"] * 6):
            initial = "Pour le lot 21, je corrige la couleur. Bleu."
            dernier = "Pour le lot 21, je corrige la couleur. Vert."
            question = "Quelle est la couleur du lot 21 après ma correction ?"
            self.saisir(initial, dernier, "/compress 0", "/undo", question)
            self.assertIn(initial, str(self.modele.prieres[-1]))
            self.assertNotIn(dernier, str(self.modele.prieres[-1]))
            self.saisir("Pour le lot 21, je retire la couleur.", "/compress 0",
                        "/new", "/resume " + self.sid, question)
            self.refus(4, "couleur")
            self.assertNotIn("Bleu", self.app._historique_salon[-1]["texte"])
            self.saisir(dernier, "/compress 0", question)
            self.assertIn(dernier, str(self.modele.prieres[-1]))
            self.assertNotIn(initial, str(self.modele.prieres[-1]))

    async def test_rappel_une_annulation_retablit_seulement_la_declaration_visee(self):
        debut = "Pour le ticket D7, la date initiale est le 14."
        changement = "Pour le ticket D7, je corrige la date. Le 27."
        question = "Quelle date retenir pour D7 compte tenu de ma correction ?"
        for action in ("/undo", "/rewind 2"):
            with self.subTest(action=action):
                async with self.discussion("FIN: OK", "FIN:", "FIN: 14"):
                    self.saisir(debut, changement, action, "/new", "/resume " + self.sid, question)
                    recu = self.modele.prieres[-1]
                    self.assertEqual([x["content"] for x in recu if x["role"] == "user"], [debut, question])
                    self.assertNotIn(changement, str(self.app._historique_salon))
            async with self.discussion("FIN: OK", "FIN: OK"):
                self.saisir(debut, changement.replace("D7", "D8"), action, question)
                self.refus(2, "date")

    async def test_rappel_apres_coupe_le_sujet_independant_ne_recoit_rien_du_rejet(self):
        source = "Pour le projet M2, je corrige le prix. 27 euros."
        for sujet in ("Combien font cinq et trois ?", "Quel est le prix pour M4 ?"):
            with self.subTest(sujet=sujet):
                async with self.discussion("FIN:", "FIN: réponse", "FIN: réponse"):
                    self.saisir(source, "/compress 0", "/new", "/resume " + self.sid, sujet)
                    self.reception(1, sujet)
                    self.saisir("Combien coûte M2 ?")
                    self.assertIn(source, str(self.modele.prieres[-1]))

    async def test_rappel_l_apercu_ne_coupe_pas_une_demande_en_attente(self):
        for option in ("--preview", "--dry-run"):
            async with self.discussion("FIN:", "FIN: Suite"):
                self.saisir("La pièce se trouve sur le bureau.", "/compress 0 " + option, "Et ensuite ?")
                self.assertIn("La pièce", str(self.modele.prieres[-1]))

    async def test_rappel_retrait_trop_long_ne_laisse_pas_reapparaitre_la_valeur(self):
        async with self.discussion("FIN: OK", "FIN: surprise"):
            self.saisir("Pour E8, je corrige le montant. 55 euros.")
            self.boucle.seuil_debordement = 1500
            self.saisir("Pour E8, je retire ce montant. " + "x" * 2500)
            self.assertTrue(self.app._historique_salon[-1]["debordement"])
            self.saisir("/compress 0", "/new", "/resume " + self.sid, "Quel est le montant corrigé pour E8 ?")
            self.refus(1, "montant")

    async def test_rappel_ambigu_ou_incomplet_ne_depend_pas_du_modele(self):
        async with self.discussion("FIN: OK", "FIN: OK", "FIN: autre"):
            self.saisir("Pour Q3, le seuil corrigé est 40.", "Pour Q4, le seuil corrigé est 80.",
                        "/compress 0", "Quel est le seuil corrigé ?")
            self.refus(2, "sujet|dossier|précise")
            self.saisir("Quel est le seuil corrigé de K2 ?")
            self.refus(2, "seuil")
            self.saisir("Reprends ma question sur A5 avec ma dernière correction.")
            self.refus(2, "question")
            self.saisir("Donne-moi la capitale de la Grèce.")
            self.reception(2, "Donne-moi la capitale de la Grèce.")

    async def test_rappel_n_emprunte_pas_un_autre_salon_ou_la_reponse_du_modele(self):
        async with self.discussion("FIN: Pour P7, le seuil corrigé est 8.", "FIN: reçu", "FIN: OK"):
            self.saisir("Bonjour.", "/new", "Pour P7, le seuil corrigé est 4.",
                        "/resume " + self.sid, "Quel est le seuil corrigé de P7 ?")
            self.refus(2, "seuil")
            self.saisir("/btw Pour P7, le seuil corrigé est 7.", "Quel est le seuil corrigé de P7 ?")
            self.refus(3, "seuil")

    async def test_rappel_une_reprise_abregee_retrouve_le_risque_du_depart(self):
        corps = []
        def envoyer(url, entetes, requete):
            corps.append(requete)
            if len(corps) == 2:
                raise TimeoutError("réponse perdue")
            return {"choices": [{"message": {"content": "FIN: reçu"}}]}

        async with self.discussion():
            self.boucle.modele = ModeleAPI(model="m", transport=envoyer)
            self.saisir("Pour F9, le seuil corrigé est 16.", "F9 dépasse-t-il le seuil corrigé ?",
                        "/compress 0", "/new", "/resume " + self.sid,
                        "Reprends ma question sur F9 avec ma dernière correction.")
            self.assertEqual(len(corps), 2)
            self.assertIn("doublon", self.app._historique_salon[-1]["texte"])
            self.saisir("Quelle est la couleur du dossier voisin ?")
            self.assertEqual(len(corps), 3)
            self.assertNotIn("F9", str(corps[-1]))

    async def test_rappel_verifie_la_place_apres_reconstitution(self):
        async with self.discussion("FIN: bon", "FIN: surprise"):
            self.saisir("Pour l’article D5, je corrige le libellé. " + "x" * 800, "/compress 0")
            self.boucle.seuil_debordement = len(self.boucle.prompt_constitution()) + 500
            self.saisir("Quel libellé retenir pour D5 avec ma correction ?")
            self.assertEqual(len(self.modele.prieres), 1)
            self.assertIn("limite", str(self.app._historique_salon[-1]))

    async def test_remise_unique_en_cas_de_panne_et_apres_reprise(self):
        depots = []

        def envoyer(url, entetes, corps):
            depots.append(corps["messages"][-1]["content"])
            if len(depots) == 1:
                raise TimeoutError("lecture interrompue")
            return {"choices": [{"message": {"content": "FIN: reçu"}}]}

        async with self.discussion():
            self.boucle.modele = ModeleAPI(model="m", transport=envoyer)
            self.saisir("Opération X")
            self.assertIn("doublon", str(self.app._historique_salon[-1]))
            self.saisir("/retry", "/compress", "/new", "/resume " + self.sid)
            await self.palette("retry")
            self.saisir("/fast on", "Opération X", "/relancer", "/queue add Opération X")
            self.assertEqual(["Opération X"], depots)
            self.saisir("Autre demande")
            self.assertEqual(2, len(depots))
            self.assertTrue(depots[-1].endswith("Autre demande"))
            self.saisir("/copy")
            self.copie.assert_called_once_with("reçu")
            self.saisir("/new", "Opération X")
            self.assertEqual(3, len(depots))
            self.saisir("/resume " + self.sid, "Opération X")
            self.assertEqual(3, len(depots))

    async def test_remise_unique_un_doublon_ne_bloque_pas_la_file(self):
        async with self.discussion("FIN: oui", "FIN: suite"):
            self.boucle.suspendre_envoi("Incertain")
            self.app._file_attente.extend(["Incertain", "Incertain", "Libre"])
            self.saisir("Initiale")
            self.reception(1, "Initiale", "oui", "Libre")
            self.assertFalse(self.app._file_attente)

    async def test_outils_retires_sur_le_vrai_registre_puis_restaures(self):
        appels = []
        outils = Outils()
        outils.enregistrer("ecrire", "noter", lambda: appels.append(1) or "Fait")
        async with self.discussion('OUTIL: ecrire {}', 'OUTIL: ecrire {}', 'FIN: OK', outils=outils):
            self.saisir("/tools disable ecrire")
            self.assertNotIn("ecrire", outils.noms())
            self.assertEqual(config.charger_config(self.data)["outils_desactives"], ["ecrire"])
            self.saisir("Inscris le premier nombre")
            self.assertFalse(appels)
            self.assertNotIn("  - ecrire", self.modele.prieres[0][0]["content"])
            self.assertIn("désactivé", str(self.app._historique_salon[-1]))
            self.saisir("/outils enable ecrire", "Inscris le deuxième nombre")
            self.assertEqual(appels, [1])
            self.assertEqual(config.charger_config(self.data)["outils_desactives"], [])

    async def test_commande_locale_en_file_avant_la_prochaine_demande(self):
        outils = Outils()
        outils.enregistrer("ecrire", "noter", lambda: "Fait")
        async with self.discussion("FIN: OK", "FIN: Autre", outils=outils):
            self.app._file_attente.extend(["/tools disable ecrire", "/tools", "Seconde"])
            self.saisir("Première")
            self.assertEqual(len(self.modele.prieres), 2)
            self.assertNotIn("ecrire", outils.noms())
            self.assertNotIn("/tools", str(self.modele.prieres))
            self.assertIn("Outils actifs", str(self.app._historique_salon))
            self.assertNotIn("introuvable", str(self.app._historique_salon))

    async def test_statut_apres_rejet_puis_reussite(self):
        async with self.discussion("FIN:", "FIN: Oui"):
            self.saisir("Rejet")
            self.assertIn("écartée", self.app._statut_courant)
            self.saisir("Suite")
            self.assertIn("prêt", self.app._statut_courant)

    async def test_outils_au_redemarrage_et_sauvegarde_indisponible(self):
        outils = Outils()
        outils.enregistrer("ecrire", "noter", lambda: "Fait")
        async with self.discussion(outils=outils):
            with patch.object(config, "mettre_a_jour_config", side_effect=OSError("test")):
                self.saisir("/tools disable ecrire")
            self.assertIn("Sauvegarde impossible", str(self.app._historique_salon[-1]))
            self.assertFalse(outils.noms())
            self.saisir("/tools disable ecrire")
            nouveaux = Outils()
            nouveaux.enregistrer("ecrire", "noter", lambda: "Fait")
            b = BoucleAgent(self.boucle.harnais, self.modele, nouveaux)
            GolemConversation(b, b.harnais, self.data / "etat.json", "simulé")
            self.assertNotIn("ecrire", nouveaux.noms())

    async def test_la_file_ne_change_pas_le_salon_de_la_prochaine_question(self):
        async with self.discussion("FIN: OK"):
            self.saisir("/queue add /new", "/queue add /undo", "/queue add /stop", "Question")
            self.assertEqual(self.app._session_id, self.sid)
            self.assertEqual(len(self.modele.prieres), 1)
            self.assertEqual(self.modele.prieres[0][-1]["content"], "Question")
            self.assertEqual(str(self.app._historique_salon).count("hors de la file"), 3)

    async def test_arret_annexe_ne_remplace_pas_la_reponse_copiable(self):
        async with self.discussion("FIN: Texte initial"):
            self.saisir("Première")

            def repondre(url, entetes, corps):
                self.saisir("/stop")
                return {"choices": [{"message": {"content": "FIN: Annexe tardive"}}]}

            self.boucle.modele = ModeleAPI(model="m", transport=repondre)
            self.saisir("/btw Information", "/copy")
            self.copie.assert_called_once_with("Texte initial")
            self.assertNotIn("Annexe tardive", str(self.app._historique_salon))
            self.assertEqual(self.boucle._fil, messages("Première", "Texte initial"))

    async def test_arret_apres_retour_sans_effet_ni_fausse_reussite(self):
        effets = []
        outils = Outils()
        outils.enregistrer("ecrire", "écriture", lambda: effets.append("effet") or "fait")
        async with self.discussion(outils=outils):
            remises = []

            def repondre(url, entetes, corps):
                remises.append(corps)
                if len(remises) == 1:
                    self.saisir("/stop")
                    texte = "OUTIL: ecrire {}"
                else:
                    texte = "FIN: Autre"
                return {"choices": [{"message": {"content": texte}}]}

            self.boucle.modele = ModeleAPI(model="m", transport=repondre)
            self.saisir("Première")
            self.assertFalse(effets)
            self.assertFalse(self.boucle._fil)
            self.assertIn("interrompu", self.app._statut_courant)
            self.saisir("/retry", "/new", "/resume " + self.sid, "Première")
            self.assertEqual(len(remises), 1)
            self.saisir("Autre")
            self.assertEqual(len(remises), 2)
            self.assertNotIn("Première", str(remises[-1]))

    async def test_remise_unique_sauvegarde_impossible_avant_le_premier_depart(self):
        async with self.discussion("FIN: reçu"):
            with patch.object(config, "sauvegarder_session", side_effect=OSError("test")):
                self.saisir("Premier message")
                self.refus(0, "sauvegard")
            self.saisir("/retry")
            self.reception(0, "Premier message")

    async def test_remise_unique_la_sauvegarde_precede_meme_une_relance(self):
        captures = []
        async with self.discussion("FIN: oui"):
            self.saisir("Commande")
            sid = self.sid

            def relever(url, entetes, corps):
                captures.append((self.data / "sessions" / (sid + ".json")).read_bytes())
                return {"choices": [{"message": {"content": "FIN: reçu"}}]}

            self.boucle.modele = ModeleAPI(model="m", transport=relever)
            self.saisir("/retry")
            self.assertEqual(1, len(captures))
            self.saisir("/retry")
            self.assertEqual(2, len(captures))
        async with self.discussion("FIN: autre"):
            sessions = self.data / "sessions"
            sessions.mkdir(exist_ok=True)
            (sessions / (sid + ".json")).write_bytes(captures[0])
            self.saisir("/resume " + sid, "/retry", "Commande", "/undo", "Commande")
            self.refus(0, "doublon")
            self.saisir("Indépendante")
            self.assertEqual(1, len(self.modele.prieres))

    async def test_remise_unique_si_sauvegarde_impossible_aucune_relance(self):
        async with self.discussion("FIN: oui", "FIN: réponse"):
            self.saisir("Message initial")
            with patch.object(config, "sauvegarder_session", side_effect=OSError("test")):
                self.saisir("/retry")
                self.refus(1, "sauvegard|enregistr")
            self.saisir("/retry")
            self.reception(1, "Message initial", "oui", "Message initial")

    async def test_reponse_annexe_apres_reprise_et_relance_par_palette(self):
        async with self.discussion("FIN: a", "FIN: x", "FIN: suite"):
            self.saisir("A", "/btw question", "/new", "/resume " + self.sid)
            await self.palette("copy")
            self.copie.assert_called_once_with("x")
            await self.palette("retry")
            self.reception(2, "A", "a", "A")

    async def test_reponse_sans_paire_dans_une_ancienne_session(self):
        async with self.discussion("FIN: suite"):
            historique = [{"type": "utilisateur", "texte": "A"},
                          {"type": "reponse", "texte": "a"},
                          {"type": "utilisateur", "texte": "B"},
                          {"type": "reponse", "texte": "b"},
                          {"type": "reponse", "texte": "r"}]
            config.sauvegarder_session(self.data, "ancien", titre="ancien",
                                       historique=historique, fil=messages("A", "a", "B", "b"))
            self.saisir("/resume ancien", "/copy", "/new", "/resume ancien", "N")
            self.copie.assert_called_once_with("r")
            self.reception(0, "A", "a", "B", "b", "N")

    async def test_ecriture_impossible_apres_annulation(self):
        async with self.discussion("FIN: a", "FIN: c", "FIN: suite"):
            self.saisir("A", "C")
            with patch.object(config, "sauvegarder_session", side_effect=OSError("test")):
                self.saisir("/undo", "/new")
                self.assertEqual(self.app._session_id, self.sid)
                self.refus(2, "enregistr|sauvegard")
            self.saisir("/resume " + self.sid, "/copy", "N")
            self.copie.assert_called_once_with("a")
            self.reception(2, "A", "a", "N")

    async def test_aucune_paire_quand_la_derniere_demande_est_annulee(self):
        async with self.discussion("FIN: a", "FIN: suite"):
            self.saisir("A", "/rewind 1", "/resume " + self.sid, "/copier")
            self.refus(1, "réponse")
            self.saisir("/retry")
            self.refus(1, "demande")
            self.saisir("N")
            self.reception(1, "N")

    async def test_tentative_sans_effet_apres_reouverture_et_changement_de_style(self):
        async with self.discussion("FIN: a", "FIN:", "FIN: r", "FIN: suite"):
            self.saisir("/fast on", "A", "/fast off", "B", "/new",
                        "/resume " + self.sid, "/retry")
            initial = self.modele.prieres[0][-1]["content"]
            self.assertNotEqual(initial, "A")
            self.reception(2, initial, "a", "B")
            self.saisir("C", "/undo", "/new", "/resume " + self.sid, "/copy")
            self.copie.assert_called_once_with("r")
            self.assertEqual(self.boucle._fil, messages(initial, "a", "B", "r"))
