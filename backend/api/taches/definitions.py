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
    """Reprise des 12 derniers mois : paiements (Stripe, SumUp) puis rapprochement, ou agenda
    iCal (Google : dans la requête de l'utilisateur)."""
    from ..models import Connexion
    from ..services import agenda, synchro
    c = Connexion.objects.filter(pk=t.objet_id).select_related('type').first()
    if c is None or c.type.slug in agenda.CONNECTEURS_OAUTH:
        return
    if synchro.lit_paiements(c):
        _synchro_paiements(c, 'reprise_historique', reprise=True)
        return
    try:
        agenda.executer(c, 'reprise_historique', agenda.lecteur(c, reprise=True))
    except agenda.ErreurAgenda as exc:
        raise ErreurLisible(exc.message) from None


def _synchro_paiements(c, type_, reprise=False):
    from ..services import synchro
    from ..services.stripe import ErreurStripe
    from ..services.sumup import ErreurSumup
    try:
        synchro.executer(c, type_, synchro.adaptateur(c).lecteur(c, reprise=reprise))
    except (ErreurStripe, ErreurSumup) as exc:
        raise ErreurLisible(exc.message) from None


def _planifier_par_connexion(nom, slug):
    from ..models import Connexion
    from . import lancer_si_libre
    for c in Connexion.objects.filter(type__slug=slug, type__statut='disponible').exclude(cle_api_chiffree=''):
        lancer_si_libre(nom, c.pk, c.owner_email)


def _synchro_une(t, nom, slug):
    from ..models import Connexion
    if t.objet_id is None:
        _planifier_par_connexion(nom, slug)
        return
    c = Connexion.objects.filter(pk=t.objet_id, type__slug=slug).select_related('type').first()
    if c is not None:
        _synchro_paiements(c, 'synchro')


@tache('sync_stripe', one_per='Connexion', every=3600)
def sync_stripe(t):
    """Planifiée : une synchro par connexion Stripe ; avec objet : rattrape les paiements et
    remboursements Stripe manqués par le webhook."""
    _synchro_une(t, 'sync_stripe', 'stripe')


@tache('sync_sumup', one_per='Connexion', every=900)
def sync_sumup(t):
    """Planifiée : une synchro par connexion SumUp ; avec objet : importe ses transactions récentes."""
    _synchro_une(t, 'sync_sumup', 'sumup')


@tache('bons_cadeaux_echeances', every=86400)
def bons_cadeaux_echeances(t):
    """Passe à « expiré » les bons échus ; les bons qui expirent dans 30 jours sont signalés dans
    « À traiter » (calculé à la lecture)."""
    from ..services.bons import echeances
    echeances()
