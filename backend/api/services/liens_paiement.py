"""Liens de paiement Stripe créés depuis un RDV (avance ou solde) et relance des avances non payées.

Le lien porte l'identifiant et le code du RDV dans ses métadonnées (et celles du paiement) ; l'app
garde aussi l'identifiant du lien : le paiement reçu est affecté au RDV en lien direct, certain,
validé (règle « Liens de paiement générés depuis le RDV »). Lien Stripe « Payment Link » à usage
unique, avec la page de confirmation de Stripe : aucune page publique de l'app n'est nécessaire."""
import uuid
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from ..erreurs import Conflit
from ..lab_mail import LabMailError
from ..models import Connexion, LienPaiement, ProfilPro, RendezVous
from . import emails
from . import stripe as svc_stripe

ZERO = Decimal('0')
STATUTS_REFUSES = ('cloture', 'annule', 'non_honore', 'ignore')
NATURES = ('arrhes', 'acompte', 'solde')
TEXTES_NATURE = {
    'arrhes': ('Arrhes', 'Arrhes (art. 1590 du Code civil) : si vous annulez, elles restent acquises au professionnel ; '
                         's’il annule, il vous les rend au double.'),
    'acompte': ('Acompte', 'Acompte : premier versement d’un engagement ferme ; le solde reste dû à la prestation.'),
    'solde': ('Solde', 'Solde de la prestation, avance déjà versée déduite.'),
}
MSG_STRIPE_NON_CONNECTE = ('Stripe n’est pas connecté : reliez votre compte Stripe (Réglages › Connexions) pour créer des '
                           'liens de paiement.')


def connexion_stripe(owner_email: str):
    c = Connexion.objects.filter(owner_email=owner_email, type__slug='stripe').first()
    if c is None or c.etat != 'connectee' or not c.secret_renseigne('cle_api'):
        raise Conflit(MSG_STRIPE_NON_CONNECTE)
    return c


def montant_par_defaut(rdv: RendezVous, nature: str) -> Decimal:
    from .rdv import avance_payee, reste_a_payer
    if nature == 'solde':
        return reste_a_payer(rdv)
    return max(ZERO, rdv.avance_demandee - avance_payee(rdv))


def nature_par_defaut(rdv: RendezVous) -> str:
    if rdv.nature_avance in ('arrhes', 'acompte'):
        return rdv.nature_avance
    profil = ProfilPro.objects.filter(owner_email=rdv.owner_email).first()
    return profil.avance_nature_defaut if profil and profil.avance_nature_defaut in ('arrhes', 'acompte') else 'arrhes'


def _metadonnees(prefixe: str, rdv: RendezVous, nature: str) -> dict:
    return {f'{prefixe}[rendez_vous_id]': str(rdv.pk), f'{prefixe}[code]': rdv.code_reference,
            f'{prefixe}[nature]': nature}


def creer_lien(rdv: RendezVous, nature: str | None = None, montant=None, envoyer_email=False, request=None) -> dict:
    """POST /api/rdv/{id}/lien-paiement/ : refusé si le RDV est clôturé ou annulé, ou sans Stripe connecté.

    Le lien est validé en base avant l'envoi : si l'email échoue, il reste créé et rendu (`envoye_le`
    vide, raison dans `message`)."""
    lien = _creer(rdv, nature, montant, envoyer_email)
    avis = {}
    if envoyer_email:
        try:
            envoyer(lien, request)
        except LabMailError as exc:
            avis = emails.avis(exc)
    return {**reponse(lien), 'message': '', **avis}


@transaction.atomic
def _creer(rdv: RendezVous, nature, montant, envoyer_email) -> LienPaiement:
    from .rdv import reste_a_payer
    rdv = RendezVous.objects.select_for_update().select_related('client').get(pk=rdv.pk)
    if rdv.statut in STATUTS_REFUSES:
        raise Conflit(f'Ce RDV est « {rdv.get_statut_display().lower()} » : plus de lien de paiement possible.',
                      statut=rdv.statut)
    nature = nature or nature_par_defaut(rdv)
    if nature not in NATURES:
        raise ValidationError({'nature': 'Nature attendue : arrhes, acompte ou solde.'})
    if montant in (None, ''):
        montant = montant_par_defaut(rdv, nature)
    try:
        montant = Decimal(str(montant).replace(',', '.')).quantize(Decimal('0.01'))
    except Exception:  # noqa: BLE001 — saisie illisible : même message
        raise ValidationError({'montant': 'Montant attendu (en euros).'})
    if montant <= ZERO:
        raise ValidationError({'montant': 'Rien à payer : le montant doit être positif.'})
    if montant > reste_a_payer(rdv):
        raise ValidationError({'montant': f'Le montant dépasse le reste à payer du RDV ({reste_a_payer(rdv)} €).'})
    if envoyer_email and not rdv.client.email:
        raise ValidationError({'envoyer_email': 'Ce client n’a pas d’email : copiez le lien et envoyez-le autrement.'})
    connexion = connexion_stripe(rdv.owner_email)
    cle = connexion.secret('cle_api')
    titre, texte = TEXTES_NATURE[nature]
    quand = timezone.localtime(rdv.debut)
    nom = f'{titre} — RDV du {quand:%d/%m/%Y à %H:%M} (réf. {rdv.code_reference})'
    idem = uuid.uuid4().hex
    prix = svc_stripe.ecrire(cle, '/prices', {
        'currency': 'eur', 'unit_amount': str(int(montant * 100)), 'product_data[name]': nom[:250],
        'metadata[rendez_vous_id]': str(rdv.pk), 'metadata[code]': rdv.code_reference}, f'prix-{idem}')
    lien = svc_stripe.ecrire(cle, '/payment_links', {
        'line_items[0][price]': prix['id'], 'line_items[0][quantity]': '1',
        'restrictions[completed_sessions][limit]': '1',
        'after_completion[type]': 'hosted_confirmation',
        'after_completion[hosted_confirmation][custom_message]': f'Merci ! {texte}'[:500],
        'custom_text[submit][message]': texte[:1000],
        'payment_intent_data[description]': nom[:1000],
        **_metadonnees('metadata', rdv, nature), **_metadonnees('payment_intent_data[metadata]', rdv, nature),
    }, f'lien-{idem}')
    return LienPaiement.objects.create(owner_email=rdv.owner_email, rendez_vous=rdv, nature=nature, montant=montant,
                                       identifiant_stripe=str(lien['id'])[:255], url=lien['url'], cree_le=timezone.now())


def reponse(lien: LienPaiement) -> dict:
    return {'id': lien.pk, 'url': lien.url, 'nature': lien.nature, 'montant': lien.montant,
            'envoye_le': lien.envoye_le, 'cree_le': lien.cree_le}


def envoyer(lien: LienPaiement, request=None) -> None:
    """Envoie le lien au client par email. Un échec lève `LabMailError` et laisse `envoye_le` inchangé."""
    rdv = lien.rendez_vous
    if not rdv.client.email:
        raise ValidationError({'envoyer_email': 'Ce client n’a pas d’email : copiez le lien et envoyez-le autrement.'})
    profil = ProfilPro.objects.filter(owner_email=rdv.owner_email).first()
    titre, texte = TEXTES_NATURE[lien.nature]
    quand = timezone.localtime(rdv.debut)
    emails.envoyer_au_client(
        profil, rdv.owner_email, rdv.client.email, f'{titre} pour votre rendez-vous du {quand:%d/%m/%Y}',
        (f'Bonjour,\n\nVoici le lien pour régler {titre.lower()} de {lien.montant} € pour votre rendez-vous '
         f'du {quand:%d/%m/%Y à %H:%M} (référence {rdv.code_reference}) :\n{lien.url}\n\n{texte}\n\n'
         f'{(profil.raison_sociale if profil and profil.raison_sociale else "")}'), request)
    lien.envoye_le = timezone.now()
    lien.save(update_fields=['envoye_le'])


# ── Relance des avances non payées ───────────────────────────────────────────
def avances_a_relancer(owner_email: str, profil=None, maintenant=None) -> list[RendezVous]:
    """Avances demandées et non payées à moins de delai_relance_avance_heures du début du RDV."""
    from .rdv import avance_payee
    profil = profil if profil is not None else ProfilPro.objects.filter(owner_email=owner_email).first()
    delai = profil.delai_relance_avance_heures if profil else 48
    maintenant = maintenant or timezone.now()
    qs = (RendezVous.objects.filter(owner_email=owner_email, statut__in=['prevu', 'confirme'], avance_demandee__gt=0,
                                    debut__gt=maintenant, debut__lte=maintenant + timedelta(hours=delai))
          .select_related('client').order_by('debut'))
    return [r for r in qs if avance_payee(r) < r.avance_demandee]


def element_relance(r: RendezVous) -> dict:
    dernier = r.liens_paiement.exclude(nature='solde').first()
    return {'type': 'avance_non_payee', 'gravite': 'urgent', 'module': 'avances',
            'texte': f'Avance de {r.avance_demandee} € non payée pour le RDV du '
                     f'{timezone.localtime(r.debut):%d/%m à %H:%M} ({r.client}).', 'lien': f'/rdv/{r.pk}',
            'action': {'type': 'renvoyer_lien_paiement', 'rdv': r.pk, 'email_client': bool(r.client.email),
                       'lien_id': dernier.pk if dernier else None,
                       'dernier_envoi': dernier.envoye_le if dernier else None}}
