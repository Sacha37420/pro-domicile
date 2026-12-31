"""Vues des paiements, affectations, rapprochement, factures, À traiter, réservations payées."""
from decimal import Decimal

from django.db import transaction
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .. import taches
from ..erreurs import Conflit
from ..models import Affectation, Annulation, Facture, Paiement, RendezVous
from ..permissions import LectureSeulePourLeComptable
from ..serializers.paiements import (AffectationCreationSerializer, AffectationSerializer, AnnulationSerializer,
                                     FactureSerializer,
                                     PaiementManuelSerializer, PaiementSerializer)
from ..services import a_traiter as svc_a_traiter
from ..services import factures as svc_factures
from ..services import paiements as svc
from ..services.rdv import montant_attendu
from .base import AccesMixin, ProViewSet, exiger_proprietaire
from .rdv import lire_date


def vrai(v) -> bool:
    return str(v).lower() in ('1', 'true', 'vrai', 'oui', 'yes')


class PaiementViewSet(AccesMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Lecture seule : un paiement ne se modifie ni ne se supprime (correction = nouveau paiement)."""

    permission_classes = [IsAuthenticated, LectureSeulePourLeComptable]
    serializer_class = PaiementSerializer
    queryset = Paiement.objects.prefetch_related('affectations__rendez_vous__client')

    def get_queryset(self):
        qs = self.queryset.filter(owner_email=self.acces().owner_email)
        p = self.request.query_params
        for champ in ('source', 'nature', 'statut'):
            if p.get(champ):
                qs = qs.filter(**{champ: p[champ]})
        from ..services.rdv import bornes_du_jour
        du, au = lire_date(p.get('du'), 'du'), lire_date(p.get('au'), 'au')
        if du:
            qs = qs.filter(date_encaissement__gte=bornes_du_jour(du)[0])
        if au:
            qs = qs.filter(date_encaissement__lt=bornes_du_jour(au)[1])
        if vrai(p.get('non_affectes', '')):
            ids = [x.pk for x in qs.filter(montant_brut__gt=0).exclude(nature__in=svc.NATURES_SANS_RDV)
                   if x.reste_a_affecter() > 0]
            qs = qs.filter(pk__in=ids)
        return qs

    @action(detail=False, methods=['post'])
    def manuel(self, request):
        exiger_proprietaire(request)
        ser = PaiementManuelSerializer(data=request.data, context=self.get_serializer_context())
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        owner = self.acces().owner_email
        rdv, origine = d.get('_rdv'), d.get('_origine')
        meta = {'saisi_depuis_rdv': rdv.pk} if rdv else {}
        with transaction.atomic():
            p = svc.enregistrer(owner, source='manuel', nature='remboursement' if origine and d['nature'] == 'solde'
                                else d['nature'], moyen=d['moyen'], montant_brut=d['montant_brut'],
                                date_encaissement=d['date_encaissement'], libelle=d['libelle'],
                                payeur_nom=d['payeur_nom'], payeur_email=d['payeur_email'],
                                canal=d.get('_canal'), corrige=origine, metadonnees_brutes=meta)
            if origine is not None:
                # La correction suit les affectations validées du paiement corrigé, au prorata.
                for a in origine.affectations.filter(validee=True).select_related('rendez_vous'):
                    part = (a.montant_affecte * p.montant_brut / origine.montant_brut).quantize(Decimal('0.01'))
                    if part:
                        svc.affecter(p, a.rendez_vous, part, 'manuelle', f'Correction du paiement n° {origine.pk}', True,
                                     autoriser_cloture=True)
            elif rdv is not None:
                svc.affecter(p, rdv, p.montant_brut, 'saisie_depuis_rdv', 'Saisi depuis l’écran du rendez-vous', True)
            else:
                transaction.on_commit(lambda: taches.lancer_si_libre('rapprocher', p.pk, owner))
        p = self.get_queryset().model.objects.prefetch_related('affectations').get(pk=p.pk)
        data = PaiementSerializer(p, context=self.get_serializer_context()).data
        return Response(data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['get'], url_path='verifier-chaine')
    def verifier_chaine(self, request):
        return Response(svc.verifier_chaine(self.acces().owner_email))


class AffectationViewSet(ProViewSet):
    queryset = Affectation.objects.select_related('paiement', 'rendez_vous__client')
    serializer_class = AffectationSerializer
    chemin_proprietaire = 'paiement__owner_email'

    def create(self, request, *args, **kwargs):
        exiger_proprietaire(request)
        ser = AffectationCreationSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        owner = self.acces().owner_email
        p = Paiement.objects.filter(pk=d['paiement'], owner_email=owner).first()
        if p is None:
            raise ValidationError({'paiement': 'Paiement introuvable.'})

        def rdv_de(i):
            r = RendezVous.objects.filter(pk=i, owner_email=owner).first()
            if r is None:
                raise ValidationError({'rendez_vous': f'Rendez-vous {i} introuvable.'})
            return r
        creees = []
        with transaction.atomic():
            if d.get('repartition'):
                # Versement de plateforme : chaque RDV porte sa part et sa commission (frais_affectes).
                for item in d['repartition']:
                    try:
                        part = Decimal(str(item['montant_affecte']))
                        frais = Decimal(str(item.get('frais_affectes', '0')))
                    except Exception:
                        raise ValidationError({'repartition': 'Chaque part indique montant_affecte (et frais_affectes).'})
                    creees.append(svc.affecter(p, rdv_de(item.get('rendez_vous')), part, 'manuelle',
                                               'Répartition du versement de plateforme', True, frais=frais))
            else:
                r = rdv_de(d['rendez_vous'])
                montant = d.get('montant_affecte') or min(p.reste_a_affecter(), max(svc.montant_pour(p, r), Decimal('0.01')))
                creees.append(svc.affecter(p, r, montant, 'manuelle', 'Affectation manuelle', True,
                                           frais=d.get('frais_affectes')))
        for a in creees:
            svc.marquer_factures_payees(a.rendez_vous)
        data = AffectationSerializer(creees, many=True, context=self.get_serializer_context()).data
        return Response(data[0] if len(data) == 1 else data, status=status.HTTP_201_CREATED)

    def perform_update(self, serializer):
        a = serializer.instance
        svc.verifier_rdv(a.rendez_vous)
        montant = serializer.validated_data.get('montant_affecte', a.montant_affecte)
        if a.validee:
            svc.verifier_borne(a.paiement, montant, sauf=a)
        serializer.save()

    def perform_destroy(self, instance):
        svc.verifier_rdv(instance.rendez_vous)
        instance.delete()

    @action(detail=False, methods=['get'], url_path='a-traiter')
    def a_traiter(self, request):
        qs = self.get_queryset().filter(validee=False, rejetee_le__isnull=True)
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    @action(detail=True, methods=['post'])
    def valider(self, request, pk=None):
        exiger_proprietaire(request)
        a = svc.valider(self.get_object())
        return Response({'id': a.pk, 'validee': a.validee})

    @action(detail=True, methods=['post'])
    def rejeter(self, request, pk=None):
        exiger_proprietaire(request)
        a = svc.rejeter(self.get_object())
        return Response({'id': a.pk, 'rejetee_le': a.rejetee_le})


class AnnulationViewSet(ProViewSet):
    queryset = Annulation.objects.select_related('rendez_vous', 'nouveau_rdv')
    serializer_class = AnnulationSerializer
    chemin_proprietaire = 'rendez_vous__owner_email'

    def perform_create(self, serializer):
        from django.utils import timezone
        rdv = serializer.validated_data['rendez_vous']
        serializer.save(date=timezone.now(), montant_concerne=svc.avance_payee(rdv))


class DiagnosticSourcesView(AccesMixin, APIView):
    """Diagnostic par source : part des paiements affectés par méthode (lien, saisie, code, score, manuelle)."""

    def get(self, request):
        from datetime import date
        q = request.query_params
        try:
            du = date.fromisoformat(q['du']) if q.get('du') else None
            au = date.fromisoformat(q['au']) if q.get('au') else None
        except ValueError:
            raise ValidationError({'du': 'Date attendue (AAAA-MM-JJ).'})
        return Response(svc.diagnostic_sources(self.acces().owner_email, du, au))


class RapprochementView(AccesMixin, APIView):
    """Paiements non affectés à gauche, RDV candidats notés à droite (score, raisons)."""

    def get(self, request):
        owner = self.acces().owner_email
        paiements = [p for p in Paiement.objects.filter(owner_email=owner, statut='encaisse', montant_brut__gt=0)
                     .exclude(nature__in=svc.NATURES_SANS_RDV).order_by('-date_encaissement')[:200]
                     if p.reste_a_affecter() > 0]
        page = int(request.query_params.get('page') or 1)
        tranche = paiements[(page - 1) * 50: page * 50]
        candidats = {}
        for p in tranche:
            liste = [{'rendez_vous': r.pk, 'code_reference': r.code_reference, 'debut': r.debut, 'statut': r.statut,
                      'client': str(r.client), 'score': s, 'raisons': raisons,
                      'montant_attendu_ttc': montant_attendu(r), 'avance_demandee': r.avance_demandee}
                     for r, s, raisons in svc.candidats_par_score(p)[:5]]
            for r in svc.rdv_par_code(p):
                if r.statut in svc.STATUTS_AFFECTABLES and not any(c['rendez_vous'] == r.pk for c in liste):
                    liste.insert(0, {'rendez_vous': r.pk, 'code_reference': r.code_reference, 'debut': r.debut,
                                     'statut': r.statut, 'client': str(r.client), 'score': Decimal('1'),
                                     'raisons': ['code de référence dans le libellé'],
                                     'montant_attendu_ttc': montant_attendu(r), 'avance_demandee': r.avance_demandee})
            candidats[p.pk] = liste
        ctx = {'acces': self.acces()}
        return Response({'count': len(paiements), 'paiements': PaiementSerializer(tranche, many=True, context=ctx).data,
                         'candidats': candidats})


class FactureViewSet(ProViewSet):
    queryset = Facture.objects.select_related('client', 'rendez_vous')
    serializer_class = FactureSerializer

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        # Règle « Facture émise figée » : tout endpoint de facture est refusé si le module est désactivé.
        svc_factures.exiger_module(self.acces().owner_email)

    def get_queryset(self):
        qs = super().get_queryset()
        for champ in ('statut', 'type'):
            if self.request.query_params.get(champ):
                qs = qs.filter(**{champ: self.request.query_params[champ]})
        return qs

    def perform_create(self, serializer):
        d = serializer.validated_data
        rdv = d.get('rendez_vous')
        f = serializer.save(owner_email=self.acces().owner_email)
        if rdv is not None and not d.get('totaux_par_taux'):
            f.totaux_par_taux, f.total_ttc = svc_factures.totaux_du_rdv(rdv)
            f.save(update_fields=['totaux_par_taux', 'total_ttc'])

    def perform_update(self, serializer):
        svc_factures.exiger_brouillon(serializer.instance)
        serializer.save()

    def perform_destroy(self, instance):
        svc_factures.exiger_brouillon(instance)
        instance.delete()

    @action(detail=True, methods=['post'])
    def emettre(self, request, pk=None):
        exiger_proprietaire(request)
        return Response(svc_factures.emettre(self.get_object(), vrai(request.data.get('envoyer_email', False)), request))

    @action(detail=True, methods=['get'])
    def pdf(self, request, pk=None):
        """PDF de la facture, relu dans storage par le serveur (le navigateur ne parle qu'à l'API)."""
        from django.http import HttpResponse

        from .. import storage_client
        f = self.get_object()
        if not f.pdf:
            raise NotFound('Pas encore de PDF pour cette facture.')
        try:
            octets, _type = storage_client.lire(f.owner_email, f.pdf)
        except storage_client.StorageIndisponible as exc:
            raise Conflit(str(exc))
        rep = HttpResponse(octets, content_type='application/pdf')
        rep['Content-Disposition'] = f'inline; filename="{f.numero or f.pk}.pdf"'
        return rep

    @action(detail=True, methods=['post'])
    def avoir(self, request, pk=None):
        exiger_proprietaire(request)
        a = svc_factures.avoir(self.get_object())
        return Response({'avoir': a.pk}, status=status.HTTP_201_CREATED)


class ATraiterView(AccesMixin, APIView):
    def get(self, request):
        elements = svc_a_traiter.elements(self.acces().owner_email)
        t = request.query_params.get('type')
        if t:
            elements = [e for e in elements if e['type'] == t]
        return Response({'total': len(elements), 'elements': elements})


class ReservationsPayeesView(AccesMixin, APIView):
    def get(self, request):
        etat = request.query_params.get('etat') or None
        if etat and etat not in svc.ETATS_AVANCE:
            raise ValidationError({'etat': f'État attendu : {", ".join(svc.ETATS_AVANCE)}.'})
        items = svc.reservations(self.acces().owner_email, etat)
        page = int(request.query_params.get('page') or 1)
        return Response({'count': len(items), 'results': items[(page - 1) * 50: page * 50]})

