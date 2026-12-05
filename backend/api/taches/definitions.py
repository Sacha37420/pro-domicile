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


@tache('calculer_trajets', one_per='RendezVous')
def calculer_trajets(t):
    """Après création, déplacement ou annulation d'un RDV (ou recalcul demandé) : recalcule la tournée
    du ou des jours concernés — km et durée par l'itinéraire IGN, coût certain, coût de risque.
    Ne touche pas aux trajets des RDV clôturés."""
    from datetime import date
    from ..models import RendezVous
    from ..services import deplacements as svc
    from django.utils import timezone
    jours = {date.fromisoformat(d) for d in (t.parametres or {}).get('dates', [])}
    owner = t.owner_email
    if t.objet_id is not None:
        rdv = RendezVous.objects.filter(pk=t.objet_id).first()
        if rdv is not None:
            owner = rdv.owner_email
            if not jours:
                jours = {timezone.localdate(rdv.debut)}
    try:
        for jour in sorted(jours):
            svc.calculer_journee(owner, jour)
    except svc.ErreurGeo as exc:
        raise ErreurLisible(str(exc))


@tache('calculer_trajets_du_jour', every=86400)
def calculer_trajets_du_jour(t):
    """Chaque matin : recalcule la tournée du jour de chaque professionnel ayant le module déplacements."""
    from django.utils import timezone
    from ..models import ProfilPro
    from ..services import deplacements as svc
    jour, echecs = timezone.localdate(), 0
    for profil in ProfilPro.objects.exclude(latitude_depart__isnull=True):
        if not profil.module_actif('deplacements') or not svc.rdvs_de_la_tournee(profil.owner_email, jour):
            continue
        try:
            svc.calculer_journee(profil.owner_email, jour)
        except svc.ErreurGeo:
            echecs += 1
    if echecs:
        raise ErreurLisible(f'{echecs} tournée(s) non calculée(s) : le service d’itinéraire de l’IGN n’a pas répondu.')


@tache('geocoder_adresse', one_per='AdresseClient')
def geocoder_adresse(t):
    """Géocode une adresse client (ou, avec `profil`, l'adresse de départ du profil) par la BAN ;
    en cas d'échec, message lisible et saisie manuelle possible."""
    from ..models import AdresseClient, ProfilPro
    from ..services import deplacements as svc
    try:
        if (t.parametres or {}).get('profil'):
            profil = ProfilPro.objects.filter(owner_email=t.owner_email).first()
            if profil is not None and profil.adresse_depart:
                svc.geocoder_depart(profil)
            return
        adresse = AdresseClient.objects.filter(pk=t.objet_id).first()
        if adresse is not None:
            svc.geocoder_adresse(adresse)
    except svc.ErreurGeo as exc:
        raise ErreurLisible(str(exc))


@tache('ouvrir_periodes_tva', every=86400)
def ouvrir_periodes_tva(t):
    """Chaque jour : crée la période de TVA ouverte suivante selon la périodicité de chaque profil au
    réel (module TVA actif). Les périodes échues à calculer ou déclarer sont signalées dans « À traiter »."""
    from ..models import ProfilPro
    from ..services import tva as svc
    crees, echecs = 0, 0
    for profil in ProfilPro.objects.exclude(regime_fiscal='franchise_tva'):
        try:
            crees += len(svc.ouvrir_periodes(profil))
        except Exception:  # noqa: BLE001 — une erreur d'un profil n'arrête pas les autres
            echecs += 1
    if echecs:
        raise ErreurLisible(f'{echecs} profil(s) sans période de TVA ouverte : ouvrez la page TVA pour la créer.')
    return {'periodes_creees': crees}


@tache('avances_non_payees', every=86400)
def avances_non_payees(t):
    """Chaque jour : recense, pour chaque professionnel, les avances demandées et non payées à moins de
    delai_relance_avance_heures du RDV. « À traiter » les montre à chaque lecture (avec le bouton de
    renvoi du lien) ; la tâche en garde le compte dans son message."""
    from ..models import ProfilPro
    from ..services.liens_paiement import avances_a_relancer
    total, echecs = 0, 0
    for profil in ProfilPro.objects.all():
        if not profil.module_actif('avances'):
            continue
        try:
            total += len(avances_a_relancer(profil.owner_email, profil))
        except Exception:  # noqa: BLE001 — un profil en erreur n'arrête pas les autres
            echecs += 1
    if echecs:
        raise ErreurLisible(f'{echecs} professionnel(s) dont les avances n’ont pas pu être relues : réessayez plus tard.')
    t.message = f'{total} avance(s) à relancer.'
    t.save(update_fields=['message'])
