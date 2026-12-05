"""Permissions des vues. Toute vue garde aussi IsAuthenticated (réglage par défaut de DRF) :
une requête sans jeton valide n'arrive jamais jusqu'ici."""
from rest_framework.permissions import SAFE_METHODS, BasePermission

from .acces import acces_de

MSG_LECTURE_SEULE = 'Le comptable a un accès en lecture seule.'
MSG_ADMINS = 'Réservé aux administrateurs (groupe admins).'


class LectureSeulePourLeComptable(BasePermission):
    """Le propriétaire lit et écrit ; le comptable invité ne fait que lire."""

    message = MSG_LECTURE_SEULE

    def has_permission(self, request, view):
        acces = acces_de(request)
        return request.method in SAFE_METHODS or acces.est_proprietaire


class EcritureAdmins(BasePermission):
    """Listes communes : lecture pour tout membre, écriture pour le seul groupe admins."""

    message = MSG_ADMINS

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        acces = acces_de(request)
        return acces.est_admin and acces.est_proprietaire
