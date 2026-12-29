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

### Reprendre après une coupure

Si la connexion se coupe, la demande a peut-être déjà eu un effet. Golem évite de la renvoyer automatiquement. Vérifie le résultat avant toute nouvelle action.

Avec `google-abonnement`, quand la réponse arrive par fragments, Golem attend que le modèle signale la fin du texte. Sans cette indication, il écarte la réponse et les instructions qu’elle contient, même si les derniers mots semblent complets. Un compte de jetons reçu à la fin du flux ne suffit pas. Si un outil avait déjà agi sur une instruction précédente, son effet reste en place.

Dans le chat du terminal, Golem enregistre le départ possible d’un message avant l’envoi. Si cet enregistrement échoue, le message reste sur ta machine. Si le départ reste incertain, Golem suspend la même saisie et `/retry` dans ce salon, même après `/resume`. Une autre question reste possible. Si le modèle a répondu sans appeler d’outil, tu peux lui redemander une réponse avec `/retry`.

Cette protection reconnaît le texte identique. Une reformulation, un salon neuf ou une autre connexion à l’éditeur peuvent répéter une action. Avec `--serve`, la protection vaut dans la session en cours. Elle ne permet pas de savoir si le fournisseur a traité ou facturé une demande interrompue.

### Quand le modèle propose deux fois la même écriture

Dans une même demande, Golem évite de réécrire le même texte au même endroit avec son outil d’écriture. La règle vaut aussi pour les tâches qu’il délègue. Si tu refuses ce geste, il ne te redemande pas ton accord pour la même écriture dans cette demande. Un changement de contenu ou de fichier reste soumis aux autorisations habituelles.

Après une écriture confirmée, une nouvelle demande peut écrire à nouveau. Si le retour de l’outil manque, Golem arrête la tâche et suspend sa répétition exacte. Vérifie le fichier avant de poursuivre.

Ce suivi porte sur le dernier texte écrit par cet outil pour chaque chemin résolu. Une commande ou une autre personne peut avoir modifié le fichier depuis. Pour rétablir un contenu dans ce cas, vérifie le fichier et donne un nouvel ordre explicite.

### Vérifier le résultat d’un outil

Dans le chat avec interface, la coche ou la croix indique le résultat de l’appel. L’éditeur reçoit aussi cet état. Quand Golem transmet le résultat au modèle, il signale un échec avant le texte de l’outil. Un document peut citer une erreur même si sa lecture a réussi. Une commande peut afficher « fini » et signaler un échec.

Si une panne empêche la lecture d’un fichier, Golem signale l’échec au modèle sans transmettre le détail technique de cette panne. Si la réponse est écartée, vérifie le chemin et l’accès au fichier. Les autres actions ont pu aboutir, notamment une écriture juste avant la lecture.

Si une recherche rencontre un fichier ou un dossier illisible, Golem indique « Recherche incomplète » et conserve les lignes trouvées ailleurs. Même si le modèle répond que le mot est absent, il peut se trouver dans la partie inaccessible. La recherche ignore les fichiers et dossiers cachés et affiche au plus 40 lignes de résultats.

Sur une longue ligne, Golem garde jusqu’à 160 caractères autour de la première occurrence. L’aperçu de l’outil montre jusqu’à 120 caractères, adresse et avertissement compris. Un nom long peut y être abrégé. Si le motif lui-même dépasse la place disponible, tu n’en vois que le début. Consulte la ligne d’origine pour vérifier les espaces, la suite du texte ou une autre occurrence.

Dans l’éditeur, Golem joint cet aperçu à la carte de recherche. Selon ton extension, tu peux le voir directement ou ouvrir la carte pour le lire. La mention « Extrait » distingue le texte trouvé de la réponse de Golem.

Pour une écriture ordinaire, Golem contrôle le retour de l’outil, la présence du fichier à l’endroit prévu et sa taille. Deux textes différents peuvent avoir la même taille. Le modèle peut aussi annoncer une écriture sans avoir appelé l’outil. Vérifie le fichier si le contenu compte. Pour recopier un texte à l’identique depuis l’éditeur, utilise `/copie-exacte`, qui relit les octets écrits.

### Arrêter un tour dans le chat avec interface

Tape `/stop` pour interrompre la suite du tour, y compris une tâche déléguée. Un appel ou un outil déjà engagé peut encore se terminer. Vérifie son résultat avant de recommencer. Le chat reste disponible pour consulter l’état et la file. Utilise `/queue list` pour voir les messages en attente et `/queue clear` pour vider la file.

Sur macOS et Linux, Golem peut interrompre son échange avec le client persistant même si celui-ci ne répond plus. Le délai par appel est de cinq minutes par défaut, envoi et réception compris. Une réponse partielle ne prolonge pas ce délai. Après un arrêt ou une expiration, Golem attend jusqu’à 1,5 seconde que ce client quitte, puis autant après un arrêt forcé si nécessaire. Tant que le système ne confirme pas la fin du client, Golem signale le blocage à la prochaine demande qui nécessiterait de le remplacer.

La fermeture du client local ne garantit pas l’arrêt du traitement à distance. Golem suspend la répétition de la demande dont le résultat reste incertain. Un autre type de connexion, une demande isolée ou un outil peut encore retenir la file jusqu’à son retour.

`/tools disable ecrire` retire immédiatement l’outil d’écriture du chat. Un autre outil, par exemple celui qui exécute des commandes, peut aussi modifier des fichiers. Vérifie la liste avec `/tools`. Rétablis l’écriture avec `/tools enable ecrire`. Le chat mémorise ce réglage dans son dossier. Pour appliquer le changement après le tour en cours, utilise `/queue add /tools disable ecrire`. Les autres commandes locales se tapent directement.

### Retrouver la demande après une réponse écartée

Dans le chat du terminal, tu vois l’avancement pendant la réception. Le texte arrive après vérification. Si la réponse est vide ou si Golem ne peut pas vérifier son résultat, il explique le refus. Ton message reste disponible avec cet avis, y compris si tu reprends le salon. Une réponse écartée ne prend pas la place de la dernière réponse valide pour `/copy`. Une relance autorisée reprend la demande une seule fois.

### Reprendre une correction dans le salon

Dans le chat avec interface, `/compress 0` réduit le contexte ordinaire. Les messages restent dans le salon. Si tu fais référence à une correction, Golem peut retrouver tes mots, même après avoir rouvert le salon. Précise le sujet et ce qui a changé. Par exemple, après « Pour le dossier B4, je corrige le prix. 27 euros. », demande « Quel est le prix corrigé pour B4 ? ». Pour reprendre aussi la question précédente, indique « Reprends ma question sur B4 avec ma dernière correction. »

Golem reconnaît certaines formulations françaises et certains repères, comme un numéro de lot, un nom de dossier ou un fichier. Il peut te demander de préciser le sujet, la question ou la valeur. Il peut aussi mal rattacher une phrase à la précédente. Pour une action importante, redonne la consigne complète. Une annulation avec `/undo` retire l’échange de la conversation. Elle ne défait aucune action déjà exécutée.

Les messages retrouvés peuvent partir au modèle. Une nouvelle conversation avec `/new` permet de changer de sujet sans reprendre ces échanges. Une demande abrégée de répétition peut être suspendue quand Golem la rattache à un départ incertain.

### Revenir dans un éditeur après une déconnexion

Avec `--serve`, ouvre une nouvelle conversation et redonne les corrections importantes. Le dossier peut conserver des données de travail. Golem ne recharge pas le dialogue précédent, même si l’éditeur l’affiche encore. Les autorisations données pour une conversation prennent fin avec elle. Avant de redemander une action interrompue, vérifie si elle a déjà eu lieu.

Si tu relies ton propre client, utilise l’identifiant renvoyé par `session/new` sur la connexion en cours. Golem annonce `loadSession: false`. Un ancien identifiant ne permet pas de reprendre un échange.

### Confirmer une action dans un éditeur

Avec `--serve`, Golem demande au client de confirmer une écriture, une commande ou une tâche déléguée. Vérifie la cible et l’action proposées. Tu peux accepter ou refuser une fois, ou appliquer ton choix à toutes les utilisations de cet outil dans cette session. Une lecture déjà autorisée peut continuer pendant l’attente.

Après une écriture réussie dans le dossier de la session, Golem joint au résultat de l’outil le chemin complet du fichier, même si tu avais déjà donné ton accord pour toute la session. Selon ton éditeur, tu peux le retrouver dans les détails de l’appel. Ce chemin indique où l’outil est intervenu. Le contenu a pu changer depuis.

Pour vérifier la dernière demande terminée, envoie `/actions` seule dans l’éditeur. Golem affiche les résultats des outils et les chemins relatifs des écritures signalées. « Contenu vérifié » indique que la copie exacte a été relue et correspondait au texte reçu à ce moment-là. Pour une écriture ordinaire, le bilan indique « Contenu non relu ». Les demandes en cours sont exclues. Une annulation peut arriver après une écriture. Si un résultat manque, vérifie le fichier avant de recommencer.

Golem garde ce bilan en mémoire pour cette conversation, jusqu’à la fin de la demande suivante ou à la déconnexion. Il signale les listes incomplètes et conserve les 20 derniers résultats au maximum. Consulter le bilan ne relance rien, ne lit aucun fichier et n’ajoute rien au dialogue du modèle. L’éditeur peut conserver ce qu’il affiche. Si ton éditeur intercepte les commandes ou ajoute des pièces jointes, consulte les détails des outils dans l’éditeur.

Autoriser une délégation permet de confier la tâche. Si celle-ci doit écrire un fichier, l’éditeur te demande encore de confirmer l’écriture, sauf si tu as déjà choisi pour cet outil dans la session. Une tâche déléguée peut utiliser les outils de lecture et d’écriture qui restent disponibles et autorisés. Elle reçoit sa propre consigne et le contexte joint à cette consigne. Elle peut donc nécessiter plusieurs appels au modèle.

Après deux minutes sans réponse, la même question reste ouverte. Tu peux encore accepter ou refuser tant que le client reste connecté. Annuler la demande en cours ou fermer la connexion interrompt les confirmations en attente. Golem ne mémorise aucune décision pour la prochaine connexion.

Si tu annules dans l’éditeur, Golem contrôle encore ton arrêt avant de commencer à créer le dossier ou à écrire le fichier. Une écriture déjà engagée peut se terminer, y compris dans une tâche déléguée ou avec la commande de copie exacte. Golem en avertit l’éditeur. **Vérifie le fichier**, même si l’éditeur affiche seulement « annulé ».

Après une telle interruption ou une copie dont le résultat reste incertain, Golem suspend le renvoi de la même demande dans cette conversation. Tu peux toujours poser une autre question. Une reformulation ou une nouvelle conversation peut répéter l’action. Cette protection concerne l’outil d’écriture de Golem. Une commande lancée dans le terminal peut aussi modifier des fichiers.

Dans le dialogue libre, si tu envoies un autre message pendant une demande d’écriture, Golem vérifie la proposition avant d’écrire. Cette vérification peut ajouter un appel au modèle avec les nouveaux messages de la même session. Si le modèle propose un autre fichier ou un autre contenu, si la vérification échoue ou si un nouveau message arrive entre-temps, Golem suspend l’écriture. Il faudra alors la redemander. Le modèle peut mal comprendre une correction. Pour empêcher une écriture en attente, refuse-la explicitement dans l’éditeur.

Certains éditeurs répondent automatiquement selon leurs réglages. Si tu veux décider toi-même, désactive l’approbation automatique dans ton éditeur.

### Copier un texte exact dans un fichier

Dans le dialogue d’un éditeur relié à Golem par `--serve`, envoie les deux lignes suivantes en **un seul message**.

~~~text
/copie-exacte fiche17.txt
BLEU
~~~

La première ligne désigne le fichier. Tout ce qui suit le premier saut de ligne est le texte à écrire. Golem garde les espaces et les retours à la ligne reçus, sans ajouter de saut de ligne final. Le texte remplace tout le fichier. Utilise un chemin relatif dans le dossier de la session, sans lien symbolique. Choisis un fichier autre que `etat.json` et garde le dossier `.git` hors de la copie.

Golem demande la permission habituelle, sauf si le choix pour cet outil vaut déjà pour la session. L’éditeur reçoit le chemin et le numéro de la demande. La question indique la taille du texte reçu en octets, le nombre de sauts de ligne et la fin du texte. Si tu as saisi un espace final et que la question indique « sans espace final », refuse l’écriture. L’éditeur a pu modifier la saisie.

Le serveur ne transmet ni la commande ni sa valeur au modèle et ne les ajoute pas au fil de conversation. Après l’écriture, il compare le fichier au texte reçu et rappelle les mêmes indications. Si le résultat est incertain, il te le signale sans recommencer.

- Pour retirer la copie en attente, refuse la demande dans l’éditeur ou envoie `/annuler-copie fiche17.txt` avant que Golem engage l’écriture. Une fois la copie engagée, vérifie le fichier.
- Pour corriger le texte, renvoie la commande complète avec le même chemin. Elle remplace la copie encore en attente. L’ancien bouton ne peut plus autoriser le nouveau contenu. Les autres fichiers restent indépendants.
- Une phrase ordinaire ne modifie pas une copie explicite. Tu peux poursuivre le dialogue pendant l’attente si ton éditeur le permet. Pour annuler, utilise toujours le refus ou la commande de retrait.

La commande exige un seul bloc de texte. Un éditeur peut joindre du contexte au premier message. Si Golem signale plusieurs blocs, il a refusé la commande. Refuse toute ancienne copie que tu souhaites annuler, puis renvoie la commande seule. Si ton éditeur ne te laisse répondre que par un chiffre, choisis le refus avant de corriger le texte.

Une commande seule qui désigne le même fichier mais qui arrive sans texte ou dépasse la limite de la session retire la copie en attente sans écrire. Certains éditeurs interceptent les commandes commençant par une barre oblique, ajoutent des retraits ou enlèvent les espaces finaux. Golem peut vérifier uniquement le texte qui lui parvient.

## Continuité

Avec `--serve`, les demandes de confirmation restent immédiates. Le texte de la réponse arrive après vérification. Si la réponse est vide ou si Golem ne peut pas vérifier le résultat annoncé, il explique le refus. Ton message reste dans le fil de la session avec cette explication. Le texte écarté ne fait pas partie du fil.

Dans une même session de l’éditeur, Golem transmet tes messages de dialogue libre au modèle dans leur ordre d’arrivée, même si une réponse se fait attendre. Par exemple, si tu retires une date puis demandes de remplir un calendrier, le modèle reçoit ta correction avec la demande, sans attendre de t’avoir répondu. Si un appel au modèle échoue, ta consigne peut rester dans le fil sans réponse. Golem ne relance pas la tâche.

Les échanges peuvent rester disponibles au-delà de douze réponses. Cet historique reste en mémoire pendant la session. Une nouvelle session repart sans lui, même dans le même dossier.

Les appels au modèle peuvent donc inclure davantage de texte. Si le dialogue dépasse la place disponible, Golem garde les échanges complets les plus récents et signale que l’historique est incomplet. Rappelle alors les décisions utiles avant une action. Le dialogue ne donne aucun droit supplémentaire sur tes fichiers.

Si une demande est trop longue même sans le dialogue précédent, renvoie en quelques mots la correction importante. Golem garde les échanges acceptés. Quand il les présente de nouveau au modèle, il lui indique où manque la demande refusée. Le même avertissement vaut quand un compteur local empêche le premier envoi. Le modèle peut encore reprendre un ancien choix par erreur. Pour fixer toi-même la valeur et le fichier, utilise `/copie-exacte`.

Si une écriture attend ton accord et qu’un autre message est refusé avant son premier envoi, Golem suspend cette écriture au lieu de renvoyer le message refusé pour vérification. Cela ne rappelle pas un envoi déjà parti.

Si Golem doit écarter une consigne encore sans réponse pour faire de la place, il suspend toute écriture proposée dans cette demande et te demande quel contenu écrire. Tu peux toujours lire un fichier.

Un refus ne relance pas ta demande. Si un outil est déjà intervenu, vérifie le résultat avant de réessayer. Si le contexte dépasse la limite de la session, Golem te prévient avant d’envoyer la suite au modèle.

### Quelle place reste-t-il pour la réponse ?

Dans le chat avec interface, `/usage` affiche les statistiques du salon actif. Les caractères de la demande comptent aussi quand le départ est refusé. Un tour clos peut avoir demandé plusieurs appels, par exemple pour lire un fichier puis interpréter son contenu. La commande détaille chaque tentative du dernier tour clos. Ouvrir un nouveau salon ou créer une branche remet ses compteurs à zéro. Reprendre un salon restaure son bilan enregistré. Si un ancien fichier ne contient aucun bilan fiable, le décompte reprend à la réouverture.

Le rapport en mode texte indique aussi les appels. Pour chaque API, Golem sépare l’estimation locale éventuelle et le plafond demandé des jetons déclarés après l’appel. Le cache fait partie de l’entrée. Pour l’abonnement Google, la sortie compte les réponses proposées et le total peut aussi inclure la réflexion et les outils. Les relevés successifs du même appel ne s’ajoutent pas. Une absence de bilan ou un bilan partiel laisse une incertitude sur la consommation. Golem ne demande aucune option supplémentaire au service. Ces chiffres ne donnent ni le prix facturé ni la place du prochain appel.

Dans le chat, `/context` indique la taille des textes locaux. La jauge se rapporte à `--seuil-debordement`, fixé par défaut à 20 000 caractères. Une correction rappelée ou le résultat d’un outil peut encore modifier l’envoi. Sur une API, `--max-tokens` demande un plafond pour la réponse. La capacité effective du modèle reste inconnue.

Si tu connais la limite de ton modèle et disposes de son fichier de découpage `tokenizer.json`, tu peux ajouter un contrôle local. Seule cette option demande le module Python `tokenizers`, installable avec `python3 -m pip install tokenizers`. Golem ouvre le fichier indiqué sur ta machine. Utilise un fichier de confiance adapté au modèle choisi.

Dans cet exemple, remplace le fournisseur, le modèle, le chemin du fichier et les nombres par tes réglages.

```sh
python3 golem.py --chat --fournisseur openrouter --modele-nom "mon-modele" \
  --compteur-local "mon dossier/tokenizer.json" --fenetre-locale 8192 --max-tokens 512
```

Il reste ici 7 680 jetons pour l’entrée. Golem contrôle chaque envoi, y compris après un outil. Si tu omets `--max-tokens`, la réserve vaut 8 000. Choisis une limite totale supérieure à cette réserve. Donne les deux options locales à chaque lancement, y compris avec une tâche unique ou `--serve`. Pour changer de modèle avec le compteur actif, relance Golem avec le fichier correspondant. Dans le chat avec interface, `/context` et `/status` rappellent le réglage.

La mesure est une estimation. Pour une API, Golem compte le texte JSON complet à envoyer, avec sa mise en forme et ses options, sans les en-têtes. Pour un programme local, il compte les textes échangés dans le processus en cours et la prochaine demande. Il désactive la coupe et le remplissage du fichier et n’ajoute aucun jeton spécial. Un fournisseur peut ajouter des instructions, transformer le texte ou employer un autre découpage. Garde une marge si tu ignores ces détails.

Pour intégrer un compteur local en Python, passe `fenetre=Fenetre(limite, compter)` à `ModeleAPI` ou `ModeleCLI` en important `Fenetre` depuis `capacite`. Fournis aussi `max_tokens` dans la même unité. Le compteur reçoit une copie du corps HTTP final sans les en-têtes et renvoie la taille de l’entrée seule. Pour un programme local, il reçoit les textes du processus courant séparés par deux sauts de ligne, réponses précédentes comprises. Un appel isolé reçoit seulement son propre texte. Le programme peut avoir un état interne invisible et reste libre de la longueur de sa réponse.

Golem vérifie avant chaque envoi que l’entrée et la réponse réservée tiennent ensemble. L’égalité est acceptée. Une mesure impossible suspend l’envoi. Le compteur est propre au modèle choisi et doit rester local, car il voit les textes de la conversation. Sans compteur, seule la limite en caractères protège l’entrée.

Les données locales incluent les paramètres, la mémoire et le journal. Garde-les hors du dépôt. Pour mettre à jour une installation suivie par Git, utilise `python3 golem.py --update`. Conserve tes sauvegardes.

## État et tests

La [page d'avancement](avancement.html) distingue les fonctions disponibles des essais en cours. La réduction automatique de l'historique reste désactivée par défaut. Un seuil en caractères sert au suivi interne et ne mesure pas la capacité réelle du modèle.

```sh
python3 -B -m unittest discover -p 'test_*.py' < /dev/null
```
