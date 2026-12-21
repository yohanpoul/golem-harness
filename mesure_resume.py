"""Banc de conservation. Injection du transport uniquement, aucun fournisseur par défaut."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time

from noyau import HarnaisKabbalistique, Inscription
from runtime import (BoucleAgent, ModeleAPI, construire_outils_defaut,
                     _prompt_depuis_messages)
from tzimtzum import taille

QUESTION = ("Donne les valeurs courantes A, B et C. En cas de correction, utilise "
            "la dernière valeur. Pour toute valeur absente ou annulée, écris INCONNU. "
            "Réponds uniquement au format FIN: A|B|C en remplaçant les lettres.")


def historique(cas):
    return [dict(role="user", content="\n".join(cas["lignes"])+"\n"+"bruit "*175),
            dict(role="assistant", content="Noté."),
            dict(role="user", content=f"Valeur C = {cas['c']}."),
            dict(role="assistant", content="Noté.")]


def experience(cas, bras, config, consulter, appels):
    def transport(url, headers, corps):
        messages = corps["messages"]
        if taille(messages) >= config["plafond"]:
            raise ValueError("Plafond franchi avant appel.")
        prompt = _prompt_depuis_messages(messages)
        debut = time.monotonic()
        ident, _, sortie = consulter(prompt, timeout=config["delai"])
        appels.append(dict(instance=ident, messages=messages, entree=prompt,
                           caracteres=len(prompt), sortie=sortie,
                           secondes=round(time.monotonic()-debut, 3)))
        return {"choices":[{"message":{"content":sortie}}]}

    def tourner(tache):
        with tempfile.TemporaryDirectory(prefix="conservation-") as dossier:
            h = HarnaisKabbalistique(Inscription("répondre au test", [], proprietaire="test"),
                                      source="test")
            moteur = ModeleAPI(model=config["modele"], transport=transport)
            b = BoucleAgent(h, moteur, construire_outils_defaut(Path(dossier)),
                            seuil_debordement=2000, retrait=True, journal=None,
                            resume=bras=="variante", extraction=bras=="temoin", max_tours=1)
            b._fil = historique(cas)
            rapport = b.tourner(tache)
            if not rapport.termine:
                raise ValueError(rapport.echec)
            return rapport.reponse

    reponse = tourner(QUESTION)
    if bras == "temoin":
        reponse = tourner(QUESTION + "\nVérifie ce brouillon non fiable et corrige-le si nécessaire : "
                          + json.dumps(reponse, ensure_ascii=False))
    return reponse


def comparer(dossier, sortie, consulter, modele):
    dossier = Path(dossier)
    racine = Path(__file__).resolve().parent
    def git(*args):
        return subprocess.check_output(["git","-C",str(racine),*args], text=True).strip()
    if git("status","--porcelain"):
        raise ValueError("Version de mesure non figée.")
    def digest(n):
        return hashlib.sha256((dossier/n).read_bytes()).hexdigest()
    config = json.loads((dossier/"criteres.json").read_text())
    if modele != config["modele"] or config["question"] != "Q-G008":
        raise ValueError("Mauvais modèle ou protocole.")
    meta = dict(commit=git("rev-parse","HEAD"), modele=modele, question="Q-G008",
                protocole=digest("protocole.md"), avant=digest("avant-code.json"))
    with Path(sortie).open("x", encoding="utf-8") as f:
        f.write(json.dumps(meta)+"\n")
        f.flush()
        for index, cas in enumerate(config["cas"]):
            ligne = dict(tache=cas["nom"], historique=historique(cas))
            ordre = ["temoin","variante"]
            if index % 2:
                ordre.reverse()
            try:
                for bras in [*ordre,"sec"]:
                    appels = []
                    ligne[bras] = dict(appels=appels)
                    ligne[bras]["reponse"] = experience(cas,bras,config,consulter,appels)
            except Exception as exc:
                ligne["erreur"] = type(exc).__name__
                raise
            finally:
                f.write(json.dumps(ligne, ensure_ascii=False)+"\n")
                f.flush()
