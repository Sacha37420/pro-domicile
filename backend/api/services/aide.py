"""Aide : complétude des guides de connecteur."""
from ..models.aide import SECTIONS_GUIDE

LIBELLES_SECTIONS = {
    'a_quoi_ca_sert': 'À quoi ça sert', 'avant_de_commencer': 'Avant de commencer', 'brancher': 'Brancher',
    'quoi_saisir_pour_l_affectation': "Quoi saisir pour l'affectation", 'verifier': 'Vérifier',
    'problemes_frequents': 'Problèmes fréquents',
}


def sections_manquantes(sections) -> list[str]:
    """Identifiants des sections obligatoires absentes ou vides dans une liste de sections."""
    pleines = {s.get('id') for s in (sections or []) if isinstance(s, dict) and str(s.get('contenu') or '').strip()}
    return [s for s in SECTIONS_GUIDE if s not in pleines]


def defauts_guide(guide) -> list[str]:
    """Ce qui empêche un connecteur d'être « disponible » avec ce guide (liste vide : rien)."""
    if guide is None:
        return ["le connecteur n'a pas de guide"]
    defauts = []
    if not guide.publie:
        defauts.append("le guide n'est pas publié")
    if guide.categorie != 'connecteur':
        defauts.append("le guide n'est pas dans la catégorie « connecteur »")
    manquantes = sections_manquantes(guide.sections)
    if manquantes:
        defauts.append('sections manquantes ou vides : ' + ', '.join(manquantes))
    return defauts
