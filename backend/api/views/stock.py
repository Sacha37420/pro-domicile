"""Vues du module stock. Toutes répondent 403 (message lisible) quand le module est désactivé ;
les données déjà saisies restent (règle « Modules stock et déplacements activables »)."""
import uuid

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from .. import storage_client
from ..acces import acces_de
from ..erreurs import Conflit
from ..models import Achat, Article, Fournisseur, LigneAchat, LigneRecette, MouvementStock, Prestation, RendezVous
from ..serializers.stock import (AchatSerializer, ArticleSerializer, FournisseurSerializer, LigneAchatSerializer,
                                 LigneRecetteSerializer, MouvementStockSerializer)
from ..services import stock as svc
from .base import AccesMixin, ProViewSet, exiger_proprietaire, identifiant
from .bons import servir

TYPES_PIECE = {'application/pdf': 'pdf', 'image/jpeg': 'jpg', 'image/png': 'png', 'image/heic': 'heic'}
TAILLE_PIECE = 10 * 1024 * 1024


class ModuleStockActif(BasePermission):
    message = svc.MSG_MODULE_INACTIF

    def has_permission(self, request, view):
        return svc.module_actif(acces_de(request).owner_email)


class StockViewSet(ProViewSet):
    permission_classes = ProViewSet.permission_classes + [ModuleStockActif]


class FournisseurViewSet(StockViewSet):
    queryset = Fournisseur.objects.all()
    serializer_class = FournisseurSerializer


class ArticleViewSet(StockViewSet):
    queryset = Article.objects.prefetch_related('mouvements')
    serializer_class = ArticleSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        p = self.request.query_params
        if p.get('actif') in ('true', 'false'):
            qs = qs.filter(actif=p['actif'] == 'true')
        if p.get('sous_seuil') == 'true':
            qs = qs.filter(pk__in=svc.articles_sous_seuil(self.acces().owner_email).values('pk'))
        return qs

    def perform_destroy(self, instance):
        if instance.mouvements.exists() or instance.lignes_achat.exists() or instance.recettes.exists():
            raise Conflit('Cet article a déjà des achats, des mouvements ou une recette : il ne se supprime pas. '
                          'Décochez « actif » pour le retirer des listes.')
        instance.delete()


class AchatViewSet(StockViewSet):
    queryset = Achat.objects.select_related('fournisseur').prefetch_related('lignes__article')
    serializer_class = AchatSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        qs = super().get_queryset()
        statut = self.request.query_params.get('statut')
        if statut in dict(Achat.STATUTS):
            qs = qs.filter(statut=statut)
        return qs

    def _piece(self, achat):
        f = self.request.FILES.get('piece') or self.request.FILES.get('fichier')
        if f is None:
            return
        type_ = (f.content_type or '').split(';')[0]
        if type_ not in TYPES_PIECE:
            raise ValidationError({'piece': 'Pièce attendue : PDF, JPEG, PNG ou HEIC.'})
        if f.size > TAILLE_PIECE:
            raise ValidationError({'piece': 'Pièce trop grosse : 10 Mo au plus.'})
        try:
            achat.piece = storage_client.deposer(achat.owner_email,
                                                 f'achats/{achat.pk}-{uuid.uuid4().hex[:8]}.{TYPES_PIECE[type_]}',
                                                 f.read(), type_)
        except storage_client.StorageIndisponible as exc:
            raise Conflit(str(exc))
        achat.save(update_fields=['piece'])

    def perform_create(self, serializer):
        with transaction.atomic():
            self._piece(serializer.save(owner_email=self.acces().owner_email))

    def perform_update(self, serializer):
        with transaction.atomic():
            self._piece(serializer.save())

    def perform_destroy(self, instance):
        svc.exiger_brouillon(instance)
        instance.delete()

    @action(detail=True, methods=['post'])
    def valider(self, request, pk=None):
        exiger_proprietaire(request)
        return Response(svc.valider(self.get_object()))

    @action(detail=True, methods=['get'], url_path='piece')
    def piece_fichier(self, request, pk=None):
        a = self.get_object()
        if not a.piece:
            raise NotFound('Aucune pièce jointe.')
        return servir(a.owner_email, a.piece, a.piece.rsplit('/', 1)[-1])


class LigneAchatViewSet(StockViewSet):
    queryset = LigneAchat.objects.select_related('achat', 'article')
    serializer_class = LigneAchatSerializer
    chemin_proprietaire = 'achat__owner_email'

    def perform_create(self, serializer):
        with transaction.atomic():
            svc.recalculer_totaux(serializer.save().achat)

    def perform_update(self, serializer):
        with transaction.atomic():
            svc.recalculer_totaux(serializer.save().achat)

    def perform_destroy(self, instance):
        svc.exiger_brouillon(instance.achat)
        achat = instance.achat
        with transaction.atomic():
            instance.delete()
            svc.recalculer_totaux(achat)


class MouvementStockViewSet(StockViewSet):
    """Journal : lu, et complété à la main (perte, retour, ajustement) ; jamais modifié ni supprimé."""

    queryset = MouvementStock.objects.select_related('article')
    serializer_class = MouvementStockSerializer
    http_method_names = ['get', 'post', 'head', 'options']

    def get_queryset(self):
        qs = super().get_queryset()
        p = self.request.query_params
        if p.get('article'):
            try:
                qs = qs.filter(article_id=int(p['article']))
            except ValueError:
                raise ValidationError({'article': 'Identifiant d’article attendu.'})
        if p.get('type'):
            if p['type'] not in dict(MouvementStock.TYPES):
                raise ValidationError({'type': 'Type de mouvement inconnu.'})
            qs = qs.filter(type=p['type'])
        if p.get('rendez_vous'):
            qs = qs.filter(rendez_vous_id=p['rendez_vous'])
        return qs

    def perform_create(self, serializer):
        d = serializer.validated_data
        m = svc.mouvement(d['article'], d['type'], d['quantite'], date=d.get('date'),
                          commentaire=d.get('commentaire', ''))
        serializer.instance = m


class LigneRecetteViewSet(StockViewSet):
    queryset = LigneRecette.objects.select_related('article', 'variante', 'prestation')
    serializer_class = LigneRecetteSerializer
    chemin_proprietaire = 'prestation__owner_email'

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.query_params.get('prestation'):
            try:
                qs = qs.filter(prestation_id=int(self.request.query_params['prestation']))
            except ValueError:
                raise ValidationError({'prestation': 'Identifiant de prestation attendu.'})
        return qs


class InventaireView(AccesMixin, APIView):
    permission_classes = StockViewSet.permission_classes

    def post(self, request):
        exiger_proprietaire(request)
        return Response(svc.inventaire(self.acces().owner_email, request.data.get('comptages')), status=201)


class SortiesProposeesView(AccesMixin, APIView):
    permission_classes = StockViewSet.permission_classes

    def get(self, request, pk):
        rdv = get_object_or_404(RendezVous, pk=pk, owner_email=self.acces().owner_email)
        return Response(svc.sorties_proposees(rdv))


class CoutDeRevientView(AccesMixin, APIView):
    """Coût de revient en direct : lisible même module stock désactivé (sans les matières)."""

    def get(self, request, pk):
        p = get_object_or_404(Prestation, pk=pk, owner_email=self.acces().owner_email)
        variante = None
        if request.query_params.get('variante'):
            variante = p.variantes.filter(pk=identifiant(request.query_params['variante'], 'variante')).first()
            if variante is None:
                raise ValidationError({'variante': 'Variante introuvable pour cette prestation.'})
        return Response(svc.cout_de_revient(p, variante))
