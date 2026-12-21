"""Contre-épreuve sur fil vide, sans drapeau ni modification du client livré."""
from noyau import HarnaisKabbalistique, Inscription
from runtime import BoucleAgent, ModeleAPI, Outils
from tzimtzum import Retrait


def portee(cas):
    champs = f"Préfixe = {cas['prefixe']}. Numéro = {cas['nombre']}."
    marge = "rubrique neutre " * 30
    if cas["paire"] == "conserve":
        return champs + " " + marge
    if cas["paire"] == "coupe":
        return marge + " " + champs
    raise ValueError("Position inconnue.")


class CoupeExperimentale(BoucleAgent):
    """Projection du préfixe pour une tâche unique, jamais en session persistante."""

    def prompt_constitution(self):
        texte = super().prompt_constitution()
        limite = Retrait(self.seuil_debordement).limite_utilisable
        reste = limite - len(self._tache_courante) - 1
        if self._fil or reste <= 0 or len(texte) <= reste:
            raise ValueError("Cas hors du domaine de la contre-épreuve.")
        return texte[:reste]


def boucle(cas, bras, modele, retrait=False):
    classe = {"temoin": BoucleAgent, "variante": CoupeExperimentale}[bras]
    mission = Inscription(portee(cas), [], proprietaire="test")
    h = HarnaisKabbalistique(mission, source="test")
    return classe(h, modele, Outils(), seuil_debordement=2000,
                  retrait=retrait, journal=None, max_tours=1)


def executer(cas, bras, envoyer):
    def transport(url, headers, corps):
        sortie = envoyer(corps["messages"])
        return {"choices": [{"message": {"content": sortie}}]}

    modele = ModeleAPI(model="test", transport=transport)
    return boucle(cas, bras, modele).tourner(cas["question"])
