# Golem | Agent autonome

Golem exécute une tâche avec le modèle que tu choisis. Il peut consulter des fichiers, écrire, chercher et faire appel à des outils selon les permissions de la session.

## Essayer hors ligne

Avec Python 3, depuis le dossier du dépôt, lance la démonstration.

```sh
python3 golem.py --demo
```

Le modèle simulé écrit un fichier dans un dossier temporaire puis vérifie la fin de la tâche. Aucune clé n'est requise.

## Installer et choisir un modèle

```sh
python3 golem.py --install
python3 golem.py --fournisseurs
python3 golem.py --help
```

La commande d'installation initialise le dossier privé `data/`. Une seconde installation conserve les fichiers existants. Pour discuter, utilise `--chat` avec `--fournisseur` et `--modele-nom`. Le fournisseur doit être configuré sur ta machine. Les messages et les résultats des outils envoyés au modèle peuvent quitter la machine. Vérifie les tarifs du fournisseur et le dossier accessible avant une tâche réelle.

Pour une tâche unique, passe la demande entre guillemets. Pour un client compatible, utilise `--serve`. L'option `--dossier` choisit l'espace de travail. Utilise un dossier d'essai sans données sensibles. Les permissions ne garantissent pas l'isolation du système de fichiers.

### Confirmer une action dans un éditeur

Avec `--serve`, Golem demande au client de confirmer une écriture, une commande ou une tâche déléguée. Vérifie la cible et l’action proposées. Tu peux accepter ou refuser une fois, ou appliquer ton choix à toutes les utilisations de cet outil dans cette session. Une lecture déjà autorisée peut continuer pendant l’attente.

Après deux minutes sans réponse, la même question reste ouverte. Tu peux encore accepter ou refuser tant que le client reste connecté. Annuler la demande en cours ou fermer la connexion interrompt les confirmations en attente. Golem ne mémorise aucune décision pour la prochaine connexion.

Si tu envoies un autre message pendant une demande d’écriture, Golem vérifie la proposition avant d’écrire. Cette vérification peut ajouter un appel au modèle avec les nouveaux messages de la même session. Si le modèle propose un autre fichier ou un autre contenu, si la vérification échoue ou si un nouveau message arrive entre-temps, Golem suspend l’écriture. Il faudra alors la redemander. Le modèle peut mal comprendre une correction. Pour empêcher une écriture en attente, refuse-la explicitement dans l’éditeur.

Certains éditeurs répondent automatiquement selon leurs réglages. Si tu veux décider toi-même, désactive l’approbation automatique dans ton éditeur.

## Continuité

Avec `--serve`, les demandes de confirmation restent immédiates. Le texte de la réponse arrive après vérification. Si la réponse est vide ou si Golem ne peut pas vérifier le résultat annoncé, il explique le refus. Ton message reste dans le fil de la session avec cette explication. Le texte écarté ne fait pas partie du fil.

Dans une même session de l’éditeur, Golem transmet tes messages au modèle dans leur ordre d’arrivée, même si une réponse se fait attendre. Par exemple, si tu retires une date puis demandes de remplir un calendrier, le modèle reçoit ta correction avec la demande, sans attendre de t’avoir répondu. Si un appel au modèle échoue, ta consigne peut rester dans le fil sans réponse. Golem ne relance pas la tâche.

Les échanges peuvent rester disponibles au-delà de douze réponses. Cet historique reste en mémoire pendant la session. Une nouvelle session repart sans lui, même dans le même dossier.

Les appels au modèle peuvent donc inclure davantage de texte. Si le dialogue dépasse la place disponible, Golem garde les échanges complets les plus récents et signale que l’historique est incomplet. Rappelle alors les décisions utiles avant une action. Le dialogue ne donne aucun droit supplémentaire sur tes fichiers.

Si Golem doit écarter une consigne encore sans réponse pour faire de la place, il suspend toute écriture proposée dans cette demande et te demande quel contenu écrire. Tu peux toujours lire un fichier.

Un refus ne relance pas ta demande. Si un outil est déjà intervenu, vérifie le résultat avant de réessayer. Si le contexte dépasse la limite de la session, Golem te prévient avant d’envoyer la suite au modèle.

Les données locales incluent les paramètres, la mémoire et le journal. Garde-les hors du dépôt. Pour mettre à jour une installation suivie par Git, utilise `python3 golem.py --update`. Conserve tes sauvegardes.

## État et tests

La [page d'avancement](avancement.html) distingue les fonctions disponibles des essais en cours. La réduction automatique de l'historique reste désactivée par défaut. Un seuil en caractères sert au suivi interne et ne mesure pas la capacité réelle du modèle.

```sh
python3 -B -m unittest discover -p 'test_*.py' < /dev/null
```
