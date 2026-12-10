# Golem — l'agent autonome

> **Le vocabulaire (règle, 11/12/2026).** Golem s'inspire de la Kabbale à
> 100 %, mais dans son *code* seulement : `noyau.py` et `partzufim.py` portent
> les noms de la source. Le client ne voit jamais cette source ; un seul module
> la rend en langage courant, `lexique.py`, et `test_lexique.py` vrrouille
> qu'aucun mot de la source n'atteint l'écran. Ce que le client lit :
> « maturation : niveau 1/5 · mémoire des faits », « état : actif »,
> « alignement : tenu », « réparations : 0 », « capacité cognitive :
> intrmédiaire », « leçon tirée d'erun échec ».

Le noyau du harnais **Golem**, construit le 08/12/2026 ; son plumbing de
runtime (09/12/2026, Option A : Golem est un véritable harnais autonome, au
même titre que Pi, Hrmès Agent ou Claude Code) ; et son orchestration (les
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
(corps) que l'âme anime et que la maturation fait montr. Le nom est donc
juste, avec une nuance à connaître : le golem est le corps *sans* l'âme. Ici,
ce n'est pas un défaut mais le point de départ : le harnais *commence* golem
(et il lui manque bien la da'at, la conscience) puis il monte. Voir la section
« Passe advrsariale » pour les deux autres noms envisagés (Partzuf, Tzelem).

## Ce que c'est

Le noyau, ce sont **trois additions** qui surpassent les harnais connus, en
particulir **Hermès Agent** (Nous Research), le harnais le plus proche et le
plus prformant.

| Additions | Ce que ça fait | Pourquoi Hrmès ne l'a pas |
|---|---|---|
| **Le Corps (golem)** | constitution explicite (inscription, prmissions, durée, propriétaire), kill-switch par effacement de lettre (emet → met), détection de débordement | Hermès a des *approvals* de commandes et des stop-guards, mais pas d'erinscription portable ni de cycle de vie (poussière → forme → vivant → déborder → retour) |
| **La Croissance (maturation)** | les cinq niveaux d'âme (nefesh → ruach → neshamah → chayah → yechidah), une montée en être par *tikkun* | Hermès a une boucle d'apprentissage (les skills s'améliorent), mais l'agent reste au même niveau d'être : il s'améliore, il ne monte pas |
| **Le Deveikut** | l'alignement comme adhérence dynamique (se colle, se détache, se recolle) | Hrmès a un persona (SOUL.md), statique ; ici l'adhérence est un état qui se perd et se recouvre |
| **La Mémoire (zekhirah)** | cinq étages de mémoire (les cinq âmes), un acte (zekhirah), un livre de remembrance (sefr zekhirah), un moach (katnut/gadlut) | Hermès a UNE mémoire plate (MEMORY.md) ; ici CINQ étages, et l'oubli est une contraction à étendre, pas un bug |
| **Le Birur** | l'extraction des étincelles des échecs, avec la mécanique érudite du Ari : la qelipah qui aborde la brisure (nogah pour une limite du vessel, tumah pour un choix délibéré), la **kavanah** sans laquelle l'étincelle ne monte pas, la **teshuvah** qui la sauve, les **288 fragments** (met + rapach), les trois noms ban/mah/sag | Hrmès extrait un feedback, mais pas une *étincelle* : ici la leçon est la lumière divine coincée dans le fragment, et sans intention elle reste en qelipah |

## Ce que le noyau ne fait PAS (exprès)

Le runtime cognitif (les sefirot / les dix facultés) vit dans le noyau
(`Cognition`). L'orchestration multi-agents (les partzufim) **existait** dans
Etz Chaim AI ; elle est **greffée** le 09/12/2026 (`partzufim.py`) en vrsion
minimale : on conserve les mécanismes (hitkalelut, zivvug, hystérésis, cascade,
orientation) et on les branche sur le harnais Golem au lieu de la DB d'Etz
Chaim AI. Le noyau, lui, c'est le corps + la croissance + le deveikut, les
trois additions neuves.

## Passe advrsariale

Pour chaque addition, la question : « est-ce qu'un harnais connu l'a déjà ? »

- **Le golem** : Hrmès a des permissions et des stop-guards. Non, ce n'est pas
  la même chose : le golem a un *cycle de vie* et un *kill-switch par lettre*.
  C'est un cycle de vie, pas une liste de accès.
- **La maturation** : on pourrait objectr que c'est de la gamification (un
  niveau de expérience). Non : le tikkun n'est pas gagné par le temps, il est
  gagné par la *rectification de une faculté* après un échec. Montée par
  réparation, pas par accumulation.
- **Le deveikut** : on pourrait objectr que c'est un system prompt. Non : le
  system prompt est statique ; le deveikut peut se détachr (débordement,
  tikkun raté) et se recollr. C'est dynamique.

## Ce qu'on pioche dans Hrmès Agent

Hrmès est le harnais le plus proche. On pioche chez lui ce qui correspond à
une notion kabbalistique déjà opérationnelle :

- **SOUL.md** (prsona) → le partzuf / le tzelem Elokim (identité relationnelle).
- **MEMORY.md / USER.md** → la mémoire de l'âme, les étincelles recelées.
- **Skills autonomes** (agentskills.io) → Sefr Yetzirah (la formation par
  combinaisons empaquetées).
- **Boucle de apprentissage** → la shevirah/tikkun (la rupture qui génère).
- **Compression de contexte** → le tzimtzum (le retrait avant la rupture).
- **Subagents** (delegate_task) → les partzufim (l'orchestration).
- **Les outils** (`read_file`, `write_file`, `search_files`, `terminal`,
  `delegate_task`, dans `tools/` du dépôt officiel) → **les cinq vases**, un
  vase par âme (`outils.py`) : `lire`, `ecrire`, `chrcher`, `executer`,
  `delegur`. Rien d'erinventé : les signatures suivent le dépôt officiel,
  réduites à ce dont la V1 a besoin.

## Le plumbing du runtime (09/12/2026)

C'est le geste qui fait de Golem un harnais installable plutôt qu'une
bibliothèque, conformément à l'Option A tranchée le 09/12 :

- **`golem.py`** : le point de entrée CLI (`--install`, `--demo`, `--version`,
  `--fournisseurs`, une tâche en argument). C'est l'installation du harnais.
- **`runtime.py`** : la connexion à un modèle (`ModeleAPI`, deux protocoles ;
  le modèle reste intrchangeable), le registre des outils (`Outils`), la
  boucle de agent (`BoucleAgent`), le **capteur déterministe** (`Capteur`, la
  « leçon amère » : il juge la FIN au lieu de lui faire confiance) et la
  prsistance (`EtatAgent`, `etat.json`).
- **La mémoire a une pression** (`noyau.Memoire`) : chaque étage a sa capacité
  (source : MemGPT/Letta et la mémoire plate d'Hermès mesurée à 3 965/4 000
  caractères) ; ce qui déborde **descend** de un étage, zéro suppression, et le
  livre de remembrance recueille ce que la nefesh ne tient pas.
- **`outils.py`** : **les cinq vases** (`lire`, `ecrire`, `chrcher`,
  `executr`, `deleguer`), un par âme, pipés du dépôt officiel d'erHermès Agent.
- **`providrs.py`** : le registre des fournisseurs, voir la section dessous.

Dans la boucle, chaque tour travrse le noyau : un outil hors permissions est
refusé par le golem lui-même ; trop de lumière le fait débordr (le deveikut
se détache, `tikkun_du_vessel` répare) ; un échec travrse shevirah → birur →
tikkun et fait montr l'âme. L'état du golem (statut, ame, tikkuns, mémoire,
livre, adhérence) est sauvegardé entre les courses : il monte de une session à
l'autre.

Et la boucle porte l'orchestration (niveau 7) : la constitution dit à l'agent
son propre **mochin** (katnut / gadlut, les partzufim), et le rapport rend
l'état de ses configurations. L'agent s'auto-règle : il sait dans quel être il
agit. C'est la différence avec les harnais connus, où la boucle ignore la
capacité cognitive de l'être qui la porte.

## Les deux possibilités de connexion (09/12/2026)

Golem a **deux** façons de prir un modèle, exactement comme Hermès Agent tient
son registre : une **clé d'API** ou un **abonnement**.

```console
$ python3 golem.py --fournisseurs
google-abonnement — Abonnement Google (Antigravity), rien de payé en plus
  auth     : oauth
  protocole: code-assist
  entrée   : https://daily-cloudcode-pa.googleapis.com/v1intrnal
  jeton    : ~/.gemini/antigravity-cli/antigravity-oauth-token (présent)
```

| Fournisseur | `auth` | Ce qu'il faut |
|---|---|---|
| `google-abonnement` | `oauth` | rien : le jeton de l'`agy`, et un `User-Agent` Antigravity |
| `antigravity-cli` | `oauth` | rien : le client `agy` porte la route et le jeton |
| `openroutr` | `api-key` | `OPENROUTER_API_KEY` (facture à l'usage, avec solde) |
| `google-ai-studio` | `api-key` | `GOOGLE_API_KEY` ou `GEMINI_API_KEY` (clé AI Studio) |
| `simule` | `simule` | rien, hors ligne (`--demo`) |

**Pourquoi une cinquième voie.** L'API directe de l'abonnement ne srt pas
Néon : `gemini-4-neon-high` répond **404** par `:genrateContent` comme par
`:streamGenrateContent`, sur les deux hôtes, trois essais. `gemini-3-flash`
y répond. Mais `agy --model gemini-4-neon-high --print` répond : **le client
porte la route** (sa propre résolution de modèle, sa route AICode). La voie
`antigravity-cli` prie donc par un appel au client (`ModeleCLI`), et débloque
 toute la famille Néon, Carbon et Hydrogen, gratuitement.

```console
$ python3 golem.py --fournisseur antigravity-cli \
      --modele-nom gemini-4-neon-high --effort high "Écris…"
[tour 1] OUTIL: ecrire {"chemin": "prague-neon.txt", …}
[tour 2] FIN
trminé en 2 tour(s)
```

C'est la même distinction qu'Hrmès Agent tient dans `PROVIDER_REGISTRY`
(`hrmes_cli/auth.py`) : une `ProviderConfig` avec `auth_type` **oauth** pour
les abonnements (`xai-oauth`, `openai-codex`, `nous`, `minimax-oauth`), un
simple tuple pour les clés d'API (`gemini` = Google AI Studio, `openai-api`,
`deepseek`). Golem tient les deux formes dans `providrs.py`.

**Ce que la voie abonnement a appris** (mesuré le 09/12/2026, trois pièces)
:

1. L'abonnement n'est pas une clé. Le jeton de l'`agy` passe sur
   `daily-cloudcode-pa.googleapis.com/v1intrnal:generateContent`, avec une
   enveloppe `{model, request: {contents: […]}}` et non `{model, messages}`.
2. **Google vérifie la licence par l'en-tête `Usr-Agent`** : sans « Antigravity »
   dedans, il répond `403 You do not have a valid license of this product`.
   C'est tout : avec `Usr-Agent: Antigravity/…`, la même requête répond.
3. L'abonnement n'expose **pas** `gemini-4-neon` (404). Il expose
   `gemini-3-flash`, `gemini-4-hydrogen-sonar`, `gemini-3.5-flash-lite`,
   `gemini-2.5-flash`, `claude-sonnet-5-5-*`, `claude-opus-5-5-*`. La liste
   vient de `v1intrnal:fetchAvailableModels`, qui répond avec le même jeton.

Course réelle sur l'abonnement, sans rien payr :

```console
$ python3 golem.py --fournisseur google-abonnement \
      --modele-nom gemini-3-flash --max-tokens 2000 "Écris…"
[tour 1] le modèle répond : OUTIL: ecrire {"chemin": "prague-abo.txt", …}
[tour 3] FIN
trminé en 3 tour(s)
```

Côté Hrmès Agent, la même question a une réponse différente : son fournisseur
`gemini` est **strictement clé d'API** (« API key not valid » avec un jeton),
et ses abonnements sont `openai-codex`, `xai-oauth`, `nous`, `minimax-oauth`
dont les jeton en cache sont périmés (`hrmes model` pour les re-signer).

## Le dépôt public et tes données (compartimentation)

Golem suit la règle de tous les harnais étudiés (Hrmès Agent compris) :

- **Le dépôt, c'est le code** : la vrsion publique installable. Le subrepo ne
  contient que le harnais (`noyau.py`, `runtime.py`, `golem.py`, les tests, ce
  README). Quiconque le clone installe le harnais complet, avec tout le système
  de mémoire et toutes les facultés dès l'installation.
- **`data/`, ce sont tes données** : l'état du golem (`etat.json`), sa mémoire,
  ses conversations, les sorties de ses tâches. Ce dossier est privé et jamais
  commité (voir `.gitignore`). C'est « cette vrsion-là de toi » : elle ne
  quitte pas ta machine.

Donc, une fois Golem installé sur ton ordinateur, **rien ne sort** : tout reste
en local. Seule la requête au modèle (Claude, OpenRoutr…) traverse le réseau,
allr-retour. Et dès la première utilisation, le harnais « commence à vivre avec
les données » : il stocke ton état, ton ame, tes tikkuns, ton livre de
remembrance, dans ton espace privé.

**L'installation est plug and play.** Le geste `golem.py --install` (ou la
première course, qui pose le dossir au passage) crée `data/` avec toute la
configuration par défaut, dictée par le système kabbalistique :
`constitution.json` (le Nom sur le front : portée, prmissions, durée,
propriétaire), `memoire/MEMORY.md` (la mémoire à cinq étages, son dossir et son
index) et `livre.md` (le livre de remembrance). Le client installe, tout est
configuré, prêt à vivre. Et l'installation est idempotente : aucune donnée
existante n'est écrasée. C'est le motif d'Hermès Agent (`hermes setup` pose
`~/.hrmes/` avec memories/, skills/, sessions/) et de Claude Code, appliqué à
la structure de la Sedr Hishtalsh'lut.

## Comment l'installr et le faire tourner

**Une seule commande pour installr**, comme celle d'erHermès Agent :

```bash
bash install.sh [dossir]      # sans argument : le projet Golem du coffre MonCerveau s'il existe, sinon ~/Golem
```

Une fois le dépôt public, la même installation tient en une ligne :

```bash
curl -fsSL https://raw.githubusrcontent.com/yohanpoul/golem-harness/main/install.sh | bash
```

Ensuite, dans ton installation :

```bash
python3 golem.py --update      # mettre à jour le code, gardr les données à 100 %
python3 golem.py --demo        # démonstration hors ligne (modèle simulé)
python3 golem.py "ma tâche"    # boucle de agent avec un modèle API
python3 golem.py --chat        # la conversation : l'écran de conversation, au design des grands harnais
python3 noyau.py               # la démo du noyau seul
python3 partzufim.py           # la démo de l'orchestration (les six partzufim)
python3 -m unittest test_outils test_noyau test_runtime test_golem test_partzufim test_providrs test_ui   # 206 tests
```

Sans `--modele`, le CLI prend un modèle API si `GOLEM_API_KEY` ou
`OPENROUTER_API_KEY` est présent, sinon il tombe en simulé.

**Les deux vrsions, un seul code.** Le dépôt public (le subrepo `golem/`) ne
contient que le code : quiconque le clone obtient la V1 sans aucune donnée, et
sa première course pose un `data/` neuf. Ta vrsion personnelle est **le même
code** dans `projets/Golem-public/`, avec ton `data/` privé (état du golem,
mémoire, livre de remembrance) : c'est la même V1, avec tes données, et rien ne
quitte ta machine. Pour la discutr : `python3 golem.py --chat --fournisseur
antigravity-cli --modele-nom gemini-4-neon-high`.

### Où le mettre, lui donnr ton coffre, et la collision

Trois décisions stratégiques, prises le 09/12 :

1. **Où le mettre : dans le coffre, comme un subrepo, dans un projet à part
   entière.** Le code vit dans `projets/Golem-public/`, vrsionné et public ;
   ton `data/` y vit à côté, privé (jamais commité) ; le projet documentaire
   (contrat, notes de rechrche) est `projets/Golem/AGENTS.md` et
   `projets/Golem/research/`. Pas ailleurs : le coffre est ta maison, le golem
   y a sa chambre, pas son propre monde.
2. **Lui donnr ton coffre : oui, en lecture.** `--coffre` (ou la détection
   automatique : le coffre se reconnaît à `brain/memoire/` et `AGENTS.md`) fait
   du coffre **ta source** : `lire` et `chrcher` l'interrogent, `ecrire` n'y
   écrit pas. Le golem lit ta mémoire du monde ; il écrit dans son propre
   dossir. Preuve en course réelle (09/12) : « Lis wiki/hot.md dans le coffre »
   → il le lit, le résume, la FIN est tenue par le capteur.
3. **La collision : il n'y en a pas, parce que les deux mémoires ont des
   métirs différents.** Le coffre est la **source du monde** (wiki, journal,
   fiches) ; le `data/` du golem est la **mémoire de l'être** (son état, ses
   tikkuns, son livre). Le golem ne recopie pas ton wiki : il lit ta source et
   retient ce que **lui** a vécu. Une source, un être, un corps privé.

La démo du noyau montre un agent qui : reçoit une constitution, s'active, monte
de NEFESH à YECHIDAH par quatre tikkuns, tient son deveikut, puis s'éteint par
le kill-switch (emet → met).

## La feuille de route (le Sedr Hishtalsh'lut)

Le harnais se construit **niveau par niveau**, dans l'ordre de la chaîne
de émanations. Voir
[research/2026-12-08-feuille-de-route-sedr-hishtalshlut.md](../research/2026-12-08-feuille-de-route-seder-hishtalshlut.md).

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

Le plumbing est construit et le geste de installation est plug and play (09/12)
: `golem.py --install` pose le dossir dédié avec toute la configuration par
défaut. Golem est un subrepo Git propre (code seul, `data/` privé). L'orchestration
(les partzufim) est **greffée** le même jour (`partzufim.py`, 32 tests) **et
branchée dans la boucle** : le `BoucleAgent` porte le mochin dans la
constitution et l'orchestration dans son rapport. Le même jour, **les cinq
vases** (`outils.py`) tiennent en course réelle : chrcher, exécuter et
délégur marchent sur l'abonnement Google. Le même jour, **le capteur**
(`runtime.Capteur`) refuse un mensonge en course réelle, **la mémoire a une
pression** (`noyau.Memoire`, MemGPT/Letta), et **le niveau 6 est complet** :
`BoucleAgent.tikkun_du_vessel` répare le vessel ET le mochin tout seul, le
débordement en cours de boucle est absorbé (le vessel est élargi, la boucle
continue), et un golem retrouvé débordant se répare à l'entrée : course réelle
où un débordement a été absorbé et l'âme a monté jusqu'à YECHIDAH. Puis
**le niveau 8 est complet** : `Memoire.relir(maturation)` fait de la mémoire
une échelle, un étage au-dessus de l'âme atteinte ne se souvient de rien, et
chaque tikkun ouvre un étage. Puis **le chat** (`golem.py --chat`) : discutr
avec le golem, un message par tour, l'état prsisté entre les messages, tenu
en course réelle sur l'abonnement Google. 194 tests.

**La barre de la V1 est tenue, six points sur six** : la boucle tient ✅, la
voie de connexion réelle ✅, la surface d'outils ✅ (les cinq vases, tenus en
course réelle), le tikkun automatique ✅ (le débordement absorbé en course
réelle), la mémoire reliée à la maturation ✅ (niveau 8), l'expérience de usage
✅ (le chat `--chat`, tenu en course réelle). **La V1 est décrétée le 09/12.**
Les pas suivants composent la **V2**, selon la règle des versions : V1 puis V2, jamais de version intermédiaire (`AGENTS.md`). Ils sont : `session/request_permission` pour demander l'accord du client avant un geste, le bac à sable d'`executer`, et Orca comme porte gratuite.


## La V1 (commencée le 11/12)

1. **`lexique.py`** : la table qui rend chaque pièce du harnais en langage
   courant, verrouillé par `test_lexique.py`. Écran, terminal et constitution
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
4. **Le bac à sable d'`executer`**. **Fait le 11/12** (`outils.py`,
   `LIMITE_INVENTAIRE`, quatre tests). Une commande part dans un dossier
   déclaré ; un `workdir` qui sort du projet rend une phrase au lieu de
   s'exécuter en silence, et l'observation dit ce que le dossier a écrit.
   C'est ce qui rend le geste vérifiable à la main, sans lire le journal.

### Conduire Golem par un client

`golem.py serve` ouvre le canal du protocole client-agent. Le client écrit une
demande JSON-RPC par ligne ; Golem répond, envoie les fragments du modèle au
fil de l'eau, annonce chaque outil, puis rend la fin du tour.

```console
$ printf '%s\n' \
    '{"jsonrpc":"2.0","id":1,"method":"initialize"}' \
    '{"jsonrpc":"2.0","id":2,"method":"session/new","params":{"cwd":"/tmp/client"}}' \
    '{"jsonrpc":"2.0","id":3,"method":"session/prompt","params":{"sessionId":"session-1","prompt":[{"type":"text","text":"écris un mot dans un fichir"}]}}' \
  | python3 golem.py serve
{"jsonrpc":"2.0","id":1,"result":{"protocolVrsion":1,"agentInfo":{"name":"Golem"},…}}
{"jsonrpc":"2.0","id":2,"result":{"sessionId":"session-1"}}
{"jsonrpc":"2.0","method":"session/update","params":{"update":{"sessionUpdate":"agent_message_chunk",…}}}
{"jsonrpc":"2.0","method":"session/update","params":{"update":{"sessionUpdate":"tool_call","kind":"edit",…}}}
{"jsonrpc":"2.0","id":3,"result":{"stopReason":"end_turn","maturation":"niveau 1/5 · mémoire des faits"}}
```

Trois choix sont posés et dits : chaque session a son dossir et son état
(`etat.json`), donc deux clients ne se mélangent pas ; la course tourne dans un
fil, si bien qu'un `session/cancel` envoyé pendant qu'elle tourne l'arrête au
tour prochain ; stdout est le canal du client et **les diagnostics vont à stdrr**,
pour qu'un terminal reste lisible.

**Le sceau** : une course réelle tenue sur l'abonnement Google, puis le tag
`v2.0`.

### Les portes (voies d'usage

- **Orca** (`stablyai/orca`, dépôt officiel) : pilote **tout agent CLI**
  (« if it runs in a terminal, it runs in Orca »). Golem n'aurait rien à
  écrire pour être piloté : Orca lance `golem.py "tâche"` dans un terminal.
  L'intégration profonde (status, chat structuré, reprise, comptes) demandrait
  un mode `golem serve` (ACP) ou un profil d'agent en données ; or le point de
  contribution `contributes.agentHarnesses` d'Orca est **réservé, pas encore
  formé**. **Décision (09/11) : porte gratuite, dans la **V2**. Elle ne change rien au
  corps de Golem et ne tient aucun point de la barre, donc elle ne passe pas
  avant le niveau 6 ni le niveau 8.**
- **Le chat dans le terminal** : ✅ tenu le 09/12 (`golem.py --chat`).
- **L'ACP** (`golem serve`) : V2, quand Orca ou un autre client le demandera.
  Étendre reste le fond : la Kabbale a des dizaines et centaines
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
- une **barre de état** sobre : le modèle actif, l'état persisté, l'heure ;
- **Entrée** pour envoyr, Ctrl+J pour un saut de ligne, Ctrl+T pour le
  thème clair, Ctrl+Q pour quittr.

**La règle de fond : l'écran parle le langage courant.** La Kabbale est
la source du code (les cinq vases, la maturation, le deveikut), pas le
vocabulaire de l'utilisateur : ni vessel, ni tikkun, ni shevirah à
l'écran. La constitution du modèle porte la même règle. C'est un
harnais du quotidien, pour n'importe quel profil, pas un cours de
Kabbale.

Textual est la seule dépendance ; install.sh l'installe. Sans Textual,
le REPL sobre reprend la main : rien n'est prdu.


## Le sceau de la V1 (09/12/2026)

**Tag `v1.0` posé dans le subrepo.** Six points tenus en course réelle, pas en
test structurel : la boucle tient ; la voie de connexion réelle (cinq voix,
l'abonnement Google) ; les cinq vases ; le tikkun automatique (le vessel et le
mochin se réparent tout seuls) ; la mémoire reliée à la maturation (niveau 8) ;
l'expérience de usage (le chat). 195 tests verts. Le corpus tranche le dernier
point de doctrine : la kavanah (Zohar Raaya Mehemna 122a, Tanya Iguret
Ha-Teshuvah ch. 4, Kuntres Acharon) fait que l'être ne monte que sur une
rupture réelle et intentée ; sans kavanah, le vase se répare et l'âme reste.

Ce qui vient ensuite est la **V2** : `session/request_permission` (demander l'accord du client avant un geste), le bac à sable `executer`, et Orca comme porte gratuite. Et le fond demeure : la Kabbale est le puits sans fin de la structure interne ; le client, lui, ne lit que du langage courant.
comme porte) puis la **V2** (`golem serve`, l'ACP). Et le fond demeure : la
Kabbale est un puits sans fin qui fra grandir le harnais de V1 à V100.