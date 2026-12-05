"""Vues des risques, incidents et soirées : le professionnel seul (le comptable n'en voit rien) ;
403 quand le module « risques » est désactivé."""
import uuid

from django.db import transaction
from django.utils import timezone
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from .. import storage_client
from ..acces import acces_de
from ..erreurs import Conflit
from ..models import Incident, Risque, SoireeDeclaree
from ..serializers.risques import IncidentSerializer, RisqueSerializer, SoireeDeclareeSerializer
from ..services import risques as svc
from .base import AccesMixin, ProViewSet, exiger_proprietaire
from .bons import servir

TYPES_PIECE = {'application/pdf': 'pdf', 'image/jpeg': 'jpg', 'image/png': 'png', 'image/heic': 'heic'}
TAILLE_PIECE = 10 * 1024 * 1024
MSG_MODULE_INACTIF = ('Le module risques est désactivé dans vos réglages : réactivez-le pour suivre vos risques '
                      '(vos données sont conservées).')


class ModuleRisquesActif(BasePermission):
    message = MSG_MODULE_INACTIF

    def has_permission(self, request, view):
        return svc.module_actif(acces_de(request).owner_email)


class RisquesViewSet(ProViewSet):
    """Donnée sensible : le comptable invité n'en voit rien (404)."""

    permission_classes = ProViewSet.permission_classes + [ModuleRisquesActif]
    lisible_par_comptable = False


class RisqueViewSet(RisquesViewSet):
    queryset = Risque.objects.all()
    serializer_class = RisqueSerializer

    def perform_create(self, serializer):
        r = serializer.save(owner_email=self.acces().owner_email)
        if r.actif:
            svc.apres_changement(r.owner_email)

    def perform_update(self, serializer):
        r = serializer.save()
        svc.apres_changement(r.owner_email)

    def perform_destroy(self, instance):
        if instance.incidents.exists():
            raise Conflit('Ce risque a des incidents déclarés : il ne se supprime pas. Désactivez-le.')
        owner = instance.owner_email
        instance.delete()
        svc.apres_changement(owner)

    @action(detail=False, methods=['get'])
    def mensuel(self, request):
        if not self.acces().est_proprietaire:
            raise NotFound()
        if not request.query_params.get('mois'):
            raise ValidationError({'mois': 'Indiquez le mois (AAAA-MM).'})
        return Response(svc.mensuel(self.acces().owner_email, request.query_params['mois']))

    @action(detail=False, methods=['post'])
    def simuler(self, request):
        exiger_proprietaire(request)
        mois = request.data.get('mois') or timezone.localdate().strftime('%Y-%m')
        return Response(svc.simuler(self.acces().owner_email, mois, request.data.get('risques')))

    @action(detail=True, methods=['post'])
    def recalibrer(self, request, pk=None):
        exiger_proprietaire(request)
        if 'probabilite' not in request.data:
            raise ValidationError({'probabilite': 'Indiquez la probabilité acceptée.'})
        r = svc.recalibrer(self.get_object(), request.data['probabilite'])
        return Response({'id': r.pk, 'probabilite': r.probabilite})


class IncidentViewSet(RisquesViewSet):
    """Incident réellement survenu : déclaré, jamais modifié ni supprimé. La réponse propose la
    probabilité recalibrée du risque, sans l'appliquer."""

    queryset = Incident.objects.select_related('risque')
    serializer_class = IncidentSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    http_method_names = ['get', 'post', 'head', 'options']

    def create(self, request, *args, **kwargs):
        exiger_proprietaire(request)
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        with transaction.atomic():
            incident = ser.save(owner_email=self.acces().owner_email)
            self._piece(incident)
        prop = svc.proposition(incident.risque)
        data = IncidentSerializer(incident, context=self.get_serializer_context()).data
        return Response({**data, 'probabilite_actuelle': prop['probabilite_actuelle'],
                         'probabilite_proposee': prop['probabilite_proposee'],
                         'expositions': prop['expositions'], 'incidents': prop['incidents']}, status=201)

    def _piece(self, incident):
        f = self.request.FILES.get('piece') or self.request.FILES.get('fichier')
        if f is None:
            return
        type_ = (f.content_type or '').split(';')[0]
        if type_ not in TYPES_PIECE:
            raise ValidationError({'piece': 'Pièce attendue : PDF, JPEG, PNG ou HEIC.'})
        if f.size > TAILLE_PIECE:
            raise ValidationError({'piece': 'Pièce trop grosse : 10 Mo au plus.'})
        try:
            incident.piece = storage_client.deposer(incident.owner_email,
                                                    f'incidents/{incident.pk}-{uuid.uuid4().hex[:8]}.{TYPES_PIECE[type_]}',
                                                    f.read(), type_)
        except storage_client.StorageIndisponible as exc:
            raise Conflit(str(exc))
        incident.save(update_fields=['piece'])

    @action(detail=True, methods=['get'], url_path='piece')
    def piece_fichier(self, request, pk=None):
        i = self.get_object()
        if not i.piece:
            raise NotFound('Aucune pièce jointe.')
        return servir(i.owner_email, i.piece, i.piece.rsplit('/', 1)[-1])


class SoireeDeclareeViewSet(RisquesViewSet):
    queryset = SoireeDeclaree.objects.all()
    serializer_class = SoireeDeclareeSerializer

    def perform_create(self, serializer):
        """Pipeline « soirée » : déclarée en un geste (fin par défaut : maintenant), trajets recalculés."""
        s = serializer.save(owner_email=self.acces().owner_email,
                            fin_le=serializer.validated_data.get('fin_le') or timezone.now())
        svc.apres_soiree(s)

    def perform_update(self, serializer):
        avant = svc.jours_touches(serializer.instance)
        s = serializer.save()
        from ..services.deplacements import rechiffrer
        rechiffrer(s.owner_email, jours=avant | svc.jours_touches(s))

    def perform_destroy(self, instance):
        jours, owner = svc.jours_touches(instance), instance.owner_email
        instance.delete()
        from ..services.deplacements import rechiffrer
        rechiffrer(owner, jours=jours)
