#!/usr/bin/env bash
# L'installation de Golem, en une commande, comme celle d'Hermès Agent.
#
# Usage : bash install.sh [dossier]
#   dossier : où poser ton code et tes données. Sans argument : le projet
#   Golem du coffre MonCerveau si le coffre existe, sinon ~/Golem.
#
# Ce que fait cette commande :
#   1. elle récupère le code (clone du dépôt s'il existe un distant, copie
#      sinon) dans le dossier voulu ;
#   2. elle lance `golem.py --install`, qui pose la configuration privée
#      (constitution, mémoire, livre) sans jamais écraser l'existant ;
#   3. elle affiche la commande pour discuter avec le golem.
#
# Une fois le dépôt public, la même commande se résume à une ligne :
#   curl -fsSL https://raw.githubusercontent.com/<dépôt>/main/install.sh | bash
set -euo pipefail

COFFRE="$HOME/Documents/mon-cerveau"
DEFAUT="$HOME/Golem"
[ -d "$COFFRE/projets" ] && DEFAUT="$COFFRE/projets/Golem"
DOSSIER="${1:-$DEFAUT}"
ICI="$(cd "$(dirname "$0")" && pwd)"
ORIGINE="$(git -C "$ICI" remote get-url origin 2>/dev/null || true)"

copier_code () {
  mkdir -p "$DOSSIER"
  for fichier in "$ICI"/*.py "$ICI"/README.md "$ICI"/avancement.html \
                  "$ICI"/install.sh "$ICI"/AGENTS.md; do
    [ -e "$fichier" ] || continue
    dest="$DOSSIER/$(basename "$fichier")"
    [ "$fichier" = "$dest" ] && continue   # déjà la même fichier : ne pas se copier
    cp "$fichier" "$dest"
  done
}

if [ -d "$DOSSIER/.git" ]; then
  echo "[installation] code déjà présent : mise à jour par git pull"
  git -C "$DOSSIER" pull --ff-only
elif [ -f "$DOSSIER/golem.py" ]; then
  echo "[installation] installation personnelle existante : mise à jour du code depuis $ICI"
  copier_code
elif [ -n "$ORIGINE" ]; then
  echo "[installation] clone du dépôt vers $DOSSIER"
  git clone "$ORIGINE" "$DOSSIER"
else
  echo "[installation] copie du code vers $DOSSIER (aucun distant configuré)"
  copier_code
fi

cd "$DOSSIER"

# L'écran de conversation (ui.py) demande Textual, la seule dépendance du
# harnais. Sans lui, le REPL sobre reprend la main : rien n'est bloqué.
echo "[installation] dépendance d'écran : textual"
python3 -m pip install --quiet --user textual 2>/dev/null \
  || echo "[installation] textual indisponible ; le REPL sobre prendra le relais"

python3 golem.py --install
python3 golem.py --version
echo
echo "Golem est installé dans $DOSSIER."
echo "Pour le discuter :"
echo "  cd $DOSSIER && python3 golem.py --chat --fournisseur antigravity-cli --modele-nom gemini-4-neon-high"
