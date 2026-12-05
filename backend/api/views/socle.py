"""Vues du socle : référentiels, profil, partages, clients, prestations, connecteurs, aide."""
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import MethodNotAllowed, NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..acces import acces_de
from ..erreurs import Conflit
from ..models import (AdresseClient, ArticleAide, CanalVente, CategoriePrestation, Client, FicheSante,
                      HistoriquePrix, Metier, ModelePrestation, PartageComptable, Prestation, PrixCanal,
                      ProfilPro, TypeConnecteur, VariantePrestation)
from ..serializers.socle import (AdresseClientSerializer, ArticleAideSerializer, CanalVenteSerializer,
                                 CategoriePrestationSerializer, ClientSerializer, FicheSanteSerializer,
                                 HistoriquePrixSerializer, MetierSerializer, ModelePrestationSerializer,
                                 PartageComptableSerializer, PrestationSerializer, PrixCanalSerializer,
                                 ProfilProSerializer, TypeConnecteurSerializer, VariantePrestationSerializer)
from ..services import crochets
from ..services.prestations import dupliquer, historiser_changement, historiser_creation, utilisations
from ..services.profil import apres_creation_profil, copier_modeles, prestations_proposees
from .base import AccesMixin, ProViewSet, ReferentielViewSet, exiger_proprietaire


def vrai(valeur) -> bool | None:
    if valeur is None or valeur == '':
        return None
    return str(valeur).lower() in ('1', 'true', 'vrai', 'oui', 'yes')


# ── Référentiels ─────────────────────────────────────────────────────────────
class MetierViewSet(ReferentielViewSet):
    queryset = Metier.objects.all()
    serializer_class = MetierSerializer


class ModelePrestationViewSet(ReferentielViewSet):
    queryset = ModelePrestation.objects.select_related('metier')
    serializer_class = ModelePrestationSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        metier = self.request.query_params.get('metier')
        return qs.filter(metier_id=metier) if metier and metier.isdigit() else qs


# ── Profil ───────────────────────────────────────────────────────────────────
def profil_de(owner_email: str) -> ProfilPro | None:
    return ProfilPro.objects.filter(owner_email=owner_email).first()


class ProfilView(AccesMixin, APIView):
    """GET : profil du professionnel (ou de celui qui a invité le comptable). PUT : crée ou met à
    jour ; la création pose les canaux de départ. Changer de métier ne crée ni ne modifie aucune
    prestation (règle « Choisir un métier propose les prestations modèles »)."""

    def get(self, request):
        acces = acces_de(request)
        profil = profil_de(acces.owner_email)
        if profil is None:
            raise NotFound("Profil non encore créé : passez par l'assistant de démarrage.")
        return Response(ProfilProSerializer(profil, context=self.get_serializer_context()).data)

    @transaction.atomic
    def put(self, request):
        exiger_proprietaire(request)
        acces = acces_de(request)
        profil = profil_de(acces.owner_email)
        ser = ProfilProSerializer(profil, data=request.data, partial=profil is not None,
                                  context=self.get_serializer_context())
        ser.is_valid(raise_exception=True)
        avant = {'adresse_depart': profil.adresse_depart if profil else ''}
        if profil is None:
            profil = ser.save(owner_email=acces.owner_email)
            apres_creation_profil(profil)
            code = status.HTTP_201_CREATED
        else:
            profil = ser.save()
            code = status.HTTP_200_OK
        avant['latitude_saisie'] = 'latitude_depart' in ser.validated_data
        for fn in crochets.PROFIL_ENREGISTRE:
            fn(profil, avant)
        return Response(ProfilProSerializer(profil, context=self.get_serializer_context()).data, status=code)


class PrestationsProposeesView(AccesMixin, APIView):
    def get(self, request):
        acces = acces_de(request)
        profil = profil_de(acces.owner_email)
        return Response({'modeles': prestations_proposees(profil) if profil else []})


class PartageComptableViewSet(ProViewSet):
    """Le professionnel gère ses invitations ; le comptable voit celles qui le concernent."""

    queryset = PartageComptable.objects.all()
    serializer_class = PartageComptableSerializer

    def get_queryset(self):
        acces = self.acces()
        if self.request.method == 'GET' and acces.est_proprietaire:
            return self.queryset.filter(Q(owner_email=acces.owner_email) | Q(email_comptable=acces.user_email))
        return self.queryset.filter(owner_email=acces.owner_email)

    def perform_create(self, serializer):
        serializer.save(owner_email=self.acces().owner_email, invite_le=timezone.now())

    def perform_update(self, serializer):
        if serializer.instance.owner_email != self.acces().owner_email:
            raise NotFound()
        serializer.save()

    def perform_destroy(self, instance):
        if instance.owner_email != self.acces().owner_email:
            raise NotFound()
        instance.delete()


# ── Clients ──────────────────────────────────────────────────────────────────
class ClientViewSet(ProViewSet):
    queryset = Client.objects.all()
    serializer_class = ClientSerializer
    http_method_names = ProViewSet.http_method_names + ['put']  # PUT : fiche santé seulement

    def update(self, request, *args, **kwargs):
        if not kwargs.get('partial'):
            raise MethodNotAllowed('PUT')
        return super().update(request, *args, **kwargs)

    def get_queryset(self):
        qs = super().get_queryset()
        q = (self.request.query_params.get('recherche') or '').strip()
        if q:
            qs = qs.filter(Q(nom__icontains=q) | Q(prenom__icontains=q) | Q(email__icontains=q)
                           | Q(telephone__icontains=q))
        archive = vrai(self.request.query_params.get('archive'))
        if archive is not None:
            qs = qs.filter(archive=archive)
        return qs

    @action(detail=True, methods=['get'])
    def synthese(self, request, pk=None):
        from ..services.paiements import synthese_client
        return Response(synthese_client(self.get_object(), avec_risque=self.acces().est_proprietaire))

    @action(detail=True, methods=['get', 'post'], url_path='adresses')
    def adresses(self, request, pk=None):
        client = self.get_object()
        ctx = self.get_serializer_context()
        if request.method == 'GET':
            return Response(AdresseClientSerializer(client.adresses.all(), many=True, context=ctx).data)
        exiger_proprietaire(request)
        ser = AdresseClientSerializer(data=request.data, context=ctx)
        ser.is_valid(raise_exception=True)
        with transaction.atomic():
            adresse = ser.save(client=client)
            if adresse.par_defaut or not client.adresses.exclude(pk=adresse.pk).exists():
                definir_par_defaut(adresse)
        apres_enregistrement_adresse(adresse)
        return Response(AdresseClientSerializer(adresse, context=ctx).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['get', 'put'], url_path='fiche-sante')
    def fiche_sante(self, request, pk=None):
        """Fiche santé : professionnel seul (404 pour le comptable), jamais exportée."""
        acces = self.acces()
        if not acces.est_proprietaire:
            raise NotFound()
        client = self.get_object()
        fiche = FicheSante.objects.filter(client=client).first()
        if request.method == 'GET':
            if fiche is None:
                raise NotFound('Pas de fiche santé pour ce client.')
            return Response(FicheSanteSerializer(fiche, context=self.get_serializer_context()).data)
        profil = profil_de(acces.owner_email)
        if profil is None or not profil.donnees_sante_possibles():
            raise ValidationError({'detail': "Aucun métier de votre profil ne prévoit de données de santé : "
                                             "la fiche santé n'est pas disponible."})
        ser = FicheSanteSerializer(fiche, data=request.data, context=self.get_serializer_context())
        ser.is_valid(raise_exception=True)
        fiche = ser.save(client=client, mis_a_jour_le=timezone.now())
        return Response(FicheSanteSerializer(fiche, context=self.get_serializer_context()).data,
                        status=status.HTTP_200_OK)


def definir_par_defaut(adresse: AdresseClient) -> None:
    """Règle « Une seule adresse par défaut »."""
    AdresseClient.objects.filter(client=adresse.client).exclude(pk=adresse.pk).update(par_defaut=False)
    if not adresse.par_defaut:
        adresse.par_defaut = True
        adresse.save(update_fields=['par_defaut'])


def apres_enregistrement_adresse(adresse: AdresseClient) -> None:
    """Lance le géocodage si la tâche existe (lot des déplacements)."""
    from .. import taches
    if 'geocoder_adresse' in taches.REGISTRE:
        taches.lancer_si_libre('geocoder_adresse', adresse.pk, adresse.client.owner_email)


class AdresseViewSet(ProViewSet):
    queryset = AdresseClient.objects.select_related('client')
    serializer_class = AdresseClientSerializer
    chemin_proprietaire = 'client__owner_email'
    http_method_names = ['get', 'patch', 'delete', 'head', 'options']

    def perform_update(self, serializer):
        avant = serializer.instance.texte_complet()
        with transaction.atomic():
            adresse = serializer.save()
            if serializer.validated_data.get('par_defaut'):
                definir_par_defaut(adresse)
        if adresse.texte_complet() != avant and 'latitude' not in serializer.validated_data:
            apres_enregistrement_adresse(adresse)

    def perform_destroy(self, instance):
        usages = []
        for h in crochets.UTILISATIONS_ADRESSE:
            usages += h(instance)
        if usages:
            raise Conflit('Adresse utilisée par un rendez-vous : suppression impossible.', utilisations=usages)
        instance.delete()


# ── Prestations ──────────────────────────────────────────────────────────────
class CategoriePrestationViewSet(ProViewSet):
    queryset = CategoriePrestation.objects.all()
    serializer_class = CategoriePrestationSerializer


class PrestationViewSet(ProViewSet):
    queryset = Prestation.objects.select_related('categorie')
    serializer_class = PrestationSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        p = self.request.query_params
        for champ in ('active', 'archivee'):
            v = vrai(p.get(champ))
            if v is not None:
                qs = qs.filter(**{champ: v})
        return qs

    def perform_create(self, serializer):
        serializer.validated_data.pop('rdv_futurs_suivent', None)
        p = serializer.save(owner_email=self.acces().owner_email)
        historiser_creation(p, self.acces().user_email)

    @transaction.atomic
    def perform_update(self, serializer):
        suivent = serializer.validated_data.pop('rdv_futurs_suivent', False)
        avant = {'prix_ttc': serializer.instance.prix_ttc, 'taux_tva': serializer.instance.taux_tva}
        p = serializer.save()
        historiser_changement(p, avant, self.acces().user_email, suivent)

    def perform_destroy(self, instance):
        usages = utilisations(instance)
        if usages:
            raise Conflit('Prestation déjà utilisée dans un rendez-vous : elle ne peut pas être supprimée. '
                          'Archivez-la : elle disparaîtra des choix et restera dans l’historique.',
                          proposition='archiver', utilisations=usages)
        instance.delete()

    @action(detail=False, methods=['post'], url_path='depuis-modeles')
    def depuis_modeles(self, request):
        exiger_proprietaire(request)
        ids = request.data.get('modeles')
        if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
            raise ValidationError({'modeles': 'Attendu : la liste des identifiants des modèles cochés.'})
        acces = self.acces()
        creees, ignores = copier_modeles(acces.owner_email, acces.user_email, ids)
        return Response({'creees': PrestationSerializer(creees, many=True, context=self.get_serializer_context()).data,
                         'ignores': ignores}, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def dupliquer(self, request, pk=None):
        exiger_proprietaire(request)
        copie = dupliquer(self.get_object(), self.acces().user_email)
        return Response({'prestation': copie.pk}, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def archiver(self, request, pk=None):
        exiger_proprietaire(request)
        p = self.get_object()
        archivee = vrai(request.data.get('archivee'))
        p.archivee = True if archivee is None else archivee
        p.save(update_fields=['archivee'])
        return Response(PrestationSerializer(p, context=self.get_serializer_context()).data)

    @action(detail=True, methods=['get', 'post'])
    def variantes(self, request, pk=None):
        p = self.get_object()
        ctx = self.get_serializer_context()
        if request.method == 'GET':
            qs = p.variantes.all()
            archivee = vrai(request.query_params.get('archivee'))
            if archivee is not None:
                qs = qs.filter(archivee=archivee)
            return Response(VariantePrestationSerializer(qs, many=True, context=ctx).data)
        exiger_proprietaire(request)
        ser = VariantePrestationSerializer(data=request.data, context=ctx)
        ser.is_valid(raise_exception=True)
        ser.validated_data.pop('rdv_futurs_suivent', None)
        with transaction.atomic():
            v = ser.save(prestation=p)
            historiser_creation(v, self.acces().user_email)
        return Response(VariantePrestationSerializer(v, context=ctx).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['get'], url_path='historique-prix')
    def historique_prix(self, request, pk=None):
        p = self.get_object()
        page = self.paginate_queryset(p.historique_prix.select_related('variante'))
        data = HistoriquePrixSerializer(page, many=True).data
        return self.get_paginated_response(data)


class VarianteViewSet(ProViewSet):
    queryset = VariantePrestation.objects.select_related('prestation')
    serializer_class = VariantePrestationSerializer
    chemin_proprietaire = 'prestation__owner_email'
    http_method_names = ['get', 'patch', 'delete', 'head', 'options']

    @transaction.atomic
    def perform_update(self, serializer):
        suivent = serializer.validated_data.pop('rdv_futurs_suivent', False)
        avant = {'prix_ttc': serializer.instance.prix_ttc, 'taux_tva': serializer.instance.prestation.taux_tva}
        v = serializer.save()
        historiser_changement(v, avant, self.acces().user_email, suivent)

    def perform_destroy(self, instance):
        usages = utilisations(instance)
        if usages:
            raise Conflit('Variante déjà utilisée dans un rendez-vous : archivez-la plutôt.',
                          proposition='archiver', utilisations=usages)
        # Sa recette propre part avec elle (règle « Prestation utilisée archivée, jamais supprimée »).
        if hasattr(instance, 'recette'):
            instance.recette.all().delete()
        instance.delete()


class CanalVenteViewSet(ProViewSet):
    queryset = CanalVente.objects.all()
    serializer_class = CanalVenteSerializer


class PrixCanalViewSet(ProViewSet):
    queryset = PrixCanal.objects.select_related('prestation', 'canal')
    serializer_class = PrixCanalSerializer
    chemin_proprietaire = 'prestation__owner_email'

    def get_queryset(self):
        qs = super().get_queryset()
        prestation = self.request.query_params.get('prestation')
        return qs.filter(prestation_id=prestation) if prestation and prestation.isdigit() else qs


# ── Connecteurs et aide ──────────────────────────────────────────────────────
class TypeConnecteurViewSet(ReferentielViewSet):
    queryset = TypeConnecteur.objects.select_related('guide')
    serializer_class = TypeConnecteurSerializer
    pagination_class = None

    def get_queryset(self):
        qs = super().get_queryset()
        if not self.acces().est_admin:
            qs = qs.exclude(statut='retire')
        p = self.request.query_params
        if p.get('categorie'):
            qs = qs.filter(categorie=p['categorie'])
        if p.get('statut'):
            qs = qs.filter(statut=p['statut'])
        return qs


class ArticleAideViewSet(ReferentielViewSet):
    """Articles d'aide : un article non publié n'est lu que par les administrateurs. (Recherche,
    rendu assaini et ordre de la page d'aide : lot 17.)"""

    queryset = ArticleAide.objects.all()
    serializer_class = ArticleAideSerializer
    lookup_field = 'slug'

    def get_queryset(self):
        qs = super().get_queryset()
        if not self.acces().est_admin:
            qs = qs.filter(publie=True)
        return qs

    def perform_destroy(self, instance):
        if instance.connecteurs_guides.filter(statut='disponible').exists():
            raise Conflit("Cet article est le guide d'un connecteur disponible : il ne peut pas être supprimé.")
        instance.delete()
