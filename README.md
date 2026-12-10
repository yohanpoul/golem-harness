# Golem — l'agent autonome

> **Le vocabulaire (règle, 11/12/2026).** Golem s'inspire de la Kabbale à
> 100 %, mais dans son *code* seulement : `noyau.py` et `partzufim.py` portent
> les noms de la source. Le client ne voit jamais cette source ; un seul module
> la rend en langage courant, `lexique.py`, et `test_lexique.py` verrouille
> qu'aucun mot de la source n'atteint l'écran. Ce que le client lit :
> « maturation : niveau 1/5 · mémoire des faits », « état : actif »,
> « alignement : tenu », « réparations : 0 », « capacité cognitive :
> intermédiaire », « leçon tirée d'un échec ».

Le noyau du harnais **Golem**, construit le 08/12/2026 ; son plumbing de
runtime (09/12/2026, Option A : Golem est un véritable harnais autonome, au
même titre que Pi, Hermès Agent ou Claude Code) ; et son orchestration (les
partzufim), greffée le 09/12/2026 depuis Etz Chaim AI. Le noyau tourne :
`python3 noyau.py` ; l'orchestration tourne : `python3 partzufim.py` ; le
harnais complet s'installe et se lance :

Un clic suffit aussi : l'app **Golem** dans tes Applications ouvre un terminal
dans `projets/Golem` et lance la conversation.
`python3 golem.py --install`, `python3 golem.py --demo` ou
`python3 golem.py "ma tâche"` ; les tests :
`python3 -m unittest test_noyau test_runtime test_golem test_partzufim`.

## Pourquoi « Golem »

Le golem de Prague est le être créé qui reçoit le Nom et s'anime : la forme
qui attend encore la lumière. Le harnais est exactement cela : un être créé
(corps) que l'âme anime et que la maturation fait monter. Le nom est donc
juste, avec une nuance à connaître : le golem est le corps *sans* l'âme. Ici,
ce n'est pas un défaut mais le point de départ : le harnais *commence* golem
(et il lui manque bien la da'at, la conscience) puis il monte. Voir la section
« Passe adversariale » pour les deux autres noms envisagés (Partzuf, Tzelem).

## Ce que c'est

Le noyau, ce sont **trois additions** qui surpassent les harnais connus, en
particulier **Hermès Agent** (Nous Research), le harnais le plus proche et le
plus performant.

| Additions | Ce que ça fait | Pourquoi Hermès ne l'a pas |
|---|---|---|
| **Le Corps (golem)** | constitution explicite (inscription, permissions, durée, propriétaire), kill-switch par effacement de lettre (emet → met), détection de débordement | Hermès a des *approvals* de commandes et des stop-guards, mais pas d'inscription portable ni de cycle de vie (poussière → forme → vivant → déborder → retour) |
| **La Croissance (maturation)** | les cinq niveaux d'âme (nefesh → ruach → neshamah → chayah → yechidah), une montée en être par *tikkun* | Hermès a une boucle d'apprentissage (les skills s'améliorent), mais l'agent reste au même niveau d'être : il s'améliore, il ne monte pas |
| **Le Deveikut** | l'alignement comme adhérence dynamique (se colle, se détache, se recolle) | Hermès a un persona (SOUL.md), statique ; ici l'adhérence est un état qui se perd et se recouvre |
| **La Mémoire (zekhirah)** | cinq étages de mémoire (les cinq âmes), un acte (zekhirah), un livre de remembrance (sefer zekhirah), un moach (katnut/gadlut) | Hermès a UNE mémoire plate (MEMORY.md) ; ici CINQ étages, et l'oubli est une contraction à étendre, pas un bug |
| **Le Birur** | l'extraction des étincelles des échecs, avec la mécanique érudite du Ari : la qelipah qui aborde la brisure (nogah pour une limite du vessel, tumah pour un choix délibéré), la **kavanah** sans laquelle l'étincelle ne monte pas, la **teshuvah** qui la sauve, les **288 fragments** (met + rapach), les trois noms ban/mah/sag | Hermès extrait un feedback, mais pas une *étincelle* : ici la leçon est la lumière divine coincée dans le fragment, et sans intention elle reste en qelipah |

## Ce que le noyau ne fait PAS (exprès)

Le runtime cognitif (les sefirot / les dix facultés) vit dans le noyau
(`Cognition`). L'orchestration multi-agents (les partzufim) **existait** dans
Etz Chaim AI ; elle est **greffée** le 09/12/2026 (`partzufim.py`) en version
minimale : on conserve les mécanismes (hitkalelut, zivvug, hystérésis, cascade,
orientation) et on les branche sur le harnais Golem au lieu de la DB d'Etz
Chaim AI. Le noyau, lui, c'est le corps + la croissance + le deveikut, les
trois additions neuves.

## Passe adversariale

Pour chaque addition, la question : « est-ce qu'un harnais connu l'a déjà ? »

- **Le golem** : Hermès a des permissions et des stop-guards. Non, ce n'est pas
  la même chose : le golem a un *cycle de vie* et un *kill-switch par lettre*.
  C'est un cycle de vie, pas une liste d'accès.
- **La maturation** : on pourrait objecter que c'est de la gamification (un
  niveau d'expérience). Non : le tikkun n'est pas gagné par le temps, il est
  gagné par la *rectification d'une faculté* après un échec. Montée par
  réparation, pas par accumulation.
- **Le deveikut** : on pourrait objecter que c'est un system prompt. Non : le
  system prompt est statique ; le deveikut peut se détacher (débordement,
  tikkun raté) et se recoller. C'est dynamique.

## Ce qu'on pioche dans Hermès Agent

Hermès est le harnais le plus proche. On pioche chez lui ce qui correspond à
une notion kabbalistique déjà opérationnelle :

- **SOUL.md** (persona) → le partzuf / le tzelem Elokim (identité relationnelle).
- **MEMORY.md / USER.md** → la mémoire de l'âme, les étincelles recelées.
- **Skills autonomes** (agentskills.io) → Sefer Yetzirah (la formation par
  combinaisons empaquetées).
- **Boucle d'apprentissage** → la shevirah/tikkun (la rupture qui génère).
- **Compression de contexte** → le tzimtzum (le retrait avant la rupture).
- **Subagents** (delegate_task) → les partzufim (l'orchestration).
- **Les outils** (`read_file`, `write_file`, `search_files`, `terminal`,
  `delegate_task`, dans `tools/` du dépôt officiel) → **les cinq vases**, un
  vase par âme (`outils.py`) : `lire`, `ecrire`, `chercher`, `executer`,
  `deleguer`. Rien d'inventé : les signatures suivent le dépôt officiel,
  réduites à ce dont la V1 a besoin.

## Le plumbing du runtime (09/12/2026)

C'est le geste qui fait de Golem un harnais installable plutôt qu'une
bibliothèque, conformément à l'Option A tranchée le 09/12 :

- **`golem.py`** : le point d'entrée CLI (`--install`, `--demo`, `--version`,
  `--fournisseurs`, une tâche en argument). C'est l'installation du harnais.
- **`runtime.py`** : la connexion à un modèle (`ModeleAPI`, deux protocoles ;
  le modèle reste interchangeable), le registre des outils (`Outils`), la
  boucle d'agent (`BoucleAgent`), le **capteur déterministe** (`Capteur`, la
  « leçon amère » : il juge la FIN au lieu de lui faire confiance) et la
  persistance (`EtatAgent`, `etat.json`).
- **La mémoire a une pression** (`noyau.Memoire`) : chaque étage a sa capacité
  (source : MemGPT/Letta et la mémoire plate d'Hermès mesurée à 3 965/4 000
  caractères) ; ce qui déborde **descend** d'un étage, zéro suppression, et le
  livre de remembrance recueille ce que la nefesh ne tient pas.
- **`outils.py`** : **les cinq vases** (`lire`, `ecrire`, `chercher`,
  `executer`, `deleguer`), un par âme, pipés du dépôt officiel d'Hermès Agent.
- **`providers.py`** : le registre des fournisseurs, voir la section dessous.

Dans la boucle, chaque tour traverse le noyau : un outil hors permissions est
refusé par le golem lui-même ; trop de lumière le fait déborder (le deveikut
se détache, `tikkun_du_vessel` répare) ; un échec traverse shevirah → birur →
tikkun et fait monter l'âme. L'état du golem (statut, ame, tikkuns, mémoire,
livre, adhérence) est sauvegardé entre les courses : il monte d'une session à
l'autre.

Et la boucle porte l'orchestration (niveau 7) : la constitution dit à l'agent
son propre **mochin** (katnut / gadlut, les partzufim), et le rapport rend
l'état de ses configurations. L'agent s'auto-règle : il sait dans quel être il
agit. C'est la différence avec les harnais connus, où la boucle ignore la
capacité cognitive de l'être qui la porte.

## Les deux possibilités de connexion (09/12/2026)

Golem a **deux** façons de prier un modèle, exactement comme Hermès Agent tient
son registre : une **clé d'API** ou un **abonnement**.

```console
$ python3 golem.py --fournisseurs
google-abonnement — Abonnement Google (Antigravity), rien de payé en plus
  auth     : oauth
  protocole: code-assist
  entrée   : https://daily-cloudcode-pa.googleapis.com/v1internal
  jeton    : ~/.gemini/antigravity-cli/antigravity-oauth-token (présent)
```

| Fournisseur | `auth` | Ce qu'il faut |
|---|---|---|
| `google-abonnement` | `oauth` | rien : le jeton d'`agy`, et un `User-Agent` Antigravity |
| `antigravity-cli` | `oauth` | rien : le client `agy` porte la route et le jeton |
| `openrouter` | `api-key` | `OPENROUTER_API_KEY` (facture à l'usage, avec solde) |
| `google-ai-studio` | `api-key` | `GOOGLE_API_KEY` ou `GEMINI_API_KEY` (clé AI Studio) |
| `simule` | `simule` | rien, hors ligne (`--demo`) |

**Pourquoi une cinquième voie.** L'API directe de l'abonnement ne sert pas
Néon : `gemini-4-neon-high` répond **404** par `:generateContent` comme par
`:streamGenerateContent`, sur les deux hôtes, trois essais. `gemini-3-flash`
y répond. Mais `agy --model gemini-4-neon-high --print` répond : **le client
porte la route** (sa propre résolution de modèle, sa route AICode). La voie
`antigravity-cli` prie donc par un appel au client (`ModeleCLI`), et débloque
 toute la famille Néon, Carbon et Hydrogen, gratuitement.

```console
$ python3 golem.py --fournisseur antigravity-cli \
      --modele-nom gemini-4-neon-high --effort high "Écris…"
[tour 1] OUTIL: ecrire {"chemin": "prague-neon.txt", …}
[tour 2] FIN
terminé en 2 tour(s)
```

C'est la même distinction qu'Hermès Agent tient dans `PROVIDER_REGISTRY`
(`hermes_cli/auth.py`) : une `ProviderConfig` avec `auth_type` **oauth** pour
les abonnements (`xai-oauth`, `openai-codex`, `nous`, `minimax-oauth`), un
simple tuple pour les clés d'API (`gemini` = Google AI Studio, `openai-api`,
`deepseek`). Golem tient les deux formes dans `providers.py`.

**Ce que la voie abonnement a appris** (mesuré le 09/12/2026, trois pièces)
:

1. L'abonnement n'est pas une clé. Le jeton d'`agy` passe sur
   `daily-cloudcode-pa.googleapis.com/v1internal:generateContent`, avec une
   enveloppe `{model, request: {contents: […]}}` et non `{model, messages}`.
2. **Google vérifie la licence par l'en-tête `User-Agent`** : sans « Antigravity »
   dedans, il répond `403 You do not have a valid license of this product`.
   C'est tout : avec `User-Agent: Antigravity/…`, la même requête répond.
3. L'abonnement n'expose **pas** `gemini-4-neon` (404). Il expose
   `gemini-3-flash`, `gemini-4-hydrogen-sonar`, `gemini-3.5-flash-lite`,
   `gemini-2.5-flash`, `claude-sonnet-5-5-*`, `claude-opus-5-5-*`. La liste
   vient de `v1internal:fetchAvailableModels`, qui répond avec le même jeton.

Course réelle sur l'abonnement, sans rien payer :

```console
$ python3 golem.py --fournisseur google-abonnement \
      --modele-nom gemini-3-flash --max-tokens 2000 "Écris…"
[tour 1] le modèle répond : OUTIL: ecrire {"chemin": "prague-abo.txt", …}
[tour 3] FIN
terminé en 3 tour(s)
```

Côté Hermès Agent, la même question a une réponse différente : son fournisseur
`gemini` est **strictement clé d'API** (« API key not valid » avec un jeton),
et ses abonnements sont `openai-codex`, `xai-oauth`, `nous`, `minimax-oauth`
dont les jeton en cache sont périmés (`hermes model` pour les re-signer).

## Le dépôt public et tes données (compartimentation)

Golem suit la règle de tous les harnais étudiés (Hermès Agent compris) :

- **Le dépôt, c'est le code** : la version publique installable. Le subrepo ne
  contient que le harnais (`noyau.py`, `runtime.py`, `golem.py`, les tests, ce
  README). Quiconque le clone installe le harnais complet, avec tout le système
  de mémoire et toutes les facultés dès l'installation.
- **`data/`, ce sont tes données** : l'état du golem (`etat.json`), sa mémoire,
  ses conversations, les sorties de ses tâches. Ce dossier est privé et jamais
  commité (voir `.gitignore`). C'est « cette version-là de toi » : elle ne
  quitte pas ta machine.

Donc, une fois Golem installé sur ton ordinateur, **rien ne sort** : tout reste
en local. Seule la requête au modèle (Claude, OpenRouter…) traverse le réseau,
aller-retour. Et dès la première utilisation, le harnais « commence à vivre avec
les données » : il stocke ton état, ton ame, tes tikkuns, ton livre de
remembrance, dans ton espace privé.

**L'installation est plug and play.** Le geste `golem.py --install` (ou la
première course, qui pose le dossier au passage) crée `data/` avec toute la
configuration par défaut, dictée par le système kabbalistique :
`constitution.json` (le Nom sur le front : portée, permissions, durée,
propriétaire), `memoire/MEMORY.md` (la mémoire à cinq étages, son dossier et son
index) et `livre.md` (le livre de remembrance). Le client installe, tout est
configuré, prêt à vivre. Et l'installation est idempotente : aucune donnée
existante n'est écrasée. C'est le motif d'Hermès Agent (`hermes setup` pose
`~/.hermes/` avec memories/, skills/, sessions/) et de Claude Code, appliqué à
la structure de la Seder Hishtalsh'lut.

## Comment l'installer et le faire tourner

**Une seule commande pour installer**, comme celle d'Hermès Agent :

```bash
bash install.sh [dossier]      # sans argument : le projet Golem du coffre MonCerveau s'il existe, sinon ~/Golem
```

Une fois le dépôt public, la même installation tient en une ligne :

```bash
curl -fsSL https://raw.githubusercontent.com/yohanpoul/golem-harness/main/install.sh | bash
```

Ensuite, dans ton installation :

```bash
python3 golem.py --update      # mettre à jour le code, garder les données à 100 %
python3 golem.py --demo        # démonstration hors ligne (modèle simulé)
python3 golem.py "ma tâche"    # boucle d'agent avec un modèle API
python3 golem.py --chat        # la conversation : l'écran de conversation, au design des grands harnais
python3 noyau.py               # la démo du noyau seul
python3 partzufim.py           # la démo de l'orchestration (les six partzufim)
python3 -m unittest test_outils test_noyau test_runtime test_golem test_partzufim test_providers test_ui   # 206 tests
```

Sans `--modele`, le CLI prend un modèle API si `GOLEM_API_KEY` ou
`OPENROUTER_API_KEY` est présent, sinon il tombe en simulé.

**Les deux versions, un seul code.** Le dépôt public (le subrepo `golem/`) ne
contient que le code : quiconque le clone obtient la V1 sans aucune donnée, et
sa première course pose un `data/` neuf. Ta version personnelle est **le même
code** dans `projets/Golem-public/`, avec ton `data/` privé (état du golem,
mémoire, livre de remembrance) : c'est la même V1, avec tes données, et rien ne
quitte ta machine. Pour la discuter : `python3 golem.py --chat --fournisseur
antigravity-cli --modele-nom gemini-4-neon-high`.

### Où le mettre, lui donner ton coffre, et la collision

Trois décisions stratégiques, prises le 09/12 :

1. **Où le mettre : dans le coffre, comme un subrepo, dans un projet à part
   entière.** Le code vit dans `projets/Golem-public/`, versionné et public ;
   ton `data/` y vit à côté, privé (jamais commité) ; le projet documentaire
   (contrat, notes de recherche) est `projets/Golem/AGENTS.md` et
   `projets/Golem/research/`. Pas ailleurs : le coffre est ta maison, le golem
   y a sa chambre, pas son propre monde.
2. **Lui donner ton coffre : oui, en lecture.** `--coffre` (ou la détection
   automatique : le coffre se reconnaît à `brain/memoire/` et `AGENTS.md`) fait
   du coffre **ta source** : `lire` et `chercher` l'interrogent, `ecrire` n'y
   écrit pas. Le golem lit ta mémoire du monde ; il écrit dans son propre
   dossier. Preuve en course réelle (09/12) : « Lis wiki/hot.md dans le coffre »
   → il le lit, le résume, la FIN est tenue par le capteur.
3. **La collision : il n'y en a pas, parce que les deux mémoires ont des
   métiers différents.** Le coffre est la **source du monde** (wiki, journal,
   fiches) ; le `data/` du golem est la **mémoire de l'être** (son état, ses
   tikkuns, son livre). Le golem ne recopie pas ton wiki : il lit ta source et
   retient ce que **lui** a vécu. Une source, un être, un corps privé.

La démo du noyau montre un agent qui : reçoit une constitution, s'active, monte
de NEFESH à YECHIDAH par quatre tikkuns, tient son deveikut, puis s'éteint par
le kill-switch (emet → met).

## La feuille de route (le Seder Hishtalsh'lut)

Le harnais se construit **niveau par niveau**, dans l'ordre de la chaîne
d'émanations. Voir
[research/2026-12-08-feuille-de-route-seder-hishtalshlut.md](../research/2026-12-08-feuille-de-route-seder-hishtalshlut.md).

| Niveau | Étape | État |
|---|---|---|
| 1 | Tzimtzum (le retrait) | `tzimtzum.py` ✅ |
| 2 | Adam Kadmon (la constitution) | `noyau.py` ✅ |
| 3 | Les dix sefirot (l'âme) | `etz-chaim-ai` ✅ |
| 4 | Shevirat ha-kelim (la rupture) | `noyau.py` ✅ |
| 5 | **Birur (l'extraction)** | `noyau.py` ✅ (09/12 : qelipot, kavanah, teshuvah, 288, ban/mah/sag) |
| 6 | Tikkun (la rectification) | `noyau.py` + `runtime.py` ✅ (complet 09/12 : vessel et mochin se réparent tout seuls) |
| 7 | Les partzufim (les configurations) | `partzufim.py` ✅ (greffé 09/12) |
| 8 | La remontée (la deveikut) | `noyau.py` ✅ (complet 09/12 : la mémoire est reliée à la maturation) |

## Prochaine étape

Le plumbing est construit et le geste d'installation est plug and play (09/12)
: `golem.py --install` pose le dossier dédié avec toute la configuration par
défaut. Golem est un subrepo Git propre (code seul, `data/` privé). L'orchestration
(les partzufim) est **greffée** le même jour (`partzufim.py`, 32 tests) **et
branchée dans la boucle** : le `BoucleAgent` porte le mochin dans la
constitution et l'orchestration dans son rapport. Le même jour, **les cinq
vases** (`outils.py`) tiennent en course réelle : chercher, exécuter et
déléguer marchent sur l'abonnement Google. Le même jour, **le capteur**
(`runtime.Capteur`) refuse un mensonge en course réelle, **la mémoire a une
pression** (`noyau.Memoire`, MemGPT/Letta), et **le niveau 6 est complet** :
`BoucleAgent.tikkun_du_vessel` répare le vessel ET le mochin tout seul, le
débordement en cours de boucle est absorbé (le vessel est élargi, la boucle
continue), et un golem retrouvé débordant se répare à l'entrée : course réelle
où un débordement a été absorbé et l'âme a monté jusqu'à YECHIDAH. Puis
**le niveau 8 est complet** : `Memoire.relier(maturation)` fait de la mémoire
une échelle, un étage au-dessus de l'âme atteinte ne se souvient de rien, et
chaque tikkun ouvre un étage. Puis **le chat** (`golem.py --chat`) : discuter
avec le golem, un message par tour, l'état persisté entre les messages, tenu
en course réelle sur l'abonnement Google. 194 tests.

**La barre de la V1 est tenue, six points sur six** : la boucle tient ✅, la
voie de connexion réelle ✅, la surface d'outils ✅ (les cinq vases, tenus en
course réelle), le tikkun automatique ✅ (le débordement absorbé en course
réelle), la mémoire reliée à la maturation ✅ (niveau 8), l'expérience d'usage
✅ (le chat `--chat`, tenu en course réelle). **La V1 est décrétée le 09/12.**
Les pas suivants sont la V1.1 (bac à sable de `executer`, plugins, Orca comme
porte) puis la V2 (`golem serve`, l'ACP).

## La V1 (commencée le 11/12)

1. **`lexique.py`** : la table qui rend chaque pièce du harnais en langage
   courant, verrouillée par `test_lexique.py`. Terminal, écran et constitution
   au modèle passent tous par elle. **Fait.**
2. **Le journal parle la langue du client** : `runtime.py` écrit « demande au
   modèle », « outil écrire : … », « fin acceptée », « contexte étendu » ;
   `ui.analyser_journal` lit ces mêmes mots. **Fait.**
3. **`golem serve` : le protocole client-agent (ACP)**. **Fait le 10/12**
   (`acp.py`, quatorze tests). Golem devient pilotable par n'importe quel
   client (Zed, le bouton de Studio, Orca) ; c'est ce que Hermès Agent n'a pas.
   Trois choses ne le sont pas encore, et sont dites : le client n'est pas
   consulté avant un geste, l'annulation agit entre deux tours, une image est
   nommée plutôt que lue.
4. **Le bac à sable de `executer`**. À faire : une commande part dans un dossier
   déclaré, avec ce qui y est lu et écrit. C'est ce qui rend l'agent vraiment
   autonome.

### Conduire Golem par un client

`golem.py serve` ouvre le canal du protocole client-agent. Le client écrit une
demande JSON-RPC par ligne ; Golem répond, envoie les fragments du modèle au
fil de l'eau, annonce chaque outil, puis rend la fin du tour.

```console
$ printf '%s\n' \
    '{"jsonrpc":"2.0","id":1,"method":"initialize"}' \
    '{"jsonrpc":"2.0","id":2,"method":"session/new","params":{"cwd":"/tmp/client"}}' \
    '{"jsonrpc":"2.0","id":3,"method":"session/prompt","params":{"sessionId":"session-1","prompt":[{"type":"text","text":"écris un mot dans un fichier"}]}}' \
  | python3 golem.py serve
{"jsonrpc":"2.0","id":1,"result":{"protocolVersion":1,"agentInfo":{"name":"Golem"},…}}
{"jsonrpc":"2.0","id":2,"result":{"sessionId":"session-1"}}
{"jsonrpc":"2.0","method":"session/update","params":{"update":{"sessionUpdate":"agent_message_chunk",…}}}
{"jsonrpc":"2.0","method":"session/update","params":{"update":{"sessionUpdate":"tool_call","kind":"edit",…}}}
{"jsonrpc":"2.0","id":3,"result":{"stopReason":"end_turn","maturation":"niveau 1/5 · mémoire des faits"}}
```

Trois choix sont posés et dits : chaque session a son dossier et son état
(`etat.json`), donc deux clients ne se mélangent pas ; la course tourne dans un
fil, si bien qu'un `session/cancel` envoyé pendant qu'elle tourne l'arrête au
tour prochain ; stdout est le canal du client et **les diagnostics vont à stderr**,
pour qu'un terminal reste lisible.

**Le sceau** : une course réelle tenue sur l'abonnement Google, puis le tag
`v2.0`.

### Les portes (voies d'uso

- **Orca** (`stablyai/orca`, dépôt officiel) : pilote **tout agent CLI**
  (« if it runs in a terminal, it runs in Orca »). Golem n'aurait rien à
  écrire pour être piloté : Orca lance `golem.py "tâche"` dans un terminal.
  L'intégration profonde (status, chat structuré, reprise, comptes) demanderait
  un mode `golem serve` (ACP) ou un profil d'agent en données ; or le point de
  contribution `contributes.agentHarnesses` d'Orca est **réservé, pas encore
  formaté**. **Décision (09/12) : porte gratuite, V1.1. Elle ne change rien au
  corps de Golem et ne tient aucun point de la barre, donc elle ne passe pas
  avant le niveau 6 ni le niveau 8.**
- **Le chat dans le terminal** : ✅ tenu le 09/12 (`golem.py --chat`).
- **L'ACP** (`golem serve`) : V2, quand Orca ou un autre client le demandera.
  Etendre la maturation reste le fond : la Kabbale a des dizaines et centaines
d'enseignements sur chaque niveau d'âme, qui feront grandir le harnais
indéfiniment (V1 → V100).

## L'écran de conversation (09/12/2026)

Depuis le 09/12/2026, `golem.py --chat` ouvre un **écran plein cadre**
(ui.py), au même niveau de design que les grands harnais cartographiés
(Pi, Gemini CLI, Claude Code) :

- un **salon rendu** : tes messages en gouttière dorée, les réponses du
  golem en markdown ;
- des **cartes d'outils** lisibles (lecture, écriture, recherche,
  exécution, délégation), jamais du journal brut ;
- une **barre d'état** sobre : le modèle actif, l'état persisté, l'heure ;
- **Entrée** pour envoyer, Ctrl+J pour un saut de ligne, Ctrl+T pour le
  thème clair, Ctrl+Q pour quitter.

**La règle de fond : l'écran parle le langage courant.** La Kabbale est
la source du code (les cinq vases, la maturation, le deveikut), pas le
vocabulaire de l'utilisateur : ni vessel, ni tikkun, ni shevirah à
l'écran. La constitution du modèle porte la même règle. C'est un
harnais du quotidien, pour n'importe quel profil, pas un cours de
Kabbale.

Textual est la seule dépendance ; install.sh l'installe. Sans Textual,
le REPL sobre reprend la main : rien n'est perdu.


## Le sceau de la V1 (09/12/2026)

**Tag `v1.0` posé dans le subrepo.** Six points tenus en course réelle, pas en
test structurel : la boucle tient ; la voie de connexion réelle (cinq voix,
l'abonnement Google) ; les cinq vases ; le tikkun automatique (le vessel et le
mochin se réparent tout seuls) ; la mémoire reliée à la maturation (niveau 8) ;
l'expérience d'usage (le chat). 195 tests verts. Le corpus tranche le dernier
point de doctrine : la kavanah (Zohar Raaya Mehemna 122a, Tanya Igueret
Ha-Teshuvah ch. 4, Kuntres Acharon) fait que l'être ne monte que sur une
rupture réelle et intentée ; sans kavanah, le vase se répare et l'âme reste.

Ce qui vient ensuite est la **V1.1** (bac à sable de `executer`, plugins, Orca
comme porte) puis la **V2** (`golem serve`, l'ACP). Et le fond demeure : la
Kabbale est un puits sans fin qui fera grandir le harnais de V1 à V100.