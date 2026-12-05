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


@tache('analyser_import', one_per='Import')
def analyser_import(t):
    """Lit le fichier ou la source, détecte les colonnes, repère doublons et erreurs ; écrit l'aperçu
    et passe l'import à « à valider ». N'écrit aucune donnée métier."""
    from ..models import Import
    from ..services.imports import analyser
    imp = Import.objects.filter(pk=t.objet_id).first()
    if imp is not None and imp.statut == 'analyse':
        analyser(imp)
