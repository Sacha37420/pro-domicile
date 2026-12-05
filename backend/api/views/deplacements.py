"""Vues du module déplacements. Véhicules, trajets et recalcul répondent 403 quand le module est
désactivé ; le barème kilométrique est une liste commune (écrite par le seul groupe admins)."""
from datetime import date

from django.db import transaction
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from .. import taches
from ..acces import acces_de
from ..models import BaremeKm, Trajet, Vehicule
from ..serializers.deplacements import BaremeKmSerializer, TrajetSerializer, VehiculeSerializer
from ..services import deplacements as svc
from .base import AccesMixin, ProViewSet, ReferentielViewSet, exiger_proprietaire

MSG_MODULE_INACTIF = ('Le module déplacements est désactivé dans vos réglages : réactivez-le pour calculer vos '
                      'tournées (vos données sont conservées).')


class ModuleDeplacementsActif(BasePermission):
    message = MSG_MODULE_INACTIF

    def has_permission(self, request, view):
        return svc.module_actif(acces_de(request).owner_email)


PERMISSIONS = ProViewSet.permission_classes + [ModuleDeplacementsActif]


def lire_date(valeur, champ):
    try:
        return date.fromisoformat(str(valeur))
    except (TypeError, ValueError):
        raise ValidationError({champ: 'Date attendue (AAAA-MM-JJ).'})


class VehiculeViewSet(ProViewSet):
    queryset = Vehicule.objects.all()
    serializer_class = VehiculeSerializer
    permission_classes = PERMISSIONS

    def perform_create(self, serializer):
        owner = self.acces().owner_email
        premier = not Vehicule.objects.filter(owner_email=owner).exists()
        with transaction.atomic():
            v = serializer.save(owner_email=owner)
            if v.par_defaut or premier:
                svc.definir_par_defaut(v)  # règle « Un seul véhicule par défaut » (le premier l'est d'office)

    def perform_update(self, serializer):
        with transaction.atomic():
            v = serializer.save()
            if serializer.validated_data.get('par_defaut'):
                svc.definir_par_defaut(v)


class BaremeKmViewSet(ReferentielViewSet):
    queryset = BaremeKm.objects.all()
    serializer_class = BaremeKmSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        annee = self.request.query_params.get('annee')
        if annee:
            try:
                qs = qs.filter(annee=int(annee))
            except ValueError:
                raise ValidationError({'annee': 'Année attendue.'})
        return qs


class TrajetViewSet(ProViewSet):
    queryset = Trajet.objects.select_related('rdv_arrivee__client', 'vehicule')
    serializer_class = TrajetSerializer
    permission_classes = PERMISSIONS

    def get_queryset(self):
        qs = super().get_queryset()
        p = self.request.query_params
        if p.get('du'):
            qs = qs.filter(date__gte=lire_date(p['du'], 'du'))
        if p.get('au'):
            qs = qs.filter(date__lte=lire_date(p['au'], 'au'))
        return qs

    def perform_create(self, serializer):
        """Trajet saisi à la main (méthode « saisie »), chiffré comme les autres."""
        t = serializer.save(owner_email=self.acces().owner_email)
        svc.recalculer_trajet(t)

    def perform_update(self, serializer):
        """Correction des km à la main : méthode « saisie », coûts recalculés."""
        svc.recalculer_trajet(serializer.save())


class RecalculerTrajetsView(AccesMixin, APIView):
    permission_classes = PERMISSIONS

    def post(self, request):
        exiger_proprietaire(request)
        jour = lire_date(request.data.get('date'), 'date')
        t = taches.lancer('calculer_trajets', None, self.acces().owner_email, dates=[jour.isoformat()])
        return Response({'job': str(t.pk)}, status=202)
