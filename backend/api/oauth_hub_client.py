"""Client d'oauth-hub : jeton Google (ou Microsoft) **au nom de l'utilisateur connecté**, sur
présentation de son jeton Keycloak. L'app ne garde jamais le jeton amont (DECISIONS.md, D3).
Aucune exception `requests` n'est renvoyée ni journalisée (elle porte l'URL) : messages fixes."""
from __future__ import annotations

import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)
_TIMEOUT = 15

MSG_INDISPONIBLE = 'Le service de connexion aux agendas (oauth-hub) ne répond pas. Réessayez plus tard.'
MSG_NON_AUTORISEE = ('L’app n’est pas encore autorisée auprès du service de connexion aux agendas : '
                     'un administrateur du lab doit l’ajouter aux « Apps autorisées » d’oauth-hub.')
MSG_SITE_INACTIF = 'La connexion à ce compte (Google ou Microsoft) est désactivée côté lab pour le moment.'
MSG_SANS_JETON = 'Synchronisation Google impossible sans votre session : relancez-la depuis l’app.'


class OauthHubErreur(Exception):
    """Erreur au message fixe et montrable. `code` : `oauth_hub_indisponible` ou
    `oauth_hub_non_autorise` (refus 401/403 d'oauth-hub)."""

    def __init__(self, message: str, code: str = 'oauth_hub_indisponible'):
        super().__init__(message)
        self.code = code


class PasRelie(Exception):
    """L'utilisateur n'a pas encore relié son compte Google : `connect_url` le guide."""

    def __init__(self, connect_url: str = ''):
        super().__init__('Compte Google non relié.')
        self.connect_url = connect_url


def jeton_keycloak(request) -> str:
    entete = request.META.get('HTTP_AUTHORIZATION', '') if request is not None else ''
    return entete[7:] if entete.lower().startswith('bearer ') else ''


def _appel(chemin: str, jeton: str) -> dict:
    if not jeton:
        raise OauthHubErreur(MSG_SANS_JETON)
    base = (settings.OAUTH_HUB_URL or '').rstrip('/')
    if not base:
        raise OauthHubErreur(MSG_INDISPONIBLE)
    try:
        resp = requests.get(f'{base}{chemin}', headers={'Authorization': f'Bearer {jeton}'}, timeout=_TIMEOUT,
                            allow_redirects=False)
    except requests.RequestException:
        raise OauthHubErreur(MSG_INDISPONIBLE) from None
    if resp.status_code == 409:
        try:
            raise PasRelie(resp.json().get('connect_url', ''))
        except ValueError:
            raise PasRelie('') from None
    if resp.status_code == 403:
        raise OauthHubErreur(MSG_SITE_INACTIF if 'token' in chemin else MSG_NON_AUTORISEE, 'oauth_hub_non_autorise')
    if resp.status_code in (401,):
        raise OauthHubErreur(MSG_NON_AUTORISEE, 'oauth_hub_non_autorise')
    if resp.status_code != 200:
        logger.warning('oauth-hub : réponse HTTP %s.', resp.status_code)
        raise OauthHubErreur(MSG_INDISPONIBLE)
    try:
        return resp.json()
    except ValueError:
        raise OauthHubErreur(MSG_INDISPONIBLE) from None


def jeton_amont(jeton: str, slug: str | None = None) -> str:
    return _appel(f'/api/providers/{slug or settings.OAUTH_HUB_SLUG_GOOGLE}/token/', jeton).get('access_token', '')


def statut(jeton: str, slug: str | None = None) -> dict:
    """Relié ou non, sans faire transiter le jeton amont."""
    return _appel(f'/api/providers/{slug or settings.OAUTH_HUB_SLUG_GOOGLE}/status/', jeton)
