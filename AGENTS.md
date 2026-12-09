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

| Version | Emplacement exact | Contenu |
|---|---|---|
| **Ta version personnelle : le projet Golem** | `~/Documents/mon-cerveau/projets/Golem/` | ton installation cliente (`installation-client/` : un clone du code public + ton `data/` privé), tes notes (`research/`) et ce fichier |
| **La version publique** | `~/Documents/mon-cerveau/projets/Golem-public/` | le code seul : six sources, six tests, README, avancement ; taggé `v1.0` scellé le 09/12 ; c'est ce qu'on pousse, et ce que les clients clone. Pas encore poussé sur GitHub |

**Pourquoi deux projets et pas un : la cybersécurité.** Si le dépôt GitHub est
hacké, l'attaquant ne reçoit que du code : tes données ne partent pas. Si ta
machine est compromise, le dépôt public ne contient rien de toi. Un
compartiment, un sort : le code public d'un côté, ta vie privée de l'autre.

Il n'y a pas de troisième version : les documents du projet (ce fichier,
`research/`) font partie de ta version personnelle, pas d'une version à part.

**Ton installation comme client est un clone du code public**, pas une version
à part : `projets/Golem/installation-client/` en porte un, testé le 09/12
(clone vierge = 14 fichiers de code, `--install` pose `data/`, course réelle
opérationnelle sur l'abonnement Google). Un client sur une autre machine fait
exactement pareil depuis le dépôt public.

**La commande d'installation configure le dossier.** Tapée depuis
`projets/Golem-public/`, `python3 golem.py --install` pose tout ce qui manque
au golem pour vivre : `data/constitution.json`, `data/memoire/MEMORY.md`,
`data/livre.md`. Elle est idempotente : elle ne réécrit jamais ce qui existe
déjà. Le clone public, lui, part du code seul et pose son `data/` neuf à sa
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

## Ce qui vient ensuite

- **V1.1** : bac à sable de `executer`, plugins, Orca comme porte gratuite.
- **V2** : `golem serve` (ACP), quand Orca ou un autre client le demandera.
- **Le fond** : étendre la maturation, niveau par niveau, jusqu'à V100.
