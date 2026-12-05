"""Vues de la TVA. Périodes : professionnel en écriture, comptable invité en lecture ; refusées (403
lisible) en franchise ou module désactivé. Seuils : liste commune. Suivi du seuil : toujours ouvert."""
from datetime import date

from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..acces import acces_de
from ..models import PeriodeTVA, SeuilTVA
from ..serializers.tva import PeriodeTVADetailSerializer, PeriodeTVASerializer, SeuilTVASerializer
from ..services import tva as svc
from .base import ProViewSet, ReferentielViewSet, exiger_proprietaire


class ModuleTVAActif(BasePermission):
    def has_permission(self, request, view):
        msg = svc.raison_refus(svc.profil_de(acces_de(request).owner_email))
        self.message = msg
        return not msg


class PeriodeTVAViewSet(ProViewSet):
    queryset = PeriodeTVA.objects.all()
    serializer_class = PeriodeTVASerializer
    permission_classes = ProViewSet.permission_classes + [ModuleTVAActif]

    def get_serializer_class(self):
        return PeriodeTVADetailSerializer if self.action == 'retrieve' else PeriodeTVASerializer

    def perform_update(self, serializer):
        svc.exiger_non_figee(serializer.instance)
        # Une période recalée revient à « ouverte » : son calcul n'est plus à jour.
        serializer.save(statut='ouverte', instantane_calcul={})

    def perform_destroy(self, instance):
        svc.exiger_non_figee(instance)
        instance.delete()

    def _action(self, request, pk):
        exiger_proprietaire(request)
        return self.get_object()

    @action(detail=True, methods=['post'])
    def calculer(self, request, pk=None):
        r = svc.calculer(self._action(request, pk))
        return Response({'cases': r['cases'], 'instantane': r['instantane'], 'montant_du': r['montant_du']})

    @action(detail=True, methods=['post'])
    def declarer(self, request, pk=None):
        p = svc.declarer(self._action(request, pk))
        return Response(PeriodeTVADetailSerializer(p, context=self.get_serializer_context()).data)

    @action(detail=True, methods=['post'])
    def payer(self, request, pk=None):
        periode = self._action(request, pk)
        brut = request.data.get('payee_le')
        try:
            jour = date.fromisoformat(brut) if brut else None
        except (TypeError, ValueError):
            raise ValidationError({'payee_le': 'Date attendue (AAAA-MM-JJ).'})
        p = svc.payer(periode, jour)
        return Response(PeriodeTVADetailSerializer(p, context=self.get_serializer_context()).data)


class SeuilTVAViewSet(ReferentielViewSet):
    queryset = SeuilTVA.objects.all()
    serializer_class = SeuilTVASerializer

    def get_queryset(self):
        qs = super().get_queryset()
        annee = self.request.query_params.get('annee')
        if annee:
            try:
                qs = qs.filter(annee=int(annee))
            except ValueError:
                raise ValidationError({'annee': 'Année attendue.'})
        return qs


class SeuilFranchiseView(APIView):
    """CA de l'année comparé au seuil de franchise de l'année (lu dans SeuilTVA)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        annee = request.query_params.get('annee')
        try:
            annee = int(annee) if annee else None
        except ValueError:
            raise ValidationError({'annee': 'Année attendue.'})
        return Response(svc.seuil_franchise(acces_de(request).owner_email, annee))
