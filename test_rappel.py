"""Reprises ciblées du salon. Les exemples opposés ne requièrent aucun modèle."""
import unittest

from commandes import fil_du_salon
from rappel import Message, retrouver
from runtime import empreinte_demande


class TestRappel(unittest.TestCase):
    def choisir(self, textes, demande):
        return retrouver(demande, [Message(i, t) for i, t in enumerate(textes)], set())

    def test_deux_noms_meme_champ_dans_les_deux_ordres(self):
        bleu = "Pour le dossier Dauphin, je corrige la couleur. Bleu."
        vert = "Pour le dossier Héron, je corrige la couleur. Vert."
        for paire in ([bleu, vert], [vert, bleu]):
            for sujet, source in [("Dauphin", bleu), ("Héron", vert)]:
                demande = f"Quelle couleur pour le dossier {sujet} après ma correction ?"
                with self.subTest(paire=paire, sujet=sujet):
                    self.assertEqual(self.choisir(paire, demande), [paire.index(source)])
        with self.assertRaisesRegex(ValueError, "sujet|dossier"):
            self.choisir([bleu, vert], "Quelle est la couleur corrigée ?")

    def test_le_retrait_qui_ne_repete_pas_la_cible_prime_sur_une_ancienne_valeur(self):
        a = "Pour F4, la date corrigée est mardi."
        q = "Quelle est la date corrigée pour F4 ?"
        for retrait in ("Je retire cette date.", "Finalement cette date est en attente.",
                        "Cette date n’est plus valable.", "Je ne veux plus de cette date.",
                        "Pour F4, j’annule ma correction."):
            with self.subTest(retrait=retrait), self.assertRaisesRegex(ValueError, "date"):
                self.choisir([a, retrait], q)
        self.assertEqual(self.choisir([a, "Pour F5, je retire cette date."], q), [0])

    def test_pas_de_question_inventee_ni_de_recuperation_sur_un_verbe_ordinaire(self):
        for texte in ("Explique le principe de correction d’une erreur de date.",
                      "Rappelle à Lina que sa question sera revue.",
                      "Reformule la question suivante. Quel jour sommes-nous ?",
                      "Quelle est la correction du code Python ci-dessous ?\nprint(12)"):
            with self.subTest(texte=texte):
                self.assertIsNone(self.choisir(["Une question ?"], texte))

    def test_un_identifiant_est_distinct_d_un_nombre_et_d_un_fichier(self):
        a = "Pour le lot 7, je corrige le prix. 17 euros."
        b = "Pour le lot 17, je corrige le prix. 7 euros."
        self.assertEqual(self.choisir([a,b], "Rappelle le prix corrigé du lot 7."), [0])
        a = "Pour bleu.md, je corrige la valeur. 5."
        b = "Pour vert.md, je corrige la valeur. 4."
        self.assertEqual(self.choisir([a,b], "Quelle est la valeur corrigée de bleu.md ?"), [0])

    def test_demande_ambigue_si_plusieurs_sujets_et_aucune_ancre(self):
        a = "Pour M8, le seuil corrigé est 33."
        b = "Pour M9, le seuil corrigé est 48."
        for lignes in ([a,b], [b,a]):
            with self.assertRaisesRegex(ValueError, "sujet|dossier"):
                self.choisir(lignes, "Quel seuil retenir après ma correction ?")
        with self.assertRaisesRegex(ValueError, "seuil"):
            self.choisir([a,b],"Quel est le seuil corrigé pour Z5 ?")

    def test_ancienne_sauvegarde_avec_reponse_directe_sans_numero(self):
        source = "Pour N8, le seuil corrigé est 60."
        historique = [{"type": "utilisateur", "texte": source},
                      {"type": "reponse", "texte": "Oui."},
                      {"type": "utilisateur", "texte": "/compress 0"},
                      {"type": "utilisateur", "texte": "Quel est le seuil corrigé de N8 ?"}]
        self.assertEqual(fil_du_salon(historique, [], [], 3, set()),
                         [{"role": "user", "content": source}])
        historique[1] = {"type": "note", "texte": "Pas de réponse prouvée."}
        with self.assertRaisesRegex(ValueError, "seuil"):
            fil_du_salon(historique, [], [], 3, set())

    def test_seconde_saisie_ne_remplace_pas_le_risque_d_origine(self):
        q = "Envoie le formulaire de R6."
        risque = {empreinte_demande(q)}
        for suite in ("Réessaie.", "Refais-le.", "Relance la même demande.", "Renvoie le formulaire de R6."):
            with self.subTest(suite=suite), self.assertRaisesRegex(ValueError, "doublon"):
                retrouver(suite, [Message(1,q)], risque)
        for t in ("Quel est le statut de R6 ?", "Envoie le formulaire de R8."):
            self.assertIsNone(retrouver(t, [Message(1,q)], risque))

    def test_reformulation_de_la_derniere_question_avec_un_seuil_remplace(self):
        a = "Pour J, 50 est caduc. Seuil corrigé obligatoire 20."
        q = "J mesure 30. Alerte si la mesure dépasse strictement le seuil corrigé. Faut-il alerter ?"
        b = "Pour J, 20 est caduc. Seuil corrigé obligatoire 40."
        c = "Pour H, la quantité corrigée est 12."
        suite = "Reformule ma question avec la mesure et le seuil à jour, sans y répondre."
        self.assertEqual(self.choisir([a,q,b,c], suite), [1,2])
        with self.assertRaisesRegex(ValueError, "seuil"):
            self.choisir([a,q,b,c,"J, 40 caduc, seuil en attente"], suite)

    def test_une_reponse_sur_le_bon_sujet_ne_retablit_pas_la_mauvaise_valeur(self):
        a = "Pour F9, la date corrigée est le 30."
        b = "Pour F9, mardi est caduc. Nouvelle date le 14."
        c = "Pour F9, le prix corrigé est de cinq euros."
        self.assertEqual(self.choisir([a,b,c],"Quelle est la date corrigée pour F9 ?"), [1])
        self.assertEqual(self.choisir([a,b,c],"Quel est le prix corrigé de F9 ?"), [2])

    def test_premiere_question_ne_confond_pas_la_valeur_et_le_dossier_voisin(self):
        x = "Pour le dossier R9, je corrige mon choix. Retenir OCRE."
        y = "Pour le dossier R10, je corrige mon choix. Retenir AMBRE."
        q = "Quel est le dernier choix du dossier R9, compte tenu de ma correction ?"
        self.assertEqual(self.choisir([x, y], q), [0])

    def test_une_question_affirmative_contenant_deja_sa_source_est_autonome(self):
        self.assertIsNone(self.choisir([], "Avec le seuil corrigé de 70, 91 dépasse-t-il le seuil ?"))
        self.assertIsNone(self.choisir([], "Pour X7, je corrige le seuil à 15. Faut-il agir à 16 ?"))

    def test_derniere_declaration_meme_sujet_et_meme_champ(self):
        debut = "Pour le ticket F7, je corrige le prix. 45 euros."
        remplacement = "Pour le ticket F7, le prix est de 72 euros."
        demande = "Quel est le prix corrigé pour F7 ?"
        self.assertEqual(self.choisir([debut, remplacement], demande), [1])
        self.assertEqual(self.choisir([debut, remplacement.replace('F7', 'F8')], demande), [0])
        self.assertEqual(self.choisir([debut, "Pour F7, le prix est-il exact ?"], demande), [0])
        with self.assertRaisesRegex(ValueError, "prix"):
            self.choisir([debut, "Pour F7, le prix reste à confirmer."], demande)

    def test_un_retrait_plus_recent_ne_ressuscite_pas_un_ancien_montant(self):
        d = "Pour le projet A7, je corrige le montant. 300 euros."
        for r in ("Je le retire.", "Retire ce montant.", "Le montant reste indéterminé.",
                  "Pour A7, montant suspendu.", "Oublie cette correction pour A7."):
            with self.subTest(r=r), self.assertRaisesRegex(ValueError, "montant"):
                self.choisir([d, r], "Quel est le montant corrigé pour A7 ?")

    def test_une_reference_dans_une_citation_ne_commande_pas_la_conversation(self):
        for t in ("Traduis « Reprends ma demande » en grec.",
                  "Corrige les fautes de « Reprends ma question avec ma correction. »",
                  "Comment emploie-t-on le mot « corrigé » dans ce passage ?"):
            with self.subTest(texte=t):
                self.assertIsNone(self.choisir(["Une question ?"], t))

    def test_une_modification_peut_s_identifier_sans_possessif(self):
        m = "Correction. Pour la fiche S2, la date est le 17 juin."
        self.assertEqual(self.choisir([m], "Quelle est la date corrigée de S2 ?"), [0])

    def test_la_question_autonome_conserve_le_contexte_ordinaire(self):
        for t in ("Donne le nouveau prix de la livraison.", "Le code corrigé suivant est-il valable ?\nprint(32)",
                  "Quel est le prix corrigé de 50 euros après une remise de 10 % ?"):
            with self.subTest(texte=t):
                self.assertIsNone(self.choisir([], t))
