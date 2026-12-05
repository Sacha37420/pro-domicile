"""Charges fixes (professionnel en écriture, comptable en lecture), rentabilité, simulateur de prix,
explications. Le comptable ne voit pas les coûts de risque (données de comportement)."""
from datetime import date, timedelta

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..models import ChargeFixe, Prestation
from ..serializers.charges import ChargeFixeSerializer
from ..services import explications, rentabilite as svc
from .base import AccesMixin, ProViewSet


class ChargeFixeViewSet(ProViewSet):
    queryset = ChargeFixe.objects.all()
    serializer_class = ChargeFixeSerializer


def lire_date(valeur, champ, defaut):
    if not valeur:
        return defaut
    try:
        return date.fromisoformat(str(valeur))
    except ValueError:
        raise ValidationError({champ: 'Date attendue (AAAA-MM-JJ).'})


def periode(params):
    au = lire_date(params.get('au'), 'au', timezone.localdate())
    du = lire_date(params.get('du'), 'du', svc.mois_de(au - timedelta(days=365)))
    return du, au


class RentabiliteView(AccesMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        axe = request.query_params.get('axe')
        if not axe:
            raise ValidationError({'axe': f'Paramètre requis : {", ".join(svc.AXES)}.'})
        du, au = periode(request.query_params)
        acces = self.acces()
        return Response(svc.rentabilite(acces.owner_email, axe, du, au, avec_risque=acces.est_proprietaire))


class SimulationPrixView(AccesMixin, APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        acces = self.acces()
        try:
            pk = int(request.data.get('prestation'))
        except (TypeError, ValueError):
            raise ValidationError({'prestation': 'Prestation attendue.'})
        brut = request.data.get('nouveau_prix')
        try:
            prix = svc.Decimal(str(brut).replace(',', '.'))
        except Exception:  # noqa: BLE001 — toute saisie illisible donne le même message
            raise ValidationError({'nouveau_prix': 'Prix attendu (en euros).'})
        prestation = get_object_or_404(Prestation, pk=pk, owner_email=acces.owner_email)
        du, au = periode(request.data)
        return Response(svc.simulation_prix(acces.owner_email, prestation, prix, du, au,
                                            avec_risque=acces.est_proprietaire))


class ExplicationView(AccesMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, calcul, ident):
        return Response(explications.expliquer(self.acces(), calcul, ident))
