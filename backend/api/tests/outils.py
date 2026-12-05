"""Outillage commun des tests.

Les jetons sont de vrais JWT RS256, signés par une clé générée pour la session de test ; le client
JWKS de `api/authentication.py` est remplacé par un double qui rend la clé publique. Chaque test
d'API traverse donc la vraie authentification (signature, expiration, `azp`, groupes requis).
"""
import time
from types import SimpleNamespace

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from api.authentication import KeycloakJWTAuthentication

_CLE = rsa.generate_private_key(public_exponent=65537, key_size=2048)

CLIENT_APP = 'pro-domicile'
GROUPE = 'pro-domicile'
PRO = 'pro@exemple.fr'
AUTRE = 'autre.pro@exemple.fr'
COMPTABLE = 'compta@exemple.fr'
ADMIN = 'admin@exemple.fr'
HORS = 'hors.groupe@exemple.fr'


class FauxJWKS:
    def get_signing_key_from_jwt(self, token):
        return SimpleNamespace(key=_CLE.public_key())


def jeton(email: str, groupes=(GROUPE,), azp: str = CLIENT_APP, duree: int = 3600) -> str:
    claims = {'email': email, 'preferred_username': email.split('@')[0], 'azp': azp,
              'groups': list(groupes), 'exp': int(time.time()) + duree}
    return jwt.encode(claims, _CLE, algorithm='RS256')


@override_settings(KEYCLOAK_CLIENT_ID=CLIENT_APP, KEYCLOAK_REQUIRED_GROUPS=GROUPE)
class ApiTestCase(TestCase):
    """Cas de test d'API : clients authentifiés par rôle."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._jwks_avant = KeycloakJWTAuthentication._jwks_client
        KeycloakJWTAuthentication._jwks_client = FauxJWKS()

    @classmethod
    def tearDownClass(cls):
        KeycloakJWTAuthentication._jwks_client = cls._jwks_avant
        super().tearDownClass()

    def client_de(self, email=PRO, groupes=(GROUPE,), azp=CLIENT_APP, pour=None) -> APIClient:
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f'Bearer {jeton(email, groupes, azp)}')
        if pour:
            c.credentials(HTTP_AUTHORIZATION=f'Bearer {jeton(email, groupes, azp)}', HTTP_X_PROFESSIONNEL=pour)
        return c

    def pro(self):
        return self.client_de(PRO)

    def autre(self):
        return self.client_de(AUTRE)

    def admin(self):
        return self.client_de(ADMIN, groupes=(GROUPE, 'admins'))

    def hors_groupe(self):
        return self.client_de(HORS, groupes=('un-autre-groupe',))

    def autre_client(self):
        return self.client_de(PRO, azp='un-autre-client')

    def anonyme(self):
        return APIClient()

    def comptable(self, owner=PRO, inviter=True):
        if inviter:
            from django.utils import timezone

            from api.models import PartageComptable
            PartageComptable.objects.get_or_create(owner_email=owner, email_comptable=COMPTABLE,
                                                   defaults={'invite_le': timezone.now()})
        return self.client_de(COMPTABLE, pour=owner)

    # ── Vérification standard d'une route (quatre cas) ──────────────────────
    def verifier_route(self, methode: str, url: str, data=None, attendu=(200,), client=None):
        """Refus sans jeton, refus (403) d'un jeton d'un autre client (`azp`), refus (403) d'un compte
        hors des groupes requis, puis la réponse attendue pour un membre du groupe."""
        appel = lambda c: getattr(c, methode.lower())(url, data, format='json')  # noqa: E731
        r = appel(self.anonyme())
        self.assertIn(r.status_code, (401, 403), f'{methode} {url} sans jeton : {r.status_code}')
        r = appel(self.autre_client())
        self.assertEqual(r.status_code, 403, f'{methode} {url} autre client : {r.status_code}')
        r = appel(self.hors_groupe())
        self.assertEqual(r.status_code, 403, f'{methode} {url} hors groupe : {r.status_code}')
        r = appel(client or self.pro())
        attendu = (attendu,) if isinstance(attendu, int) else attendu
        self.assertIn(r.status_code, attendu, f'{methode} {url} membre : {r.status_code} {getattr(r, "data", "")}')
        return r


def resultats(reponse):
    """Liste d'une réponse, paginée ou non."""
    data = reponse.data
    return data['results'] if isinstance(data, dict) and 'results' in data else data
