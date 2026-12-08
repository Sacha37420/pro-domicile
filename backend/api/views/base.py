"""Vues de base : cloisonnement par professionnel et listes communes."""
from rest_framework import viewsets
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated

from ..acces import acces_de
from ..permissions import EcritureAdmins, LectureSeulePourLeComptable


class AccesMixin:
    def acces(self):
        return acces_de(self.request)

    def get_serializer_context(self):
        parent = getattr(super(), 'get_serializer_context', None)
        ctx = parent() if parent else {'request': self.request, 'view': self}
        ctx['acces'] = acces_de(self.request)
        return ctx


class ProViewSet(AccesMixin, viewsets.ModelViewSet):
    """Données d'un professionnel. `chemin_proprietaire` mène à l'email du propriétaire
    (« owner_email », ou « client__owner_email » pour un modèle qui suit son parent).
    `lisible_par_comptable = False` : le comptable n'en voit rien (404)."""

    permission_classes = [IsAuthenticated, LectureSeulePourLeComptable]
    chemin_proprietaire = 'owner_email'
    lisible_par_comptable = True
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def base_queryset(self):
        return self.queryset.all()

    def get_queryset(self):
        acces = self.acces()
        if not acces.est_proprietaire and not self.lisible_par_comptable:
            return self.queryset.none()
        return self.base_queryset().filter(**{self.chemin_proprietaire: acces.owner_email})

    def perform_create(self, serializer):
        model = serializer.Meta.model
        if any(f.name == 'owner_email' for f in model._meta.fields):
            serializer.save(owner_email=self.acces().owner_email)
        else:
            serializer.save()


class ReferentielViewSet(AccesMixin, viewsets.ModelViewSet):
    """Liste commune : lue par tout membre, écrite par le seul groupe admins."""

    permission_classes = [IsAuthenticated, EcritureAdmins]
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']


def exiger_proprietaire(request):
    if not acces_de(request).est_proprietaire:
        raise PermissionDenied('Le comptable a un accès en lecture seule.')


def identifiant(valeur, champ: str) -> int:
    """Identifiant reçu dans le corps ou l'adresse : un nombre, sinon 400 (jamais une erreur 500)."""
    try:
        return int(valeur)
    except (TypeError, ValueError):
        raise ValidationError({champ: 'Identifiant attendu : un nombre.'}) from None
