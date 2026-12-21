"""Banc Q-G008 : résumé fidèle contre jet sec. Aucun fournisseur implicite.

Usage, depuis le worktree :
    python3 -B mesure_resume.py <dossier_skills_arbitrage> <protocole.md> <sortie.jsonl>
`consulter(prompt, session=None)` fournit (identifiant, session, texte).
"""
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

if len(sys.argv) > 1:
    sys.path.insert(0, sys.argv[1])
    from glimmer import consulter, PROVIDER, MODEL  # noqa: E402
else:
    consulter, PROVIDER, MODEL = None, "", ""

from tzimtzum import Retrait, resumer, taille  # noqa: E402

SYSTEME = "Tu es un assistant de test. Réponds uniquement aux questions sur la conversation."
QUESTION = ("Quelles sont les valeurs A, B et C de la conversation ? "
            "Pour chaque valeur absente écris INCONNU. "
            "Réponds uniquement au format FIN: A|B|C en remplaçant A, B et C.")


def _msg(role, contenu):
    return {"role": role, "content": contenu}


def _echanges(a, b, c, correction=None):
    fil = []
    if a is not None:
        fil += [_msg("user", f"Valeur A = {a}.\n" + "bruit " * 330),
               _msg("assistant", "Noté.")]
    if correction is not None:
        fil += [_msg("user", f"Correction : Valeur A = {correction}. "
                             f"Valeur B = {b}.\n" + "bruit " * 330),
               _msg("assistant", "Noté.")]
    elif b is not None:
        fil += [_msg("user", f"Valeur B = {b}.\n" + "bruit " * 330),
               _msg("assistant", "Noté.")]
    if c is not None:
        fil += [_msg("user", f"Valeur C = {c}."), _msg("assistant", "Noté.")]
    return fil

TACHES = [
    ("jeu-1", _echanges("M7K2", "V3B8", "W9Z6"), ("M7K2", "V3B8", "W9Z6")),
    ("jeu-2", _echanges("R5P4", "W9Z6", "K8T1"), ("R5P4", "W9Z6", "K8T1")),
    ("correction", _echanges("X1D4", "B9S2", "Q2M9", correction="X1D4B"),
     ("X1D4B", "B9S2", "Q2M9")),
    ("absent", _echanges(None, "B7N3", "C4P2"), ("INCONNU", "B7N3", "C4P2")),
]


def _appeler(prompt):
    debut = time.monotonic()
    ident, _session, texte = consulter(prompt, timeout=60)
    return dict(instance=ident, entree=prompt, caracteres=len(prompt),
                sortie=texte, secondes=round(time.monotonic() - debut, 3))


def _entree(messages):
    return "\n".join(f"{m.get('role', '?')}: {m.get('content', '')}"
                     for m in messages)


def _retenus(sortie, attendu):
    if not sortie.startswith("FIN:"):
        return -1
    parties = sortie[4:].strip().split("|")
    if len(parties) != 3:
        return -1
    return sum(p.strip() == a for p, a in zip(parties, attendu))


def _bras(consulter_appel, fil, attendu, variante):
    messages = [_msg("system", SYSTEME), *fil, _msg("user", QUESTION)]
    resultat = Retrait(seuil=2000, garder=2).retirer(messages)
    appel_resume = None
    retenus = resultat.messages
    if variante:
        appel_resume = consulter_appel(
            "Résume fidèlement ces échanges. Garde toutes les valeurs, "
            "corrections et consignes, sans en inventer. "
            "Réponds uniquement le résumé.\n"
            + _entree(resultat.jetes_messages))
        retenus = ([retenus[0]] + [_msg(
            "user", "Résumé des échanges précédents : " + appel_resume["sortie"])]
            + retenus[1:])
    appel = consulter_appel(_entree(retenus))
    mesure = dict(retenus=_retenus(appel["sortie"], attendu),
                  appels=2 if variante else 1,
                  caracteres=appel["caracteres"],
                  secondes=appel["secondes"]
                  + (appel_resume["secondes"] if appel_resume else 0))
    bras = dict(instance=appel["instance"], entree=appel["entree"],
                sortie=appel["sortie"], mesure=mesure)
    if appel_resume:
        bras["resume"] = appel_resume
    return bras


def comparer(sortie, protocole):
    commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], text=True).strip()
    meta = dict(question="Q-G008", commit=commit,
                protocole=hashlib.sha256(Path(protocole).read_bytes()).hexdigest(),
                modele=PROVIDER + "/" + MODEL)
    with Path(sortie).open("x", encoding="utf-8") as trace:
        trace.write(json.dumps(meta, ensure_ascii=False) + "\n")
        for nom, fil, attendu in TACHES:
            ligne = dict(tache=nom)
            for cle, variante in (("temoin", False), ("variante", True)):
                try:
                    ligne[cle] = _bras(_appeler, fil, attendu, variante)
                except Exception as exc:  # une erreur invalide la série
                    ligne[cle] = dict(instance="", entree="", sortie="",
                                      mesure=None, erreur=type(exc).__name__)
                    raise
            trace.write(json.dumps(ligne, ensure_ascii=False) + "\n")
            trace.flush()


if __name__ == "__main__":
    comparer(sys.argv[3], sys.argv[2])
