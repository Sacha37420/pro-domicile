"""Points d'extension entre lots : un lot plus tardif y inscrit ses effets (ex. risques modèles à
la création du profil) sans que le socle dépende de lui."""
APRES_CREATION_PROFIL: list = []
# Vérifications avant suppression d'une prestation / variante / adresse / client : chaque fonction
# rend la liste (texte) de ce qui l'utilise.
UTILISATIONS_PRESTATION: list = []
UTILISATIONS_VARIANTE: list = []
UTILISATIONS_ADRESSE: list = []
# Effets d'un changement de prix quand les RDV futurs doivent suivre.
RDV_FUTURS_SUIVENT: list = []
