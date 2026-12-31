"""Vues des rendez-vous : liste/agenda, lignes, cycle de vie, clôture, réouverture, accueil."""
from datetime import date

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from ..erreurs import Conflit
from ..models import AdresseClient, Client, LigneRdv, Prestation, RendezVous, VariantePrestation
from ..serializers.rdv import (LigneRdvSerializer, ReouvertureRdvSerializer, RendezVousSerializer,
                               valider_ligne_depuis)
from ..services import rdv as svc
from ..services.ecriture_agenda import signaler, signaler_suppression
from .base import AccesMixin, ProViewSet, exiger_proprietaire, identifiant


def vrai(v) -> bool:
    return str(v).lower() in ('true', '1', 'oui', 'on')


def regle_depuis(rdv, action, prestation=None):
    """Règle d'import « toujours comme ça » : agenda source + titre (partie prestation) de l'événement."""
    from ..models import RegleImport
    from ..services.agenda import separer_titre
    if not rdv.titre_externe:
        raise ValidationError({'toujours': 'Ce rendez-vous ne vient pas d’un agenda : aucune règle à mémoriser.'})
    _, motif = separer_titre(rdv.titre_externe)
    RegleImport.objects.update_or_create(
        owner_email=rdv.owner_email, agenda_source=rdv.agenda_externe or rdv.source,
        motif_titre=(motif or rdv.titre_externe)[:160],
        defaults={'action': action, 'active': True, 'prestation_defaut': prestation})


def lire_date(valeur, nom):
    if not valeur:
        return None
    try:
        return date.fromisoformat(valeur)
    except ValueError:
        raise ValidationError({nom: 'Date attendue au format AAAA-MM-JJ.'})


class RendezVousViewSet(ProViewSet):
    queryset = (RendezVous.objects.select_related('client', 'adresse', 'canal')
                .prefetch_related('lignes__prestation', 'lignes__variante'))
    serializer_class = RendezVousSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        p = self.request.query_params
        du, au = lire_date(p.get('du'), 'du'), lire_date(p.get('au'), 'au')
        if du:
            qs = qs.filter(debut__gte=svc.bornes_du_jour(du)[0])
        if au:
            qs = qs.filter(debut__lt=svc.bornes_du_jour(au)[1])
        if p.get('statut'):
            statuts = p['statut'].split(',')
            inconnus = set(statuts) - set(dict(RendezVous.STATUTS))
            if inconnus:
                raise ValidationError({'statut': f'Statut inconnu : {", ".join(sorted(inconnus))}.'})
            qs = qs.filter(statut__in=statuts)
        if p.get('client'):
            if not p['client'].isdigit():
                raise ValidationError({'client': 'Identifiant de client attendu.'})
            qs = qs.filter(client_id=int(p['client']))
        return qs

    def _rendu(self, rdv, code=status.HTTP_200_OK):
        rdv = self.get_queryset().get(pk=rdv.pk)
        data = dict(self.get_serializer(rdv).data)
        data['avertissements'] = svc.avertissements(rdv)
        return Response(data, status=code)

    def create(self, request, *args, **kwargs):
        exiger_proprietaire(request)
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        donnees = dict(ser.validated_data)
        prestations = donnees.pop('prestations', [])
        if 'debut' not in donnees:
            raise ValidationError({'debut': 'Ce champ est obligatoire.'})
        a_qualifier_maintenant = donnees.pop('qualifier', False)
        with transaction.atomic():
            rdv = svc.creer_rdv(self.acces().owner_email, donnees, prestations)
            if a_qualifier_maintenant:
                rdv = svc.qualifier(rdv, self.acces())
        signaler(rdv)  # règle « Écriture vers l'agenda quand l'app fait foi »
        return self._rendu(rdv, status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        exiger_proprietaire(request)
        rdv = self.get_object()
        svc.exiger_modifiable(rdv)
        ser = self.get_serializer(rdv, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save(modifie_dans_app_le=timezone.now())
        signaler(rdv)
        return self._rendu(rdv)

    def destroy(self, request, *args, **kwargs):
        exiger_proprietaire(request)
        rdv = self.get_object()
        svc.exiger_modifiable(rdv)
        with transaction.atomic():
            signaler_suppression(rdv)
            return super().destroy(request, *args, **kwargs)

    # ── Lignes ──
    @action(detail=True, methods=['get', 'post'])
    def lignes(self, request, pk=None):
        rdv = self.get_object()
        ctx = self.get_serializer_context()
        if request.method == 'GET':
            return Response(LigneRdvSerializer(rdv.lignes.select_related('prestation', 'variante'), many=True,
                                               context=ctx).data)
        exiger_proprietaire(request)
        svc.exiger_modifiable(rdv)
        ser = LigneRdvSerializer(data=request.data, context=ctx)
        ser.is_valid(raise_exception=True)
        if 'prestation' not in ser.validated_data:
            raise ValidationError({'prestation': 'Ce champ est obligatoire.'})
        ligne = svc.ajouter_ligne(rdv, **ser.validated_data)
        return Response(LigneRdvSerializer(ligne, context=ctx).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['get'])
    def reouvertures(self, request, pk=None):
        return Response(ReouvertureRdvSerializer(self.get_object().reouvertures.all(), many=True).data)

    # ── Cycle de vie ──
    def _action(self, request, nom):
        exiger_proprietaire(request)
        rdv = svc.transition(self.get_object(), nom, self.acces(), request.data)
        return self._rendu(rdv)

    @action(detail=True, methods=['post'])
    def qualifier(self, request, pk=None):
        """Qualifie un RDV importé : client, adresse, prestation ; « toujours » crée une règle d'import."""
        exiger_proprietaire(request)
        rdv = self.get_object()
        prestation = variante = client = adresse = None
        owner = self.acces().owner_email
        if request.data.get('prestation') is not None:
            prestation = Prestation.objects.filter(pk=identifiant(request.data['prestation'], 'prestation'),
                                                   owner_email=owner).first()
            if prestation is None:
                raise ValidationError({'prestation': 'Prestation introuvable.'})
        if request.data.get('variante') is not None:
            variante = VariantePrestation.objects.filter(pk=identifiant(request.data['variante'], 'variante'),
                                                         prestation__owner_email=owner).first()
            if variante is None:
                raise ValidationError({'variante': 'Variante introuvable.'})
        if request.data.get('client') is not None:
            client = Client.objects.filter(pk=identifiant(request.data['client'], 'client'), owner_email=owner).first()
            if client is None:
                raise ValidationError({'client': 'Client introuvable.'})
        if request.data.get('adresse') is not None:
            adresse = AdresseClient.objects.filter(pk=identifiant(request.data['adresse'], 'adresse'),
                                                   client=client or rdv.client).first()
            if adresse is None:
                raise ValidationError({'adresse': 'Cette adresse n’est pas une adresse de ce client.'})
        toujours = vrai(request.data.get('toujours'))
        if toujours and prestation is None:
            raise ValidationError({'prestation': '« Toujours comme ça » demande une prestation à appliquer.'})
        with transaction.atomic():
            if client is not None or adresse is not None:
                rdv.client = client or rdv.client
                rdv.adresse = adresse if adresse is not None else (rdv.adresse if client is None else None)
                rdv.save(update_fields=['client', 'adresse'])
            rdv = svc.qualifier(rdv, self.acces(), prestation, variante)
            if toujours:
                regle_depuis(rdv, 'qualifier_avec_prestation', prestation)
            signaler(rdv)  # titre complété (prestation) ou RDV importé devenu « prévu »
        return self._rendu(rdv)

    @action(detail=True, methods=['post'])
    def ignorer(self, request, pk=None):
        """Ignore un événement importé ; « toujours » crée une règle d'import."""
        exiger_proprietaire(request)
        with transaction.atomic():
            rdv = svc.transition(self.get_object(), 'ignorer', self.acces(), request.data)
            if vrai(request.data.get('toujours')):
                regle_depuis(rdv, 'ignorer')
        return self._rendu(rdv)

    @action(detail=True, methods=['post'])
    def confirmer(self, request, pk=None):
        return self._action(request, 'confirmer')

    @action(detail=True, methods=['post'])
    def effectuer(self, request, pk=None):
        return self._action(request, 'effectuer')

    @action(detail=True, methods=['post'])
    def annuler(self, request, pk=None):
        exiger_proprietaire(request)
        corps = dict(request.data.items()) if hasattr(request.data, 'items') else {}
        rdv = svc.transition(self.get_object(), 'annuler', self.acces(), corps)
        signaler(rdv)
        reponse = self._rendu(rdv)
        if corps.get('_annulation'):
            from ..models import Annulation
            from ..serializers.paiements import AnnulationSerializer
            reponse.data['annulation'] = AnnulationSerializer(Annulation.objects.get(pk=corps['_annulation']),
                                                              context=self.get_serializer_context()).data
            reponse.data['issue_proposee'] = corps.get('_issue_proposee')
        return reponse

    @action(detail=True, methods=['get', 'post'], url_path='lien-paiement')
    def lien_paiement(self, request, pk=None):
        """GET : liens déjà créés. POST : crée un lien de paiement Stripe (avance ou solde) ; `renvoyer` (id
        d'un lien) le renvoie par email sans en créer un autre."""
        from ..models import LienPaiement
        from ..services import liens_paiement as svc_liens
        from ..services.stripe import ErreurStripe
        rdv = self.get_object()
        if request.method == 'GET':
            return Response([svc_liens.reponse(l) for l in rdv.liens_paiement.all()[:20]])
        exiger_proprietaire(request)
        d = request.data
        renvoyer = d.get('renvoyer')
        try:
            if renvoyer:
                lien = rdv.liens_paiement.filter(pk=renvoyer).first()
                if lien is None:
                    raise NotFound('Lien introuvable pour ce RDV.')
                svc_liens.envoyer(lien, request)
                return Response(svc_liens.reponse(lien))
            r = svc_liens.creer_lien(rdv, d.get('nature') or None, d.get('montant'),
                                     str(d.get('envoyer_email', '')).lower() in ('true', '1', 'on'), request)
        except ErreurStripe as exc:
            raise Conflit(exc.message)
        return Response(r, status=201)

    @action(detail=True, methods=['get'], url_path='annulation-proposee')
    def annulation_proposee(self, request, pk=None):
        from ..services.paiements import proposer_annulation
        initiative = request.query_params.get('initiative')
        if initiative not in ('client', 'pro'):
            raise ValidationError({'initiative': 'Initiative attendue : client ou pro.'})
        return Response(proposer_annulation(self.get_object(), initiative))

    @action(detail=True, methods=['post'], url_path='non-honore')
    def non_honore(self, request, pk=None):
        return self._action(request, 'non_honore')

    # ── Clôture ──
    @action(detail=True, methods=['get'])
    def cloture(self, request, pk=None):
        return Response(svc.preparer_cloture(self.get_object()))

    @action(detail=True, methods=['post'])
    def cloturer(self, request, pk=None):
        exiger_proprietaire(request)
        rdv = self.get_object()
        resultat = svc.cloturer(rdv, request.data, self.acces(), valider_ligne_depuis(self.get_serializer_context()))
        return Response(resultat)

    @action(detail=True, methods=['post'])
    def rouvrir(self, request, pk=None):
        exiger_proprietaire(request)
        trace = svc.rouvrir(self.get_object(), request.data.get('motif'), self.acces())
        return Response(ReouvertureRdvSerializer(trace).data, status=status.HTTP_201_CREATED)


class LigneRdvViewSet(ProViewSet):
    queryset = LigneRdv.objects.select_related('rendez_vous', 'prestation', 'variante')
    serializer_class = LigneRdvSerializer
    chemin_proprietaire = 'rendez_vous__owner_email'
    http_method_names = ['get', 'patch', 'delete', 'head', 'options']

    def get_queryset(self):
        qs = super().get_queryset()
        rdv = self.request.query_params.get('rendez_vous')
        if rdv and rdv.isdigit():
            qs = qs.filter(rendez_vous_id=int(rdv))
        return qs

    def perform_update(self, serializer):
        d = serializer.validated_data
        svc.modifier_ligne(serializer.instance, d.get('quantite'), d.get('remise'))

    @transaction.atomic
    def perform_destroy(self, instance):
        svc.exiger_modifiable(instance.rendez_vous)
        instance.delete()


class AujourdhuiView(AccesMixin, APIView):
    def get(self, request):
        jour = lire_date(request.query_params.get('date'), 'date')
        return Response(svc.aujourdhui(self.acces().owner_email, jour))
