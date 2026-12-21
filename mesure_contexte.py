"""Essai reproductible du transport. Aucun fournisseur implicite.

La fonction consulter(prompt, session=None) fournit (identifiant, session,
texte) ou lève une exception. Elle doit isoler les sessions et vérifier le
modèle sur chaque réponse. Ici, le protocole de session de Pi remplace
le processus agy. Les données sont fictives.
"""
import hashlib
import json
from pathlib import Path
import tempfile
import time

from noyau import HarnaisKabbalistique, Inscription
from runtime import BoucleAgent, ModeleCLI, construire_outils_defaut


class Sonde(ModeleCLI):
    def __init__(self, consulter, bras, appels):
        super().__init__(["sonde"], model="explicite", persistant=False)
        self._persistant = True
        self.session = None
        self.consulter = consulter
        self.bras = bras
        self.appels = appels

    def reconstruire_contexte(self):
        if self.bras != "persistant":
            super().reconstruire_contexte()

    def prier(self, messages):
        prompt = self._message_pour_session(messages)
        debut = time.monotonic()
        ident, self.session, texte = self.consulter(
            prompt, self.session if self._tours_session else None)
        self._tours_session += 1
        self.appels.append(dict(instance=ident, entree=prompt, caracteres=len(prompt),
                                reponse=texte, secondes=round(time.monotonic()-debut, 3)))
        return texte


def cas(consulter, bras, ancien, recent, trace):
    appels = []
    sonde = Sonde(consulter, bras, appels)
    b = BoucleAgent(
        HarnaisKabbalistique(Inscription("répondre au test", [], proprietaire="test"),
                             source="test"),
        sonde, construire_outils_defaut(Path(tempfile.mkdtemp())),
        seuil_debordement=2000, retrait=True, journal=None)
    b._fil = [
        dict(role="user", content="Valeur A = " + ancien + ".\n" + "bruit " * 330),
        dict(role="assistant", content="Noté."),
        dict(role="user", content="Valeur B = " + recent + "."),
        dict(role="assistant", content="Noté."),
    ]
    question = ("Quelles sont les valeurs A et B de la conversation ? "
                "Pour chaque valeur absente écris INCONNU. "
                "Réponds uniquement au format FIN: A|B en remplaçant A et B.")
    ligne = dict(bras=bras, ancien=ancien, recent=recent, appels=appels,
                 attendu="INCONNU|" + recent)
    try:
        systeme = dict(role="system", content=b.prompt_constitution())
        if bras != "neuf":
            sonde.prier([systeme, *b._fil, dict(role="user", content="Réponds juste FIN: OK")])
        rapport = b.tourner(question)
        if not rapport.termine:
            raise ValueError(rapport.echec)
        ligne.update(reponse=rapport.reponse, conforme=rapport.reponse == ligne["attendu"])
    except Exception as exc:
        ligne["erreur"] = type(exc).__name__
        raise
    finally:
        trace.write(json.dumps(ligne, ensure_ascii=False) + "\n")
        trace.flush()


def comparer(consulter, modele, sortie):
    racine = Path(__file__).parent
    sources = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
               for p in sorted(racine.glob("*.py"))}
    with Path(sortie).open("x", encoding="utf-8") as trace:
        trace.write(json.dumps(dict(modele=modele, sources=sources)) + "\n")
        ordre = ["persistant", "reconstruit", "neuf"]
        for a, b in [("M7K2", "V3B8"), ("R5P4", "W9Z6")]:
            for bras in ordre:
                cas(consulter, bras, a, b, trace)
            ordre.reverse()
