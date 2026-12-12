"""Vues des bons cadeaux, de leurs utilisations, des attestations de plateforme, des événements de
webhook, de l'import de relevé de plateforme et du webhook Stripe (seule route publique)."""
import json
import uuid

from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .. import storage_client
from ..erreurs import Conflit
from ..models import AttestationPlateforme, BonCadeau, CanalVente, Connexion, EvenementWebhook, ProfilPro, UtilisationBon
from ..serializers.bons import (AttestationPlateformeSerializer, BonCadeauSerializer, EvenementWebhookSerializer,
                                UtilisationBonSerializer)
from ..services import bons as svc
from ..services import releves
from ..services import stripe as svc_stripe
from .base import AccesMixin, ProViewSet, exiger_proprietaire, identifiant

TYPES_DOCUMENT = {'application/pdf': 'pdf', 'image/jpeg': 'jpg', 'image/png': 'png'}
TAILLE_DOCUMENT = 10 * 1024 * 1024
TAILLE_RELEVE = 10 * 1024 * 1024


def servir(owner_email: str, chemin: str, nom: str) -> HttpResponse:
    """Fichier relu dans storage par le serveur (le navigateur ne parle qu'à l'API, jeton en en-tête)."""
    try:
        octets, type_ = storage_client.lire(owner_email, chemin)
    except storage_client.StorageIndisponible as exc:
        raise Conflit(str(exc))
    rep = HttpResponse(octets, content_type=type_)
    rep['Content-Disposition'] = f'inline; filename="{nom}"'
    return rep


def un_an_apres(d):
    try:
        return d.replace(year=d.year + 1)
    except ValueError:  # 29 février
        return d.replace(year=d.year + 1, day=28)


class BonCadeauViewSet(ProViewSet):
    queryset = BonCadeau.objects.select_related('prestation_offerte')
    serializer_class = BonCadeauSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        statut = self.request.query_params.get('statut')
        if statut:
            if statut not in dict(BonCadeau.STATUTS):
                raise ValidationError({'statut': 'Statut inconnu.'})
            qs = qs.filter(statut=statut)
        return qs

    def perform_create(self, serializer):
        from ..services.paiements import enregistrer
        owner = self.acces().owner_email
        d = serializer.validated_data
        moyen = d.pop('moyen_paiement', '') or ''
        profil = ProfilPro.objects.filter(owner_email=owner).first()
        vendu = d.get('vendu_le') or timezone.localdate()
        with transaction.atomic():
            vente = None
            if moyen:
                vente = enregistrer(owner, source='manuel', nature='vente_bon_cadeau', moyen=moyen,
                                    montant_brut=d['montant_initial'], date_encaissement=timezone.now(),
                                    libelle='Vente de bon cadeau', payeur_nom=d['acheteur_nom'][:160],
                                    payeur_email=d.get('acheteur_email', ''))
            bon = serializer.save(
                owner_email=owner, code=d.get('code') or svc.nouveau_code(owner), vendu_le=vendu,
                valable_jusqu_au=d.get('valable_jusqu_au') or un_an_apres(vendu),
                nature_tva=d.get('nature_tva') or (profil.bon_cadeau_nature_tva_defaut if profil else 'usages_multiples'),
                paiement_vente=vente)
        self.message_pdf = svc.deposer_pdf(bon)

    def create(self, request, *args, **kwargs):
        rep = super().create(request, *args, **kwargs)
        if getattr(self, 'message_pdf', ''):
            rep.data['avertissement'] = f'Bon enregistré, mais le PDF n’a pas pu être déposé : {self.message_pdf}'
        return rep

    def perform_destroy(self, instance):
        if instance.utilisations.exists() or instance.paiement_vente_id:
            raise Conflit('Ce bon a déjà été vendu ou utilisé : annulez-le plutôt (le solde sera remboursé).')
        instance.delete()

    @action(detail=True, methods=['post'])
    def annuler(self, request, pk=None):
        exiger_proprietaire(request)
        return Response(svc.annuler(self.get_object()))

    @action(detail=True, methods=['get'])
    def pdf(self, request, pk=None):
        bon = self.get_object()
        if not bon.pdf:
            if svc.deposer_pdf(bon):
                raise Conflit('Le PDF n’a pas pu être produit (stockage indisponible). Réessayez plus tard.')
        return servir(bon.owner_email, bon.pdf, f'bon-{bon.code}.pdf')


class UtilisationBonViewSet(ProViewSet):
    """Utilisation d'un bon sur un RDV (en général par la clôture). Corriger une utilisation
    recalcule le statut du bon ; un RDV clôturé ne se touche plus."""

    queryset = UtilisationBon.objects.select_related('bon', 'rendez_vous')
    serializer_class = UtilisationBonSerializer
    chemin_proprietaire = 'bon__owner_email'

    def perform_create(self, serializer):
        d = serializer.validated_data
        if d['rendez_vous'].statut in ('cloture', 'annule', 'ignore'):
            raise Conflit('Ce rendez-vous est clôturé, annulé ou ignoré : utilisez le bon à sa clôture ou rouvrez-le.')
        serializer.instance = svc.utiliser(d['bon'], d['rendez_vous'], d['montant_utilise'], d.get('date'))

    def perform_update(self, serializer):
        u = serializer.instance
        if u.rendez_vous.statut == 'cloture':
            raise Conflit('Le rendez-vous est clôturé : cette utilisation ne se modifie plus.')
        if 'bon' in serializer.validated_data and serializer.validated_data['bon'] != u.bon:
            raise ValidationError({'bon': 'Le bon d’une utilisation ne change pas : supprimez-la et recommencez.'})
        with transaction.atomic():
            bon = BonCadeau.objects.select_for_update().get(pk=u.bon_id)
            montant = serializer.validated_data.get('montant_utilise', u.montant_utilise)
            svc.verifier_utilisable(bon, montant, sauf=u)
            serializer.save()
            svc.recalculer_statut(bon)

    def perform_destroy(self, instance):
        if instance.rendez_vous.statut == 'cloture':
            raise Conflit('Le rendez-vous est clôturé : cette utilisation ne se supprime plus. Rouvrez-le d’abord.')
        bon = instance.bon
        with transaction.atomic():
            instance.delete()
            svc.recalculer_statut(bon)


class EvenementWebhookViewSet(ProViewSet):
    queryset = EvenementWebhook.objects.all()
    serializer_class = EvenementWebhookSerializer
    lisible_par_comptable = False
    http_method_names = ['get', 'head', 'options']


class AttestationPlateformeViewSet(ProViewSet):
    queryset = AttestationPlateforme.objects.select_related('canal')
    serializer_class = AttestationPlateformeSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def _document(self, obj):
        f = self.request.FILES.get('fichier')
        if f is None:
            return
        type_ = (f.content_type or '').split(';')[0]
        if type_ not in TYPES_DOCUMENT:
            raise ValidationError({'fichier': 'Document attendu : PDF, JPEG ou PNG.'})
        if f.size > TAILLE_DOCUMENT:
            raise ValidationError({'fichier': 'Document trop gros : 10 Mo au plus.'})
        try:
            obj.document = storage_client.deposer(
                obj.owner_email, f'attestations/{obj.canal_id}-{obj.annee}-{uuid.uuid4().hex[:8]}.{TYPES_DOCUMENT[type_]}',
                f.read(), type_)
        except storage_client.StorageIndisponible as exc:
            raise Conflit(str(exc))
        obj.save(update_fields=['document'])

    def perform_create(self, serializer):
        with transaction.atomic():
            self._document(serializer.save(owner_email=self.acces().owner_email))

    def perform_update(self, serializer):
        with transaction.atomic():
            self._document(serializer.save())

    @action(detail=True, methods=['get'])
    def fichier(self, request, pk=None):
        a = self.get_object()
        if not a.document:
            raise NotFound('Aucun document joint.')
        return servir(a.owner_email, a.document, a.document.rsplit('/', 1)[-1])


class RelevePlateformeView(AccesMixin, APIView):
    """Import d'un relevé de versements (CSV ou Excel) : un paiement par versement, sans doublon."""

    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request):
        exiger_proprietaire(request)
        owner = self.acces().owner_email
        canal = CanalVente.objects.filter(pk=identifiant(request.data.get('canal') or 0, 'canal'), owner_email=owner).first()
        if canal is None:
            raise ValidationError({'canal': 'Canal introuvable.'})
        if canal.type != 'plateforme':
            raise ValidationError({'canal': 'Un relevé de versements concerne un canal de type plateforme.'})
        f = request.FILES.get('fichier')
        if f is None:
            raise ValidationError({'fichier': 'Joignez le relevé (CSV ou Excel).'})
        if f.size > TAILLE_RELEVE:
            raise ValidationError({'fichier': 'Relevé trop gros : 10 Mo au plus.'})
        octets = f.read()
        ext = 'xlsx' if f.name.lower().endswith('.xlsx') else 'csv'
        try:
            chemin = storage_client.deposer(owner, f'releves/{canal.pk}-{uuid.uuid4().hex}.{ext}', octets,
                                            'text/csv' if ext == 'csv' else
                                            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        except storage_client.StorageIndisponible as exc:
            raise Conflit(str(exc))
        with transaction.atomic():
            resultat = releves.importer(owner, canal, octets, f.name, chemin)
        return Response({k: v for k, v in resultat.items() if k != 'paiements'}, status=status.HTTP_201_CREATED)


class StripeWebhookView(APIView):
    """ROUTE PUBLIQUE (décision de la feuille de route, lot 8) : appelée par Stripe, pas par un
    utilisateur. La connexion est désignée par le jeton de l'adresse ; la signature est vérifiée
    avec le secret de webhook de CETTE connexion. Jeton inconnu → 404 sans détail ; signature
    invalide → 400 sans rien écrire ; événement déjà reçu → 200. Le jeton n'est jamais journalisé."""

    authentication_classes = []
    permission_classes = [AllowAny]
    parser_classes = [JSONParser]  # le corps brut est relu tel quel pour la signature

    def post(self, request, jeton):
        c = Connexion.objects.filter(jeton_webhook=jeton, type__slug='stripe').select_related('type').first() \
            if 8 <= len(jeton) <= 64 else None
        if c is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        corps = request.body
        try:
            svc_stripe.verifier_signature(corps, request.META.get('HTTP_STRIPE_SIGNATURE', ''), c.secret('secret_webhook'))
            evt = json.loads(corps)
        except (svc_stripe.SignatureInvalide, ValueError):
            return Response({'recu': False}, status=status.HTTP_400_BAD_REQUEST)
        if not isinstance(evt, dict):
            return Response({'recu': False}, status=status.HTTP_400_BAD_REQUEST)
        svc_stripe.traiter_evenement(c, evt)
        return Response({'recu': True})
