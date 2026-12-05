"""Qui agit, et pour le compte de qui.

- Un professionnel agit sur ses propres données (rôle « owner ») : la clé est son email.
- Un comptable invité (PartageComptable actif) lit les données du professionnel qu'il désigne par
  l'en-tête `X-Professionnel: <email du professionnel>` (rôle « comptable », lecture seule).
- Le groupe Keycloak `admins` écrit les listes communes ; il ne voit pas pour autant les données
  des professionnels.

Les deux verrous du lab (flow Keycloak, `api/authentication.py`) passent avant tout ceci.
"""
from dataclasses import dataclass

from django.utils import timezone
from rest_framework.exceptions import NotFound

ENTETE_PROFESSIONNEL = 'HTTP_X_PROFESSIONNEL'
GROUPE_ADMINS = 'admins'


@dataclass(frozen=True)
class Acces:
    user_email: str
    owner_email: str
    role: str  # 'owner' ou 'comptable'
    est_admin: bool

    @property
    def est_proprietaire(self) -> bool:
        return self.role == 'owner'


def groupes(user) -> set[str]:
    """Groupes du jeton, sans le « / » de tête que pose parfois le mapper Keycloak."""
    claims = getattr(user, 'claims', None) or {}
    return {str(g).strip('/').split('/')[-1] for g in (claims.get('groups') or [])}


def acces_de(request) -> Acces:
    """Calcule (une fois par requête) le rôle de l'appelant."""
    cache = getattr(request, '_acces_pro_domicile', None)
    if cache is not None:
        return cache
    from .models import PartageComptable

    user = request.user
    email = (getattr(user, 'email', '') or '').strip().lower()
    admin = GROUPE_ADMINS in groupes(user)
    demande = (request.META.get(ENTETE_PROFESSIONNEL) or '').strip().lower()
    if not demande or demande == email:
        acces = Acces(email, email, 'owner', admin)
    else:
        partage = PartageComptable.objects.filter(owner_email=demande, email_comptable=email, actif=True).first()
        if partage is None:
            # Même réponse qu'un professionnel inconnu : on ne dit pas qui a un compte.
            raise NotFound("Aucun partage actif de ce professionnel avec vous.")
        if partage.accepte_le is None:
            partage.accepte_le = timezone.now()
            partage.save(update_fields=['accepte_le'])
        acces = Acces(email, demande, 'comptable', admin)
    request._acces_pro_domicile = acces
    return acces
