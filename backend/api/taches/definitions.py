"""Déclaration des tâches de fond. Chaque lot ajoute les siennes ici."""
from . import tache


@tache('rapprocher', one_per='Paiement')
def rapprocher(t):
    """Après chaque paiement entrant (webhook, synchro, saisie, import) : ordre de rapprochement
    (lien, saisie depuis le RDV, code de référence, score) → affectations ou suggestions."""
    from ..models import Paiement
    from ..services.paiements import rapprocher as faire
    p = Paiement.objects.filter(pk=t.objet_id).first()
    if p is not None:
        faire(p)
