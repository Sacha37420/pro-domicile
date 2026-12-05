"""Bons cadeaux : création (code, PDF), utilisation sur un RDV (moyen de paiement, pas un
encaissement), statut, annulation avec remboursement, échéances. S'inscrit aux points d'extension
de la clôture AVANT les paiements (le reste à payer tient compte des bons)."""
import secrets
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .. import storage_client
from ..erreurs import Conflit
from ..models import BonCadeau, ProfilPro, RendezVous, UtilisationBon
from ..models.bons import ALPHABET_CODE
from . import a_traiter, crochets, pdf

ZERO = Decimal('0')
ALERTE_JOURS = 30


def nouveau_code(owner_email: str) -> str:
    for _ in range(20):
        code = ''.join(secrets.choice(ALPHABET_CODE) for _ in range(8))
        if not BonCadeau.objects.filter(owner_email=owner_email, code=code).exists():
            return code
    raise Conflit('Impossible de générer un code de bon unique : réessayez.')


def lignes_pdf(bon: BonCadeau) -> list[tuple[str, int, bool]]:
    profil = ProfilPro.objects.filter(owner_email=bon.owner_email).first()
    emetteur = (profil.raison_sociale if profil and profil.raison_sociale else '') or 'Votre professionnel'
    objet = (f'Prestation offerte : {bon.prestation_offerte.nom}' if bon.type == 'prestation' and bon.prestation_offerte
             else f'Valeur : {bon.montant_initial} €')
    lignes = [('Bon cadeau', 24, True), (emetteur, 12, False), ('', 12, False), (objet, 14, True),
              (f'Code : {bon.code}', 14, True)]
    if bon.beneficiaire_nom:
        lignes.append((f'Pour : {bon.beneficiaire_nom}', 12, False))
    lignes += [(f'Offert par : {bon.acheteur_nom}', 12, False),
               (f'Valable jusqu’au {bon.valable_jusqu_au:%d/%m/%Y}', 12, False)]
    return lignes


def deposer_pdf(bon: BonCadeau) -> str:
    """Dépose le PDF du bon dans storage ; rend un message lisible si storage ne répond pas."""
    try:
        bon.pdf = storage_client.deposer(bon.owner_email, f'bons/{bon.code}.pdf', pdf.document(lignes_pdf(bon)),
                                         'application/pdf')
        bon.save(update_fields=['pdf'])
        return ''
    except storage_client.StorageIndisponible as exc:
        return str(exc)


def recalculer_statut(bon: BonCadeau) -> BonCadeau:
    """actif / partiellement utilisé / utilisé selon les utilisations (états gelés exclus)."""
    if bon.statut in ('expire', 'annule'):
        return bon
    utilise = bon.utilise()
    nouveau = 'actif' if utilise == ZERO else ('utilise' if utilise >= bon.montant_initial else 'partiellement_utilise')
    if nouveau != bon.statut:
        bon.statut = nouveau
        bon.save(update_fields=['statut'])
    return bon


def verifier_utilisable(bon: BonCadeau, montant: Decimal, jour=None, sauf: UtilisationBon | None = None) -> None:
    jour = jour or timezone.localdate()
    if bon.statut not in BonCadeau.UTILISABLES and not (sauf and bon.statut == 'utilise'):
        raise Conflit(f'Ce bon est « {bon.get_statut_display().lower()} » : il ne peut plus être utilisé.',
                      statut=bon.statut)
    if bon.valable_jusqu_au < jour:
        raise Conflit(f'Ce bon a expiré le {bon.valable_jusqu_au:%d/%m/%Y}.')
    if montant <= ZERO:
        raise ValidationError({'montant_utilise': 'Le montant utilisé doit être positif.'})
    solde = bon.solde() + (sauf.montant_utilise if sauf else ZERO)
    if montant > solde:
        raise Conflit(f'Le bon {bon.code} n’a plus que {solde} € : on ne peut pas utiliser {montant} €.')


@transaction.atomic
def utiliser(bon: BonCadeau, rdv: RendezVous, montant: Decimal, jour=None) -> UtilisationBon:
    bon = BonCadeau.objects.select_for_update().get(pk=bon.pk)
    if rdv.owner_email != bon.owner_email:
        raise ValidationError({'rendez_vous': 'Rendez-vous introuvable.'})
    montant = Decimal(montant).quantize(Decimal('0.01'))
    verifier_utilisable(bon, montant, jour)
    u = UtilisationBon.objects.create(bon=bon, rendez_vous=rdv, montant_utilise=montant,
                                      date=jour or timezone.localdate())
    recalculer_statut(bon)
    return u


@transaction.atomic
def annuler(bon: BonCadeau) -> dict:
    """actif / partiellement utilisé → annulé ; le solde est remboursé (paiement de signe inverse)."""
    from .paiements import enregistrer
    bon = BonCadeau.objects.select_for_update().get(pk=bon.pk)
    if bon.statut not in BonCadeau.UTILISABLES:
        raise Conflit(f'Action impossible : le bon est « {bon.get_statut_display().lower()} ». '
                      'Seul un bon actif ou partiellement utilisé s’annule.', statut=bon.statut)
    solde = bon.solde()
    remboursement = None
    if solde > ZERO:
        vente = bon.paiement_vente
        remboursement = enregistrer(
            bon.owner_email, source=vente.source if vente else 'manuel', nature='remboursement',
            moyen=vente.moyen if vente else 'autre', montant_brut=-solde, date_encaissement=timezone.now(),
            libelle=f'Remboursement du bon cadeau {bon.code}', payeur_nom=bon.acheteur_nom[:160],
            payeur_email=bon.acheteur_email, corrige=vente, metadonnees_brutes={'bon_cadeau': bon.pk},
            identifiant_externe=f'remboursement-bon-{bon.pk}')
    bon.statut = 'annule'
    bon.save(update_fields=['statut'])
    return {'statut': bon.statut, 'remboursement': remboursement.pk if remboursement else None,
            'montant_rembourse': solde if remboursement else ZERO}


def creer_depuis_vente(paiement, nom_acheteur: str = '', email: str = '') -> BonCadeau:
    """Vente de bon cadeau reconnue (Stripe) : crée le bon, jamais d'affectation à un RDV."""
    profil = ProfilPro.objects.filter(owner_email=paiement.owner_email).first()
    jour = timezone.localdate(paiement.date_encaissement)
    bon = BonCadeau.objects.create(
        owner_email=paiement.owner_email, code=nouveau_code(paiement.owner_email),
        acheteur_nom=(nom_acheteur or paiement.payeur_nom or 'Acheteur')[:160], acheteur_email=email or paiement.payeur_email,
        montant_initial=paiement.montant_brut, vendu_le=jour, valable_jusqu_au=jour + timedelta(days=365),
        nature_tva=profil.bon_cadeau_nature_tva_defaut if profil else 'usages_multiples', origine='stripe',
        paiement_vente=paiement)
    transaction.on_commit(lambda: deposer_pdf(bon))
    return bon


# ── Échéances (tâche quotidienne) ────────────────────────────────────────────
def echeances(jour=None) -> dict:
    """Passe à « expiré » les bons échus non entièrement utilisés (le traitement TVA suit le profil :
    `traitement_tva_bon_expire`, lu par le bilan de TVA)."""
    jour = jour or timezone.localdate()
    n = BonCadeau.objects.filter(statut__in=BonCadeau.UTILISABLES, valable_jusqu_au__lt=jour).update(statut='expire')
    a_alerter = BonCadeau.objects.filter(statut__in=BonCadeau.UTILISABLES, valable_jusqu_au__gte=jour,
                                         valable_jusqu_au__lte=jour + timedelta(days=ALERTE_JOURS)).count()
    return {'expires': n, 'a_alerter': a_alerter}


@a_traiter.fournisseur
def bons_bientot_expires(owner_email, profil):
    jour = timezone.localdate()
    return [{'type': 'bon_bientot_expire', 'gravite': 'info',
             'texte': f'Bon cadeau {b.code} ({b.beneficiaire_nom or b.acheteur_nom}) : expire le '
                      f'{b.valable_jusqu_au:%d/%m/%Y}, reste {b.solde()} €.', 'lien': '/encaissements'}
            for b in BonCadeau.objects.filter(owner_email=owner_email, statut__in=BonCadeau.UTILISABLES,
                                              valable_jusqu_au__gte=jour,
                                              valable_jusqu_au__lte=jour + timedelta(days=ALERTE_JOURS))]


# ── RDV : points d'extension ─────────────────────────────────────────────────
def paye_par_bons(rdv: RendezVous) -> Decimal:
    return rdv.bons_utilises.aggregate(s=Sum('montant_utilise'))['s'] or ZERO


def bons_utilisables(rdv: RendezVous, donnees: dict) -> None:
    jour = timezone.localdate()
    donnees['bons'] = [{'id': b.pk, 'code': b.code, 'beneficiaire_nom': b.beneficiaire_nom, 'acheteur_nom': b.acheteur_nom,
                        'solde': b.solde(), 'valable_jusqu_au': b.valable_jusqu_au, 'type': b.type,
                        'prestation_offerte': b.prestation_offerte_id}
                       for b in BonCadeau.objects.filter(owner_email=rdv.owner_email, statut__in=BonCadeau.UTILISABLES,
                                                         valable_jusqu_au__gte=jour)[:100]]


def effets_cloture(rdv: RendezVous, corps: dict, resultat: dict, acces) -> None:
    """`bons` : [{bon, montant}] — utilisés comme moyen de paiement du RDV, dans le geste de clôture."""
    bons = corps.get('bons') or []
    if not isinstance(bons, list):
        raise ValidationError({'bons': 'Attendu : la liste des bons utilisés ({bon, montant}).'})
    from .rdv import reste_a_payer
    faits = []
    for item in bons:
        if not isinstance(item, dict) or not item.get('bon'):
            raise ValidationError({'bons': 'Chaque bon indique son identifiant (bon) et son montant.'})
        bon = BonCadeau.objects.filter(pk=item['bon'], owner_email=rdv.owner_email).first()
        if bon is None:
            raise ValidationError({'bons': 'Bon cadeau introuvable.'})
        try:
            montant = Decimal(str(item.get('montant') or min(bon.solde(), reste_a_payer(rdv))))
        except Exception:
            raise ValidationError({'bons': 'Montant du bon invalide.'})
        faits.append(utiliser(bon, rdv, montant).pk)
    if faits:
        resultat['bons'] = faits


def bons_de_la_prestation(prestation) -> list[str]:
    """Une prestation offerte par un bon « prestation » ne se supprime pas (archivez-la)."""
    return [f'bon cadeau {b.code}' for b in prestation.bons_cadeaux.filter(type='prestation')]


crochets.UTILISATIONS_PRESTATION.append(bons_de_la_prestation)
crochets.PAYE_RDV.append(paye_par_bons)
crochets.CLOTURE_PREPARER.append(bons_utilisables)
crochets.CLOTURE_EFFETS.append(effets_cloture)
