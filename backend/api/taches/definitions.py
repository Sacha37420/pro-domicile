"""Déclaration des tâches de fond. Chaque lot ajoute les siennes ici."""
from . import ErreurLisible, tache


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


@tache('sync_agendas', one_per='Connexion', every=900)
def sync_agendas(t):
    """Planifiée (sans objet) : met en file une synchro par connexion iCal (Planity, Treatwell, iCal).
    Avec objet : lit l'agenda iCal de cette connexion et importe ses événements. Google ne se lit
    qu'au nom de l'utilisateur, dans sa requête (DECISIONS.md, D3) : pas ici."""
    from ..models import Connexion
    from ..services import agenda
    from . import lancer_si_libre
    if t.objet_id is None:
        for c in Connexion.objects.filter(type__categorie='agenda', type__statut='disponible').exclude(
                type__slug__in=agenda.CONNECTEURS_OAUTH + ('outlook',)).exclude(url_ical_chiffree='').select_related('type'):
            lancer_si_libre('sync_agendas', c.pk, c.owner_email)
        return
    c = Connexion.objects.filter(pk=t.objet_id).select_related('type').first()
    if c is None or c.type.slug in agenda.CONNECTEURS_OAUTH:
        return
    try:
        agenda.executer(c, 'synchro', agenda.lecteur(c))
    except agenda.ErreurAgenda as exc:
        raise ErreurLisible(exc.message) from None


@tache('reprise_historique', one_per='Connexion')
def reprise_historique(t):
    """Reprise des 12 derniers mois d'un agenda iCal (Google : dans la requête de l'utilisateur)."""
    from ..models import Connexion
    from ..services import agenda
    c = Connexion.objects.filter(pk=t.objet_id).select_related('type').first()
    if c is None or c.type.slug in agenda.CONNECTEURS_OAUTH:
        return
    try:
        agenda.executer(c, 'reprise_historique', agenda.lecteur(c, reprise=True))
    except agenda.ErreurAgenda as exc:
        raise ErreurLisible(exc.message) from None
