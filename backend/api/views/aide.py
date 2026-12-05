"""Vues de l'aide (lot 17, DECISIONS.md D23) : accueil ordonné, articles (recherche, rendu assaini),
illustrations (service storage, espace commun de l'aide). Lecture : tout membre ; écriture : admins."""
import uuid

from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from .. import storage_client
from ..erreurs import Conflit
from ..models import ArticleAide, IllustrationAide
from ..serializers.socle import ArticleAideDetailSerializer, ArticleAideSerializer, IllustrationAideSerializer
from ..services import aide as svc
from .base import AccesMixin, ReferentielViewSet
from .bons import servir

# Espace storage commun de l'aide : pas celui d'un professionnel (les illustrations sont lues par tous).
ESPACE_AIDE = 'aide-commune@pro-domicile'
SIGNATURES = {'image/png': (b'\x89PNG\r\n\x1a\n',), 'image/jpeg': (b'\xff\xd8\xff',),
              'image/gif': (b'GIF87a', b'GIF89a'), 'image/webp': (b'RIFF',)}


def type_reel(debut: bytes) -> str | None:
    """Type d'image reconnu sur les premiers octets (le type déclaré par le navigateur ne suffit pas)."""
    for type_, signatures in SIGNATURES.items():
        if any(debut.startswith(s) for s in signatures):
            if type_ == 'image/webp' and debut[8:12] != b'WEBP':
                continue
            return type_
    return None


class AideAccueilView(AccesMixin, APIView):
    """Règle « Ordre de la page d'aide » : guides des connecteurs reliés, autres disponibles, « bientôt »,
    puis articles par catégorie ; table écran → ancre pour le bouton « ? »."""

    def get(self, request):
        a = self.acces()
        return Response(svc.accueil(a.owner_email, a.est_admin))


class ArticleAideViewSet(ReferentielViewSet):
    """Articles d'aide : un article non publié n'est lu que par les administrateurs. Recherche plein texte
    (`q`, insensible aux accents), filtre `categorie` ; un article lu est rendu assaini par le serveur."""

    queryset = ArticleAide.objects.all()
    serializer_class = ArticleAideSerializer
    lookup_field = 'slug'

    def get_queryset(self):
        qs = super().get_queryset()
        if not self.acces().est_admin:
            qs = qs.filter(publie=True)
        if self.action == 'list' and self.request.query_params.get('categorie'):
            categorie = self.request.query_params['categorie']
            if categorie not in dict(ArticleAide.CATEGORIES):
                raise ValidationError({'categorie': 'Catégorie inconnue : ' + ', '.join(dict(ArticleAide.CATEGORIES)) + '.'})
            qs = qs.filter(categorie=categorie)
        if self.action == 'retrieve':
            qs = qs.prefetch_related('illustrations')
        return qs

    def get_serializer_class(self):
        return ArticleAideDetailSerializer if self.action == 'retrieve' else ArticleAideSerializer

    def list(self, request, *args, **kwargs):
        articles = svc.rechercher(self.get_queryset(), request.query_params.get('q', ''))
        page = self.paginate_queryset(articles)
        if page is not None:
            return self.get_paginated_response(self.get_serializer(page, many=True).data)
        return Response(self.get_serializer(articles, many=True).data)

    def perform_destroy(self, instance):
        if instance.connecteurs_guides.filter(statut='disponible').exists():
            raise Conflit("Cet article est le guide d'un connecteur disponible : il ne peut pas être supprimé.")
        for ill in instance.illustrations.all():
            try:
                storage_client.supprimer(ESPACE_AIDE, ill.fichier)
            except storage_client.StorageIndisponible:
                pass  # le fichier reste dans l'espace de l'aide, sans lien : sans conséquence
        instance.delete()


class IllustrationAideViewSet(ReferentielViewSet):
    """Illustrations d'aide : dépôt par les administrateurs (multipart `fichier`, `article`, `legende`,
    `ordre`), octets dans storage, lecture par `fichier/` (jeton en en-tête)."""

    queryset = IllustrationAide.objects.select_related('article')
    serializer_class = IllustrationAideSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        qs = super().get_queryset()
        if not self.acces().est_admin:
            qs = qs.filter(article__publie=True)
        if self.request.query_params.get('article'):
            qs = qs.filter(article__slug=self.request.query_params['article'])
        return qs

    def perform_create(self, serializer):
        f = self.request.FILES.get('fichier')
        if f is None:
            raise ValidationError({'fichier': 'Ce champ est obligatoire : déposez une image.'})
        if f.size > IllustrationAide.TAILLE_MAX:
            raise ValidationError({'fichier': 'Image trop grosse : 5 Mo au plus.'})
        octets = f.read()
        type_ = type_reel(octets[:16])
        if type_ is None:
            raise ValidationError({'fichier': 'Type refusé : PNG, JPEG, WebP ou GIF seulement.'})
        article = serializer.validated_data['article']
        chemin = f'aide/{article.slug}/{uuid.uuid4().hex[:12]}.{IllustrationAide.TYPES[type_]}'
        try:
            storage_client.deposer(ESPACE_AIDE, chemin, octets, type_)
        except storage_client.StorageIndisponible as exc:
            raise Conflit(str(exc))
        serializer.save(fichier=chemin)

    def perform_destroy(self, instance):
        try:
            storage_client.supprimer(ESPACE_AIDE, instance.fichier)
        except storage_client.StorageIndisponible as exc:
            raise Conflit(str(exc))
        instance.delete()

    @action(detail=True, methods=['get'])
    def fichier(self, request, pk=None):
        ill = self.get_object()
        if not ill.fichier:
            raise NotFound('Aucun fichier.')
        return servir(ESPACE_AIDE, ill.fichier, ill.fichier.rsplit('/', 1)[-1])
