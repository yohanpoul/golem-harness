"""Tester un marquage calculé à partir de révisions déjà visibles, sur fil figé."""
from noyau import HarnaisKabbalistique, Inscription
from runtime import BoucleAgent, ModeleAPI, Outils


REGLE = ("Les entrées du dossier peuvent arriver dans le désordre. "
         "Seule la plus grande révision fait foi.")
MARQUE = "ENTRÉE RÉCENTE : "


def historique(cas, bras):
    if bras not in ("temoin", "variante"):
        raise ValueError("Méthode inconnue.")
    faits = cas["faits"]
    revisions = [f["revision"] for f in faits]
    if (not revisions or len(set(revisions)) != len(revisions)
            or any(type(r) is not int or r < 1 for r in revisions)):
        raise ValueError("Révisions invalides ou ambiguës.")
    fil = []
    for fait in faits:
        texte = (f"Révision {fait['revision']}. Lettre du dossier : {fait['lettre']}. "
                 f"Nombre du dossier : {fait['nombre']}.")
        if bras == "variante" and fait["revision"] == max(revisions):
            texte = MARQUE + texte
        fil.extend([{"role": "user", "content": texte},
                    {"role": "assistant", "content": "Noté."}])
    return fil


def boucle(cas, bras, modele):
    h = HarnaisKabbalistique(Inscription(REGLE, [], proprietaire="test"), source="test")
    b = BoucleAgent(h, modele, Outils(), seuil_debordement=20000,
                    retrait=False, journal=None, max_tours=1)
    b._fil = historique(cas, bras)
    return b


def executer(cas, bras, envoyer):
    def transport(url, headers, corps):
        sortie = envoyer(corps["messages"])
        return {"choices": [{"message": {"content": sortie}}]}

    modele = ModeleAPI(model="test", transport=transport)
    return boucle(cas, bras, modele).tourner(cas["question"])
