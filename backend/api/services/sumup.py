"""Adaptateur SumUp par appels HTTP directs : transactions récentes → Paiement (solde sur place,
moyen « terminal »), puis rapprochement. Clé d'API personnelle du professionnel."""
import logging
from datetime import datetime, timedelta
from decimal import Decimal

import requests
from django.db import IntegrityError, transaction
from django.utils import timezone

from ..models import Connexion, Paiement
from . import paiements as svc_paiements

logger = logging.getLogger(__name__)
API = 'https://api.sumup.com/v0.1'
_TIMEOUT = 20

MSG = {
    'cle_absente': 'Renseignez la clé d’API SumUp.',
    'cle_refusee': 'SumUp refuse la clé d’API : vérifiez-la ou créez-en une nouvelle.',
    'indisponible': 'SumUp ne répond pas. Réessayez plus tard.',
}


class ErreurSumup(Exception):
    def __init__(self, cle: str):
        super().__init__(MSG[cle])
        self.cle, self.message = cle, MSG[cle]


def appel(cle: str, chemin: str, params=None) -> dict | list:
    if not cle:
        raise ErreurSumup('cle_absente')
    try:
        resp = requests.get(f'{API}{chemin}', params=params or {}, timeout=_TIMEOUT,
                            headers={'Authorization': f'Bearer {cle}'})
    except requests.RequestException:
        raise ErreurSumup('indisponible') from None
    if resp.status_code in (401, 403):
        raise ErreurSumup('cle_refusee')
    if resp.status_code != 200:
        logger.warning('SumUp : réponse HTTP %s.', resp.status_code)
        raise ErreurSumup('indisponible')
    return resp.json()


def tester(connexion: Connexion) -> str:
    appel(connexion.secret('cle_api'), '/me')
    return 'Connexion vérifiée : SumUp accepte la clé.'


def ecrire_transaction(connexion: Connexion, t: dict) -> Paiement | None:
    if str(t.get('status', '')).upper() != 'SUCCESSFUL' or str(t.get('type', 'PAYMENT')).upper() != 'PAYMENT':
        return None
    ident = str(t.get('id') or t.get('transaction_code') or '')[:255]
    if not ident:
        return None
    owner = connexion.owner_email
    if Paiement.objects.filter(owner_email=owner, source='sumup', identifiant_externe=ident).exists():
        return None
    try:
        quand = datetime.fromisoformat(str(t.get('timestamp')).replace('Z', '+00:00'))
    except ValueError:
        quand = timezone.now()
    libelle = ' '.join(str(t.get(k) or '') for k in ('product_summary', 'description')).strip()
    try:
        with transaction.atomic():
            p = svc_paiements.enregistrer(
                owner, source='sumup', identifiant_externe=ident, nature='solde', moyen='terminal',
                montant_brut=Decimal(str(t.get('amount') or 0)), devise=str(t.get('currency') or 'EUR').upper()[:3],
                date_encaissement=quand, libelle=libelle[:500],
                metadonnees_brutes={'transaction_code': t.get('transaction_code', ''), 'description': libelle[:500],
                                    'frais_inconnus': True})
    except IntegrityError:
        return None
    from .. import taches
    transaction.on_commit(lambda: taches.lancer_si_libre('rapprocher', p.pk, owner))
    return p


def importer_depuis(connexion: Connexion, depuis: datetime) -> int:
    cle = connexion.secret('cle_api')
    params = {'oldest_time': depuis.isoformat(), 'limit': 100, 'order': 'ascending'}
    n = 0
    for _ in range(100):  # pages : 10 000 transactions au plus par passage
        data = appel(cle, '/me/transactions/history', params)
        items = data.get('items', []) if isinstance(data, dict) else data
        for t in items:
            if ecrire_transaction(connexion, t) is not None:
                n += 1
        suivant = next((lien for lien in (data.get('links') or []) if lien.get('rel') == 'next'), None) \
            if isinstance(data, dict) else None
        if not suivant or not items:
            break
        params = dict(p.split('=', 1) for p in str(suivant.get('href', '')).split('&') if '=' in p) or None
        if not params:
            break
    return n


def lecteur(connexion: Connexion, reprise: bool = False):
    if reprise:
        depuis = timezone.now() - timedelta(days=365)
    elif connexion.derniere_synchro is None:
        depuis = timezone.now() - timedelta(days=2)
    else:
        depuis = connexion.derniere_synchro - timedelta(hours=1)
    return lambda: importer_depuis(connexion, depuis)
