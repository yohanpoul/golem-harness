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

Dans le dialogue libre, si tu envoies un autre message pendant une demande d’écriture, Golem vérifie la proposition avant d’écrire. Cette vérification peut ajouter un appel au modèle avec les nouveaux messages de la même session. Si le modèle propose un autre fichier ou un autre contenu, si la vérification échoue ou si un nouveau message arrive entre-temps, Golem suspend l’écriture. Il faudra alors la redemander. Le modèle peut mal comprendre une correction. Pour empêcher une écriture en attente, refuse-la explicitement dans l’éditeur.

Certains éditeurs répondent automatiquement selon leurs réglages. Si tu veux décider toi-même, désactive l’approbation automatique dans ton éditeur.

### Vérifier une recherche dans l’éditeur

Avec `--serve`, envoie `/actions` seul après la réponse. Repère la recherche dans la liste et remplace la référence de cet exemple par la sienne.

```text
/actions verifier 2-1c4d26fb3980 ORME "mes notes"
```

Golem indique si le motif et le dossier correspondent ensemble à ceux reçus par l’outil. Il compare le texte exact, y compris les majuscules et les espaces. Mets les valeurs contenant des espaces entre guillemets. Omettre le dossier signifie que la recherche visait toutes les racines configurées. Le chemin `.` est distinct. Une correspondance reste possible après un échec. Elle ne prouve ni la lecture du dossier ni la présence du motif.

Le bilan couvre les 20 dernières recherches vérifiables de la dernière demande terminée. Les références expirent à la fin de la demande suivante dans cette conversation ou à la déconnexion. Envoie chaque commande sur une seule ligne, sans pièce jointe. La vérification ne relit aucun fichier. Golem garde une empreinte en mémoire et ne transmet ni la commande ni son verdict au modèle. Le bilan ne reproduit pas les arguments. Les résultats ordinaires peuvent déjà les contenir. Ton éditeur peut conserver ce que tu saisis et plusieurs essais peuvent aider à deviner une valeur.

### Copier un texte exact dans un fichier

Dans le dialogue d’un éditeur relié à Golem par `--serve`, envoie les deux lignes suivantes en **un seul message**.

~~~text
/copie-exacte fiche17.txt
BLEU
~~~

La première ligne désigne le fichier. Tout ce qui suit le premier saut de ligne est le texte à écrire. Golem garde les espaces et les retours à la ligne reçus, sans ajouter de saut de ligne final. Le texte remplace tout le fichier. Utilise un chemin relatif dans le dossier de la session, sans lien symbolique. Choisis un fichier autre que `etat.json` et garde le dossier `.git` hors de la copie.

Golem demande la permission habituelle, sauf si le choix pour cet outil vaut déjà pour la session. L’éditeur reçoit le chemin et le numéro de la demande. Le serveur ne transmet ni la commande ni sa valeur au modèle et ne les ajoute pas au fil de conversation. Après l’écriture, il relit les octets du fichier. Si le résultat est incertain, il te le signale sans recommencer.

- Pour retirer la copie en attente, refuse la demande dans l’éditeur ou envoie `/annuler-copie fiche17.txt` avant que Golem engage l’écriture. Une fois la copie engagée, vérifie le fichier.
- Pour corriger le texte, renvoie la commande complète avec le même chemin. Elle remplace la copie encore en attente. L’ancien bouton ne peut plus autoriser le nouveau contenu. Les autres fichiers restent indépendants.
- Une phrase ordinaire ne modifie pas une copie explicite. Tu peux poursuivre le dialogue pendant l’attente si ton éditeur le permet. Pour annuler, utilise toujours le refus ou la commande de retrait.

La commande exige un seul bloc de texte, sans pièce jointe. Le texte doit être non vide et la commande entière doit tenir dans la limite de la session. Un remplacement trop long sur le même chemin retire la copie en attente sans écrire. Certains éditeurs traitent les commandes commençant par une barre oblique ou modifient les espaces avant l’envoi. La vérification porte sur ce que le serveur reçoit.

### Envoyer au modèle des extraits précis

Dans le salon, en ligne de commande ou dans un éditeur relié par `--serve`, envoie cette commande sur une seule ligne, sans pièce jointe.

~~~text
/extraits notes/bord.txt 2 ORME dernier +7 "Quel code suit le mot ?"
~~~

Golem cherche le dernier `ORME` de la ligne 2 et transmet jusqu’à sept caractères **après** ce mot. Dans `ORME [LUNE] puis ORME [VENT]`, le passage transmis est ` [VENT]`. Choisis la largeur avec soin. Les caractères voisins peuvent contenir des informations privées.

- Remplace `dernier` par `premier`, un numéro à partir de 1 ou `tous`. La recherche distingue les majuscules et compte les occurrences sans chevauchement.
- Utilise `-7` pour lire **avant** le mot. Chaque extrait s’arrête au bord de la ligne ou à l’occurrence voisine. Golem accepte de 1 à 40 caractères par extrait, 20 extraits et 160 caractères de voisinage au total. Si la sélection ne tient pas, Golem te propose de la réduire, sans envoyer de liste partielle.
- Mets les chemins ou les motifs contenant des espaces entre guillemets. La question finale est facultative. Sans question, Golem demande au modèle de citer les passages dans l’ordre.

Le fichier doit être un texte UTF-8 de 2 Mio au maximum dans le dossier de travail de la session. En terminal, c’est le dossier indiqué par `--dossier`. Utilise un chemin relatif sans lien symbolique ni élément caché. La lecture et la recherche doivent être autorisées.

La commande transmet au modèle la question, le motif, le numéro de ligne, le côté choisi, le nombre total d’occurrences et les extraits avec leur rang, leur colonne et une indication de coupe. Elle laisse de côté le chemin et la conversation. Une ligne vérifiée sans occurrence donne une réponse locale. Golem n’exécute aucun outil demandé dans la réponse et ne réutilise pas cet échange dans le dialogue. Ton éditeur et ton fournisseur peuvent conserver ce qu’ils reçoivent. La réponse peut citer le fichier et contenir des erreurs.

La commande nécessite une lecture isolée et un modèle qui accepte une requête séparée. Elle ne modifie pas les aperçus de la recherche ordinaire.

## Continuité

Avec `--serve`, les demandes de confirmation restent immédiates. Le texte de la réponse arrive après vérification. Si la réponse est vide ou si Golem ne peut pas vérifier le résultat annoncé, il explique le refus. Ton message reste dans le fil de la session avec cette explication. Le texte écarté ne fait pas partie du fil.

Dans une même session de l’éditeur, Golem transmet tes messages de dialogue libre au modèle dans leur ordre d’arrivée, même si une réponse se fait attendre. Par exemple, si tu retires une date puis demandes de remplir un calendrier, le modèle reçoit ta correction avec la demande, sans attendre de t’avoir répondu. Si un appel au modèle échoue, ta consigne peut rester dans le fil sans réponse. Golem ne relance pas la tâche.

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
