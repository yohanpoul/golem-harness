---
type: rules
status: active
created: 2026-12-09
updated: 2026-12-09
tags: [golem, projet, harnais, golem]
---

# Golem — le harnais kabbalistique autonome

Golem est un **harnais autonome** (comme Pi, Hermès Agent, Claude Code) : une
boucle d'agent qui traverse une constitution kabbalistique (tzimtzum, Adam
Kadmon, dix sefirot, shevirah, birur, tikkun, partzufim, deveikut). Objectif de
fond : le harnais le plus puissant au monde, en s'appuyant sur le puits sans fin
de la Kabbale (V1 → V100, étape par étape, on ne saute pas de niveau).

## Deux versions, pas trois

Il n'y a que **deux** versions de Golem, portées par un seul projet.

| Version | Emplacement | Contenu |
|---|---|---|
| **La version publique** | ce dépôt, taggé `v1.0` | le code seul : six sources, six tests, README, avancement, `install.sh`. C'est ce que les clients clone |
| **Ta version personnelle** | le dossier que `install.sh` installe (sans argument : le projet Golem du coffre MonCerveau s'il existe, sinon `~/Golem`) | ton code + ton `data/` privé (état, mémoire, livre), tenu à jour par `install.sh`. Jamais poussé |

**Pourquoi deux et pas un : la cybersécurité.** Si le dépôt est hacké,
l'attaquant ne reçoit que du code : tes données ne partent pas. Si ta machine
est compromise, le dépôt public ne contient rien de toi. Un compartiment, un
sort : le code public d'un côté, ta vie privée de l'autre.

**Ton installation est un clone du code public**, pas une version à part. Un
clone vierge ne contient que le code ; `--install` pose `data/` à côté ; une
course réelle le rend opérationnel. C'est exactement le geste d'un client.

**La commande d'installation configure le dossier.** `bash install.sh [dossier]`
récupère le code, pose `data/constitution.json`, `data/memoire/MEMORY.md`,
`data/livre.md`, puis affiche la commande de discussion. Elle est idempotente :
elle ne réécrit jamais ce qui existe déjà. Le clone public, lui, part du code seul et pose son `data/` neuf à sa
première course.

La collision redoutée (des données personnelles qui fuient dans le public) est
empêchée deux fois : `data/` est ignoré par Git, et ta version personnelle est
un dossier distinct de ce que le public clone.

## Les commandes

```bash
bash install.sh [dossier]           # l'installation en une commande (défaut : ~/Golem)
cd projets/Golem-public
python3 golem.py --install          # poser un dossier dédié, prêt à vivre
python3 golem.py --update           # mettre à jour le code, garder les données à 100 %
python3 golem.py --chat --fournisseur antigravity-cli --modele-nom gemini-4-neon-high
python3 -m unittest test_outils test_noyau test_runtime test_golem test_partzufim test_providers
```

`--update` fait `git pull --ff-only` puis la ré-installation idempotente, et
fait l'inventaire des données avant et après : si un fichier a disparu, il le
dit et rend 1. **Aucune mise à jour ne perd une donnée récoltée.**

## Le sceau de la V1 (09/12/2026)

Tag `v1.0`. Six points tenus en course réelle : la boucle tient ; la voie de
connexion réelle (cinq voix, l'abonnement Google) ; les cinq vases (lire,
écrire, chercher, exécuter, déléguer) ; le tikkun automatique (niveau 6) ; la
mémoire reliée à la maturation (niveau 8) ; l'expérience d'usage (le chat).
197 tests verts.

## La doctrine du corpus

Toute décision de conception se lit dans le corpus juif, pas dans un avis. La
kavanah en est le cas d'école : Zohar Raaya Mehemna 122a (Tanya, Igueret
Ha-Teshuvah ch. 4) distingue la teshuvah *tataah* (inférieure, non efficace) de
la teshuvah *ilaah* ; le Kuntres Acharon dit que la montée des étincelles se
fait « par l'acte et la parole ». Donc l'être ne monte que sur une rupture
réelle **et** avec kavanah : sans kavanah, le vase se répare et l'âme reste.

## La règle du vocabulaire

Golem s'inspire de la Kabbale juive à 100 % pour sa structure, son
raisonnement et sa construction, mais le client ne voit jamais cette source.
C'est un harnais d'IA pour les mêmes clients qu'Hermès Agent ou Claude Code,
pas un harnais spirituel : tout ce que le client lit (README, écran,
terminal, messages) est en termes courants, comme chez Hermès
Agent : « mémoire étagée », « état de l'agent », « réparation
automatique ». Zéro mot kabbalistique visible ; la structure kabbalistique vit
dans le code (`noyau.py`, `partzufim.py`) et se dit en langage courant.
Versions : V1 puis V2, pas de V1.1 (Yohan, 11/12/2026).

## Ce qui vient ensuite

- **V2 (en cours)** : `golem serve`, le protocole client-agent, **fait le 10 décembre 2026**
  (`acp.py`, quatorze tests) : un client quelconque pilote le golem ; fragments,
  appels d'outils et fin de tour passent sur son canal, en langage courant.
  Reste : consulter le client avant un geste (`session/request_permission`), le
  bac à sable d'`executer`, Orca comme porte gratuite.
- **V3** : plugins, quand un besoin concret se fera jour ; lire les images
  reçues ; étendre la maturation niveau par niveau, jusqu'à la V100.
- **Le fond demeure** : la Kabbale est un puits sans fin.
