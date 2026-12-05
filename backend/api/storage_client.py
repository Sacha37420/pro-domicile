"""Client du service `storage` du lab, par le compte de service de l'app (DECISIONS.md, D4).

Un partage par professionnel, nommé `pro-domicile-<empreinte de son email>` : le compte de
service `pro-domicile-admin` y lit et écrit (préfixe déclaré côté storage par
`KEYCLOAK_SERVICE_WRITE_PREFIXES`). Les droits fins (qui lit quel fichier) sont décidés par l'app
avant tout appel ; le modèle ne garde que le chemin.

Une exception `requests` porte l'URL demandée : elle n'est jamais renvoyée ni journalisée. Toute
erreur devient `StorageIndisponible` avec un message fixe et lisible.
"""
from __future__ import annotations

import hashlib
import logging
import time

import requests
from django.conf import settings

logger = logging.getLogger(__name__)
_TIMEOUT = 15

MSG_NON_CONFIGURE = ("Le stockage des fichiers n'est pas encore configuré pour cette app "
                     "(compte de service du lab).")
MSG_INDISPONIBLE = 'Le service de stockage des fichiers ne répond pas. Réessayez plus tard.'
MSG_REFUSE = 'Le service de stockage a refusé le fichier.'
MSG_INTROUVABLE = 'Fichier introuvable dans le stockage.'


class StorageIndisponible(Exception):
    """Erreur de stockage, au message fixe et montrable."""


_jeton: dict[str, float | str] = {'valeur': '', 'expire': 0.0}


def espace(owner_email: str) -> str:
    """Nom du partage d'un professionnel (slug storage : minuscules, chiffres, tirets)."""
    empreinte = hashlib.sha256(owner_email.strip().lower().encode()).hexdigest()[:20]
    return f'{settings.STORAGE_PREFIXE}{empreinte}'


def _token() -> str:
    maintenant = time.time()
    if _jeton['valeur'] and float(_jeton['expire']) > maintenant + 5:
        return str(_jeton['valeur'])
    client_id, secret = settings.KEYCLOAK_ADMIN_CLIENT_ID, settings.KEYCLOAK_ADMIN_CLIENT_SECRET
    issuer = (settings.KEYCLOAK_ISSUER_URI or '').rstrip('/')
    if not client_id or not secret or '/realms/' not in issuer:
        raise StorageIndisponible(MSG_NON_CONFIGURE)
    try:
        resp = requests.post(f'{issuer}/protocol/openid-connect/token',
                             data={'grant_type': 'client_credentials', 'client_id': client_id,
                                   'client_secret': secret}, timeout=_TIMEOUT)
    except requests.RequestException:
        raise StorageIndisponible(MSG_INDISPONIBLE) from None
    if resp.status_code != 200:
        logger.warning('storage : jeton du compte de service refusé (HTTP %s).', resp.status_code)
        raise StorageIndisponible(MSG_NON_CONFIGURE)
    data = resp.json()
    _jeton['valeur'] = data['access_token']
    _jeton['expire'] = maintenant + int(data.get('expires_in', 60))
    return str(_jeton['valeur'])


def _url(owner_email: str, chemin: str = '') -> str:
    base = f"{settings.STORAGE_INTERNAL_URL.rstrip('/')}/api/files/{espace(owner_email)}/"
    return f'{base}content/{chemin}' if chemin else base


def deposer(owner_email: str, chemin: str, contenu: bytes, content_type: str) -> str:
    """Dépose (ou remplace) un fichier ; rend le chemin à garder dans le modèle."""
    try:
        resp = requests.post(_url(owner_email), headers={'Authorization': f'Bearer {_token()}'},
                             data={'relative_path': chemin},
                             files={'file': (chemin.rsplit('/', 1)[-1], contenu, content_type)},
                             timeout=_TIMEOUT)
    except requests.RequestException:
        raise StorageIndisponible(MSG_INDISPONIBLE) from None
    if resp.status_code == 403:
        raise StorageIndisponible(MSG_NON_CONFIGURE)
    if resp.status_code != 201:
        logger.warning('storage : dépôt refusé (HTTP %s).', resp.status_code)
        raise StorageIndisponible(MSG_REFUSE)
    return chemin


def lire(owner_email: str, chemin: str) -> tuple[bytes, str]:
    """Rend (octets, type) d'un fichier du professionnel."""
    try:
        resp = requests.get(_url(owner_email, chemin), headers={'Authorization': f'Bearer {_token()}'},
                            timeout=_TIMEOUT)
    except requests.RequestException:
        raise StorageIndisponible(MSG_INDISPONIBLE) from None
    if resp.status_code == 404:
        raise StorageIndisponible(MSG_INTROUVABLE)
    if resp.status_code != 200:
        raise StorageIndisponible(MSG_INDISPONIBLE)
    return resp.content, resp.headers.get('Content-Type', 'application/octet-stream')


def supprimer(owner_email: str, chemin: str) -> None:
    try:
        resp = requests.delete(_url(owner_email, chemin), headers={'Authorization': f'Bearer {_token()}'},
                               timeout=_TIMEOUT)
    except requests.RequestException:
        raise StorageIndisponible(MSG_INDISPONIBLE) from None
    if resp.status_code not in (204, 404):
        raise StorageIndisponible(MSG_INDISPONIBLE)
