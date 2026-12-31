"""Erreurs rendues en messages lisibles, jamais en exception brute."""
import logging

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from django.db.models import ProtectedError, RestrictedError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger(__name__)

MSG_UTILISE = "Suppression impossible : cet élément est utilisé ailleurs (rendez-vous, paiement…)."
MSG_CONFLIT = 'Enregistrement refusé : il entre en conflit avec une donnée existante (doublon ou valeur incohérente).'


class Conflit(Exception):
    """Refus métier (409) avec un message et, au besoin, des détails (liste d'éléments…)."""

    def __init__(self, message, **details):
        super().__init__(message)
        self.message, self.details = message, details


def gestionnaire(exc, context):
    from .lab_mail import LabMailError
    from .models import PaiementImmuable
    if isinstance(exc, LabMailError):
        return Response(exc.as_dict(), status=exc.status_code)
    if isinstance(exc, PaiementImmuable):
        return Response({'detail': str(exc)}, status=status.HTTP_409_CONFLICT)
    if isinstance(exc, Conflit):
        return Response({'detail': exc.message, **exc.details}, status=status.HTTP_409_CONFLICT)
    if isinstance(exc, (ProtectedError, RestrictedError)):
        return Response({'detail': MSG_UTILISE}, status=status.HTTP_409_CONFLICT)
    if isinstance(exc, IntegrityError):
        logger.warning('Contrainte de base refusée (%s).', type(exc).__name__)
        return Response({'detail': MSG_CONFLIT}, status=status.HTTP_409_CONFLICT)
    if isinstance(exc, DjangoValidationError):
        data = exc.message_dict if hasattr(exc, 'error_dict') else {'detail': exc.messages}
        return Response(data, status=status.HTTP_400_BAD_REQUEST)
    return exception_handler(exc, context)
