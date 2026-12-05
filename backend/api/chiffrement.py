"""Chiffrement des secrets de connexion (clé d'API, secret de webhook, URL iCal).

Clé dérivée de `SECRET_KEY` (géré par le lab, jamais dans le dépôt) par HKDF-SHA256 ; Fernet
(AES-128-CBC + HMAC-SHA256). Le clair n'existe qu'en mémoire, le temps d'un appel sortant
(DECISIONS.md, D13)."""
import base64
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.conf import settings


@lru_cache(maxsize=4)
def _fernet(secret_key: str) -> Fernet:
    cle = HKDF(algorithm=hashes.SHA256(), length=32, salt=b'pro-domicile/connexions',
               info=b'secrets-de-connexion').derive(secret_key.encode())
    return Fernet(base64.urlsafe_b64encode(cle))


def chiffrer(clair: str) -> str:
    return _fernet(settings.SECRET_KEY).encrypt(clair.encode()).decode()


def dechiffrer(chiffre: str) -> str:
    if not chiffre:
        return ''
    try:
        return _fernet(settings.SECRET_KEY).decrypt(chiffre.encode()).decode()
    except InvalidToken:
        return ''  # clé changée : le secret est à ressaisir (l'état de la connexion le dira)
