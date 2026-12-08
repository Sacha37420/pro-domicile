"""Vues des imports (dépôt, analyse, correspondance, aperçu, application, annulation) et des exports."""
import uuid

from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from .. import storage_client, taches
from ..erreurs import Conflit
from ..models import CorrespondanceMemorisee, Import
from ..models.imports import OBJETS
from ..serializers.imports import CorrespondanceMemoriseeSerializer, ImportSerializer
from ..services import imports as svc
from .base import AccesMixin, ProViewSet, exiger_proprietaire

OBJETS_VALIDES = [c for c, _ in OBJETS]
EXTENSIONS = {'csv': 'text/csv', 'txt': 'text/plain', 'xlsx': svc.TYPES_ACCEPTES[1], 'xls': 'application/vnd.ms-excel',
              'vcf': 'text/vcard', 'vcard': 'text/vcard'}
SOURCES_SANS_FICHIER = ('modeles_metier', 'historique_agenda')


def objet_valide(objet: str) -> str:
    if objet not in OBJETS_VALIDES:
        raise NotFound(f'Objet attendu : {", ".join(OBJETS_VALIDES)}.')
    return objet


def reponse_csv(texte: str, nom: str) -> HttpResponse:
    rep = HttpResponse(texte.encode('utf-8'), content_type='text/csv; charset=utf-8')
    rep['Content-Disposition'] = f'attachment; filename="{nom}"'
    return rep


class ImportViewSet(ProViewSet):
    """Imports du professionnel seul : le comptable n'en voit rien."""

    queryset = Import.objects.all()
    serializer_class = ImportSerializer
    lisible_par_comptable = False
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    http_method_names = ProViewSet.http_method_names + ['put']  # PUT : correspondance seulement

    def update(self, request, *args, **kwargs):
        if not kwargs.get('partial'):
            from rest_framework.exceptions import MethodNotAllowed
            raise MethodNotAllowed('PUT')
        return super().update(request, *args, **kwargs)

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.query_params.get('objet'):
            qs = qs.filter(objet=self.request.query_params['objet'])
        return qs

    def get_object(self):
        imp = super().get_object()
        if self.request.method not in ('GET', 'HEAD', 'OPTIONS') and imp.statut == 'annule':
            raise Conflit('Import annulé : il ne se modifie plus. Déposez un nouvel import.', statut='annule')
        return imp

    def create(self, request, *args, **kwargs):
        """Dépose un import : fichier (déposé dans storage), texte collé, ou source sans fichier.
        N'écrit aucune donnée métier."""
        exiger_proprietaire(request)
        ser = self.get_serializer(data={k: request.data.get(k) for k in ('objet', 'source', 'contenu_colle')
                                        if request.data.get(k) is not None})
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        f = request.FILES.get('fichier')
        owner = self.acces().owner_email
        chemin = ''
        if f is not None:
            if f.size > svc.TAILLE_MAX:
                raise ValidationError({'fichier': 'Fichier trop gros : 10 Mo au plus.'})
            ext = (f.name.rsplit('.', 1)[-1] if '.' in f.name else '').lower()
            type_ = (f.content_type or '').split(';')[0]
            if type_ not in svc.TYPES_ACCEPTES and ext not in EXTENSIONS:
                raise ValidationError({'fichier': 'Type de fichier non accepté : CSV, Excel (.xlsx), vCard ou texte.'})
            if ext not in EXTENSIONS:
                ext = 'csv'
            try:
                chemin = storage_client.deposer(owner, f'imports/{uuid.uuid4().hex}.{ext}', f.read(),
                                                EXTENSIONS.get(ext, type_ or 'text/plain'))
            except storage_client.StorageIndisponible as exc:
                raise Conflit(str(exc))
        elif d['source'] not in SOURCES_SANS_FICHIER and not (d.get('contenu_colle') or '').strip():
            raise ValidationError({'fichier': 'Joignez un fichier, ou collez le contenu du tableau.'})
        if d['source'] in SOURCES_SANS_FICHIER and d['objet'] != 'prestations':
            raise ValidationError({'source': 'Cette source ne propose que des prestations.'})
        if d['source'] == 'vcard' and d['objet'] != 'clients':
            raise ValidationError({'source': 'Une vCard contient des contacts : importez-la comme clients.'})
        imp = ser.save(owner_email=owner, fichier=chemin, cree_le=timezone.now())
        return Response(self.get_serializer(imp).data, status=status.HTTP_201_CREATED)

    def perform_update(self, serializer):
        if serializer.instance.statut not in ('depose', 'a_valider'):
            raise Conflit('Seul un import déposé ou à valider se modifie.', statut=serializer.instance.statut)
        serializer.save()

    def perform_destroy(self, instance):
        if instance.statut == 'applique':
            raise Conflit('Import appliqué : annulez-le d’abord (les éléments créés seront retirés).', statut='applique')
        if instance.fichier:
            try:
                storage_client.supprimer(instance.owner_email, instance.fichier)
            except storage_client.StorageIndisponible:
                pass  # le fichier restera orphelin dans storage ; l'import, lui, disparaît
        instance.delete()

    def _lancer_analyse(self, imp):
        imp.statut = 'analyse'
        imp.save(update_fields=['statut', 'correspondance'])
        try:
            t = taches.lancer('analyser_import', imp.pk, imp.owner_email)
        except taches.TacheDejaEnCours:
            raise Conflit('L’analyse de cet import est déjà en cours.')
        return Response({'job': str(t.pk), 'statut': imp.statut}, status=status.HTTP_202_ACCEPTED)

    @action(detail=True, methods=['post'])
    def analyser(self, request, pk=None):
        exiger_proprietaire(request)
        with transaction.atomic():
            imp = Import.objects.select_for_update().get(pk=self.get_object().pk)
            if imp.statut not in ('depose', 'a_valider'):
                raise Conflit(f'Action impossible : l’import est « {imp.get_statut_display().lower()} » '
                              '(attendu : déposé ou à valider).', statut=imp.statut)
            return self._lancer_analyse(imp)

    @action(detail=True, methods=['put'])
    def correspondance(self, request, pk=None):
        exiger_proprietaire(request)
        corr = request.data.get('correspondance')
        if not isinstance(corr, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in corr.items()):
            raise ValidationError({'correspondance': 'Attendu : {champ: en-tête de colonne}.'})
        champs = {c.champ for c in svc.COLONNES[self.get_object().objet]}
        inconnus = set(corr) - champs
        if inconnus:
            raise ValidationError({'correspondance': f'Champ inconnu : {", ".join(sorted(inconnus))}.'})
        corr = {k: v for k, v in corr.items() if v}
        with transaction.atomic():
            imp = Import.objects.select_for_update().get(pk=self.get_object().pk)
            if imp.statut != 'a_valider':
                raise Conflit(f'Action impossible : l’import est « {imp.get_statut_display().lower()} » '
                              '(attendu : à valider).', statut=imp.statut)
            imp.correspondance = corr
            if str(request.data.get('memoriser', True)).lower() not in ('false', '0', 'non'):
                CorrespondanceMemorisee.objects.update_or_create(
                    owner_email=imp.owner_email, source=imp.source, objet=imp.objet, defaults={'correspondance': corr})
            return self._lancer_analyse(imp)

    @action(detail=True, methods=['get'])
    def apercu(self, request, pk=None):
        imp = Import.objects.get(pk=self.get_object().pk)
        a = imp.apercu or {}
        try:
            page = max(1, int(request.query_params.get('page') or 1))
        except ValueError:
            raise ValidationError({'page': 'Entier attendu.'})
        lignes = a.get('lignes', [])
        return Response({**{k: v for k, v in a.items() if k != 'lignes'}, 'statut': imp.statut, 'page': page,
                         'count': len(lignes), 'lignes': lignes[(page - 1) * svc.PAR_PAGE: page * svc.PAR_PAGE],
                         'resume': a.get('resume', {})})

    @action(detail=True, methods=['post'])
    def appliquer(self, request, pk=None):
        exiger_proprietaire(request)
        decisions = request.data.get('decisions') or {}
        if not isinstance(decisions, dict):
            raise ValidationError({'decisions': 'Attendu : {n° de ligne: creer | mettre_a_jour | ignorer}.'})
        return Response({'rapport': svc.appliquer(self.get_object(), decisions)})

    @action(detail=True, methods=['post'])
    def annuler(self, request, pk=None):
        exiger_proprietaire(request)
        imp = svc.annuler(self.get_object())
        return Response(self.get_serializer(imp).data)

    @action(detail=False, methods=['get'], url_path=r'gabarit/(?P<objet>[a-z_]+)')
    def gabarit(self, request, objet=None):
        return reponse_csv(svc.gabarit(objet_valide(objet)), f'gabarit-{objet}.csv')


class CorrespondanceMemoriseeViewSet(ProViewSet):
    queryset = CorrespondanceMemorisee.objects.all()
    serializer_class = CorrespondanceMemoriseeSerializer
    lisible_par_comptable = False


class ExportView(AccesMixin, APIView):
    """Export CSV au format exact de l'import. Jamais la fiche santé. Réservé au professionnel."""

    def get(self, request, objet):
        exiger_proprietaire(request)
        objet_valide(objet)
        jour = timezone.localdate().isoformat()
        return reponse_csv(svc.exporter(self.acces().owner_email, objet), f'{objet}-{jour}.csv')
