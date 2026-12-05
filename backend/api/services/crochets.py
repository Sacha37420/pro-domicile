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

# ── Rendez-vous (lot 3) : les lots paiements, stock, bons, factures, trajets s'y branchent ──
# fn(rdv) -> Decimal : avance déjà payée (paiements affectés en avance).
AVANCE_PAYEE: list = []
# fn(rdv) -> Decimal : paiements affectés au RDV hors avance.
PAYE_RDV: list = []
# fn(rdv, donnees: dict) : complète l'écran de clôture (sorties_stock, paiements_candidats, bons…).
CLOTURE_PREPARER: list = []
# fn(rdv, corps: dict, resultat: dict, acces) : effets de la clôture, dans la même transaction
# (sorties de stock, paiement saisi ou rattaché, bons utilisés, facture → resultat['facture']).
CLOTURE_EFFETS: list = []
# fn(rdv, acces) : effets d'une réouverture (mouvements de stock inverses…).
REOUVERTURE_EFFETS: list = []
# fn(rdv, corps: dict, acces) : effets d'une annulation (Annulation…).
ANNULATION_EFFETS: list = []
# fn(owner_email, jour: date) -> Decimal : encaissé ce jour-là.
ENCAISSE_JOUR: list = []
# fn(owner_email, jour: date, rdvs: list) -> dict(km, minutes_route, trajets={rdv_id: {...}}).
TOURNEE: list = []

# ── Imports (lot 6) ──
# fn(owner_email, depuis: datetime) -> list[(titre, duree_minutes, debut)] | None (None : aucun agenda relié)
# (source d'import « historique_agenda » ; le lot agenda s'y inscrit).
EVENEMENTS_AGENDA: list = []

# ── Stock (lot 9) ──
# fn(prestation, minutes) -> Decimal | None : coût du temps d'une prestation (le lot charges s'y inscrit).
COUT_TEMPS: list = []

# ── Déplacements (lot 10) ──
# fn(trajet) -> Decimal : coût de risque attendu d'un trajet (le lot risques s'y inscrit).
COUT_RISQUE: list = []
# fn(trajet) -> bool : trajet du lendemain d'une soirée (le lot risques s'y inscrit).
LENDEMAIN_DE_SOIREE: list = []
# fn(profil, avant: dict) : après l'enregistrement du profil (géocodage de l'adresse de départ…).
PROFIL_ENREGISTRE: list = []
