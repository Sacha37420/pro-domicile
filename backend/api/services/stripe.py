"""Adaptateur Stripe par appels HTTP directs (pas de SDK) : signature des webhooks, conversion
d'un paiement Stripe en Paiement (frais compris), remboursements, reprise et rattrapage.

- Signature : en-tête `Stripe-Signature` (t=…, v1=…), HMAC-SHA256 de « t.corps » avec le secret
  de webhook de LA connexion ; tolérance de 5 minutes.
- Jamais de donnée de carte gardée : seuls montant, frais, date, nom et email du payeur, libellé,
  identifiants et métadonnées utiles au rapprochement.
- Aucune exception `requests` n'est renvoyée ni journalisée (messages fixes).
"""
import hashlib
import hmac
import logging
import time
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal

import requests
from django.db import IntegrityError, transaction
from django.utils import timezone

from ..models import Connexion, EvenementWebhook, LienPaiement, Paiement, ProfilPro
from . import paiements as svc_paiements

logger = logging.getLogger(__name__)
API = 'https://api.stripe.com/v1'
TOLERANCE = 300
_TIMEOUT = 20
CENT = Decimal(100)
TYPES_TRAITES = ('checkout.session.completed', 'charge.succeeded', 'charge.refunded')
NATURES_DECLARABLES = ('bon_cadeau', 'acompte', 'arrhes', 'solde')

MSG = {
    'cle_absente': 'Renseignez la clé d’API Stripe (clé restreinte en lecture).',
    'cle_refusee': 'Stripe refuse la clé d’API : vérifiez-la (clé secrète ou restreinte, en lecture).',
    'indisponible': 'Stripe ne répond pas. Réessayez plus tard.',
    'droits_insuffisants': ('La clé Stripe ne permet pas de créer de lien de paiement : ajoutez à votre clé restreinte '
                            'l’écriture sur « Prices » et « Payment Links » (Réglages › Connexions).'),
}


class ErreurStripe(Exception):
    def __init__(self, cle: str):
        super().__init__(MSG[cle])
        self.cle, self.message = cle, MSG[cle]


class SignatureInvalide(Exception):
    pass


# ── Signature ────────────────────────────────────────────────────────────────
def signer(corps: bytes, secret: str, t: int | None = None) -> str:
    """En-tête Stripe-Signature (utilisé par les tests et pour documenter le calcul)."""
    t = t or int(time.time())
    sig = hmac.new(secret.encode(), f'{t}.'.encode() + corps, hashlib.sha256).hexdigest()
    return f't={t},v1={sig}'


def verifier_signature(corps: bytes, entete: str, secret: str, maintenant: float | None = None) -> None:
    if not secret or not entete:
        raise SignatureInvalide()
    morceaux = [p.split('=', 1) for p in entete.split(',') if '=' in p]
    ts = [v for k, v in morceaux if k.strip() == 't']
    signatures = [v.strip() for k, v in morceaux if k.strip() == 'v1']
    if not ts or not signatures or not ts[0].strip().isdigit():
        raise SignatureInvalide()
    t = int(ts[0])
    if abs((maintenant or time.time()) - t) > TOLERANCE:
        raise SignatureInvalide()
    attendu = hmac.new(secret.encode(), f'{t}.'.encode() + corps, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(attendu, s) for s in signatures):
        raise SignatureInvalide()


# ── API ──────────────────────────────────────────────────────────────────────
def appel(cle: str, chemin: str, params=None) -> dict:
    if not cle:
        raise ErreurStripe('cle_absente')
    try:
        resp = requests.get(f'{API}{chemin}', params=params or {}, timeout=_TIMEOUT,
                            headers={'Authorization': f'Bearer {cle}'})
    except requests.RequestException:
        raise ErreurStripe('indisponible') from None
    if resp.status_code in (401, 403):
        raise ErreurStripe('cle_refusee')
    if resp.status_code != 200:
        logger.warning('Stripe : réponse HTTP %s.', resp.status_code)
        raise ErreurStripe('indisponible')
    return resp.json()


def ecrire(cle: str, chemin: str, donnees: dict, idempotence: str) -> dict:
    """POST vers l'API Stripe (création de prix et de lien de paiement). Message fixe en cas d'échec :
    jamais l'URL ni le corps de la réponse."""
    if not cle:
        raise ErreurStripe('cle_absente')
    try:
        resp = requests.post(f'{API}{chemin}', data=donnees, timeout=_TIMEOUT,
                             headers={'Authorization': f'Bearer {cle}', 'Idempotency-Key': idempotence})
    except requests.RequestException:
        raise ErreurStripe('indisponible') from None
    if resp.status_code == 401:
        raise ErreurStripe('cle_refusee')
    if resp.status_code == 403:
        raise ErreurStripe('droits_insuffisants')
    if resp.status_code != 200:
        logger.warning('Stripe : réponse HTTP %s à une écriture.', resp.status_code)
        raise ErreurStripe('indisponible')
    return resp.json()


def tester(connexion: Connexion) -> str:
    appel(connexion.secret('cle_api'), '/balance')
    return 'Connexion vérifiée : Stripe accepte la clé.'


# ── Conversion ───────────────────────────────────────────────────────────────
def _euros(centimes) -> Decimal:
    return (Decimal(int(centimes or 0)) / CENT).quantize(Decimal('0.01'))


def _date(ts) -> datetime:
    return datetime.fromtimestamp(int(ts), tz=dt_timezone.utc) if ts else timezone.now()


def frais_de(charge: dict) -> Decimal:
    bt = charge.get('balance_transaction')
    return _euros(bt.get('fee')) if isinstance(bt, dict) else Decimal('0')


def nature_declaree(connexion: Connexion, *cles) -> str | None:
    """Liens ou produits déclarés dans la connexion : {identifiant: bon_cadeau | acompte | arrhes | solde}."""
    declares = connexion.liens_stripe_declares or {}
    for c in cles:
        if c and declares.get(c) in NATURES_DECLARABLES:
            return declares[c]
    return None


def session_de(connexion: Connexion, payment_intent: str) -> dict | None:
    cle = connexion.secret('cle_api')
    if not cle or not payment_intent:
        return None
    try:
        data = appel(cle, '/checkout/sessions', {'payment_intent': payment_intent, 'expand[]': 'data.line_items'})
    except ErreurStripe:
        return None
    return (data.get('data') or [None])[0]


def charge_de(connexion: Connexion, payment_intent: str) -> dict | None:
    cle = connexion.secret('cle_api')
    if not cle or not payment_intent:
        return None
    try:
        pi = appel(cle, f'/payment_intents/{payment_intent}', {'expand[]': 'latest_charge.balance_transaction'})
    except ErreurStripe:
        return None
    ch = pi.get('latest_charge')
    return ch if isinstance(ch, dict) else None


def _champ_date_rdv(session: dict | None) -> str:
    for champ in (session or {}).get('custom_fields') or []:
        cle = f"{champ.get('key', '')} {(champ.get('label') or {}).get('custom', '')}".lower()
        if 'date' in cle:
            valeur = champ.get('text') or champ.get('dropdown') or champ.get('numeric') or {}
            return str(valeur.get('value') or '')[:40]
    return ''


def ecrire_paiement(connexion: Connexion, charge: dict | None, session: dict | None = None) -> Paiement | None:
    """Écrit le Paiement d'un paiement Stripe réussi (idempotent par payment_intent ou charge)."""
    from . import bons
    owner = connexion.owner_email
    charge = charge or {}
    pi = charge.get('payment_intent') or (session or {}).get('payment_intent') or ''
    if isinstance(pi, dict):
        pi = pi.get('id', '')
    ident = pi or charge.get('id') or (session or {}).get('id')
    if not ident:
        return None
    existant = Paiement.objects.filter(owner_email=owner, source='stripe', identifiant_externe=ident).first()
    if existant is not None:
        return existant
    if session is None and pi:
        session = session_de(connexion, pi)
    metadata = {**((session or {}).get('metadata') or {}), **(charge.get('metadata') or {})}
    details = (session or {}).get('customer_details') or {}
    facturation = charge.get('billing_details') or {}
    produits = [((li.get('price') or {}).get('product')) for li in ((session or {}).get('line_items') or {}).get('data', [])]
    declaree = nature_declaree(connexion, (session or {}).get('payment_link'), *produits)
    # Lien créé depuis un RDV (lot 14) : le RDV et la nature viennent du lien enregistré.
    lien = LienPaiement.objects.filter(owner_email=owner, identifiant_stripe=(session or {}).get('payment_link') or '-',
                                       ).first()
    if lien is not None:
        metadata.setdefault('rendez_vous_id', str(lien.rendez_vous_id))
        metadata.setdefault('nature', lien.nature)
    if metadata.get('nature') in dict(Paiement.NATURES):
        nature = metadata['nature']
    elif declaree == 'bon_cadeau':
        nature = 'vente_bon_cadeau'
    elif declaree:
        nature = declaree
    else:
        # Paiement en ligne sans déclaration : avance, de la nature par défaut du profil (D14).
        profil = ProfilPro.objects.filter(owner_email=owner).first()
        nature = profil.avance_nature_defaut if profil and profil.avance_nature_defaut else 'arrhes'
    montant = _euros(charge.get('amount') if charge else (session or {}).get('amount_total'))
    m = {k: v for k, v in metadata.items() if k in ('rendez_vous_id', 'rdv_id', 'description', 'note', 'code')}
    if _champ_date_rdv(session):
        m['date_rdv'] = _champ_date_rdv(session)
    if (session or {}).get('payment_link'):
        m['payment_link'] = session['payment_link']
    if charge.get('description'):
        m['description'] = str(charge['description'])[:500]
    if charge and not isinstance(charge.get('balance_transaction'), dict):
        m['frais_inconnus'] = True
    try:
        with transaction.atomic():
            p = svc_paiements.enregistrer(
                owner, source='stripe', identifiant_externe=ident[:255], nature=nature, moyen='carte_en_ligne',
                montant_brut=montant, frais_prestataire=frais_de(charge), devise=(charge.get('currency') or 'eur').upper()[:3],
                date_encaissement=_date(charge.get('created') or (session or {}).get('created')),
                libelle=str(charge.get('description') or metadata.get('description') or '')[:500],
                payeur_nom=(facturation.get('name') or details.get('name') or '')[:160],
                payeur_email=(facturation.get('email') or details.get('email') or charge.get('receipt_email') or '')[:254],
                metadonnees_brutes=m)
    except IntegrityError:
        return Paiement.objects.filter(owner_email=owner, source='stripe', identifiant_externe=ident).first()
    if nature == 'vente_bon_cadeau':
        bons.creer_depuis_vente(p, p.payeur_nom, p.payeur_email)  # jamais affecté à un RDV
    else:
        from .. import taches
        transaction.on_commit(lambda: taches.lancer_si_libre('rapprocher', p.pk, owner))
    return p


def ecrire_remboursements(connexion: Connexion, charge: dict) -> list[Paiement]:
    """Chaque remboursement → paiement de signe inverse (corrige le paiement d'origine)."""
    owner = connexion.owner_email
    pi = charge.get('payment_intent') or charge.get('id')
    origine = Paiement.objects.filter(owner_email=owner, source='stripe', identifiant_externe=pi).first()
    out = []
    for r in (charge.get('refunds') or {}).get('data', []):
        if r.get('status') not in (None, 'succeeded'):
            continue
        ident = f"refund-{r.get('id')}"
        if Paiement.objects.filter(owner_email=owner, source='stripe', identifiant_externe=ident).exists():
            continue
        out.append(svc_paiements.enregistrer(
            owner, source='stripe', identifiant_externe=ident, nature='remboursement', moyen='carte_en_ligne',
            montant_brut=-_euros(r.get('amount')), date_encaissement=_date(r.get('created')),
            libelle='Remboursement Stripe', payeur_nom=origine.payeur_nom if origine else '', corrige=origine,
            metadonnees_brutes={'remboursement_de': pi}))
    if origine is not None and charge.get('refunded'):
        Paiement.objects.filter(pk=origine.pk).update(statut='rembourse')
    return out


# ── Webhook ──────────────────────────────────────────────────────────────────
def traiter_evenement(connexion: Connexion, evt: dict) -> bool:
    """Rend False si l'événement était déjà reçu (idempotence), True sinon."""
    ident, type_ = str(evt.get('id') or '')[:255], str(evt.get('type') or '')[:120]
    if not ident:
        return False
    with transaction.atomic():
        try:
            with transaction.atomic():
                e = EvenementWebhook.objects.create(owner_email=connexion.owner_email, fournisseur='stripe',
                                                    identifiant_evenement=ident, type_evenement=type_,
                                                    recu_le=timezone.now())
        except IntegrityError:
            return False
        obj = (evt.get('data') or {}).get('object') or {}
        if type_ == 'checkout.session.completed' and obj.get('payment_status') == 'paid':
            ecrire_paiement(connexion, charge_de(connexion, obj.get('payment_intent')), session=obj)
        elif type_ == 'charge.succeeded':
            ecrire_paiement(connexion, obj)
        elif type_ == 'charge.refunded':
            ecrire_remboursements(connexion, obj)
        e.traite = type_ in TYPES_TRAITES
        e.save(update_fields=['traite'])
    return True


# ── Reprise et rattrapage ────────────────────────────────────────────────────
def importer_depuis(connexion: Connexion, depuis: datetime) -> int:
    """Liste les paiements réussis depuis `depuis` (rattrape ce que le webhook a manqué)."""
    cle = connexion.secret('cle_api')
    params = {'limit': 100, 'created[gte]': int(depuis.timestamp()), 'expand[]': 'data.balance_transaction'}
    n = 0
    while True:
        data = appel(cle, '/charges', params)
        for ch in data.get('data', []):
            if ch.get('status') == 'succeeded' and ch.get('paid'):
                avant = Paiement.objects.filter(owner_email=connexion.owner_email, source='stripe').count()
                ecrire_paiement(connexion, ch)
                if ch.get('refunds', {}).get('data'):
                    ecrire_remboursements(connexion, ch)
                n += Paiement.objects.filter(owner_email=connexion.owner_email, source='stripe').count() - avant
        if not data.get('has_more') or not data.get('data'):
            return n
        params['starting_after'] = data['data'][-1]['id']


def lecteur(connexion: Connexion, reprise: bool = False):
    if reprise:
        depuis = timezone.now() - timedelta(days=365)
    elif connexion.derniere_synchro is None:
        depuis = timezone.now() - timedelta(days=2)
    else:
        depuis = connexion.derniere_synchro - timedelta(hours=1)
    return lambda: importer_depuis(connexion, depuis)
