"""Vues des connexions et de l'agenda : réglages de connexion, test, synchronisation, règles d'import,
traces et conflits. Tout est réservé au professionnel (le comptable n'en voit rien)."""
import secrets
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from .. import oauth_hub_client, taches
from ..erreurs import Conflit
from ..models import ConflitAgenda, Connexion, ExecutionSynchro, RegleImport, TraceAgenda
from ..serializers.agenda import (ConflitAgendaSerializer, ConnexionSerializer, ExecutionSynchroSerializer,
                                  RegleImportSerializer, TraceAgendaSerializer)
from ..serializers.agenda import adresse_webhook
from ..services import agenda as svc
from ..services import ecriture_agenda as ecriture
from ..services import synchro
from ..services.stripe import ErreurStripe
from ..services.sumup import ErreurSumup
from .base import AccesMixin, ProViewSet, exiger_proprietaire

LECTURE = ['get', 'head', 'options']


def _erreur(exc: svc.ErreurAgenda) -> dict:
    d = {'etat': 'a_reconnecter' if exc.cle in svc.A_RECONNECTER else 'erreur', 'message': exc.message}
    if exc.connect_url and exc.connect_url != '__resync__':
        d['connect_url'] = exc.connect_url
    return d


def synchroniser_connexion(connexion: Connexion, request, reprise: bool | None = None) -> dict:
    """Google : tout de suite, dans la requête (jeton de l'utilisateur, D3). iCal : en file."""
    if reprise is None:
        reprise = connexion.historique_importe_le is None
    if connexion.type.slug in svc.CONNECTEURS_OAUTH:
        try:
            ex = svc.executer(connexion, 'reprise_historique' if reprise else 'synchro',
                              svc.lecteur(connexion, oauth_hub_client.jeton_keycloak(request), reprise=reprise))
        except svc.ErreurAgenda as exc:
            return {'connexion': connexion.pk, **_erreur(exc)}
        return {'connexion': connexion.pk, 'etat': 'connectee', 'message': ex.message, 'execution': ex.pk}
    t = taches.lancer_si_libre('reprise_historique' if reprise else 'sync_agendas', connexion.pk, connexion.owner_email)
    return {'connexion': connexion.pk, 'etat': connexion.etat, 'job': str(t.pk) if t else '',
            'message': 'Synchronisation lancée.' if t else 'Une synchronisation est déjà en cours.'}


class ConnexionViewSet(ProViewSet):
    queryset = Connexion.objects.select_related('type')
    serializer_class = ConnexionSerializer
    lisible_par_comptable = False

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.query_params.get('categorie'):
            qs = qs.filter(type__categorie=self.request.query_params['categorie'])
        return qs

    def perform_create(self, serializer):
        owner = self.acces().owner_email
        if Connexion.objects.filter(owner_email=owner, type=serializer.validated_data['type']).exists():
            raise Conflit('Ce connecteur est déjà relié : modifiez la connexion existante.')
        jeton = secrets.token_urlsafe(32) if serializer.validated_data['type'].slug == 'stripe' else None
        c = serializer.save(owner_email=owner, jeton_webhook=jeton)
        # Première connexion d'un agenda iCal, de Stripe ou de SumUp : reprise des 12 derniers mois.
        if svc.lit_agenda(c) and c.type.slug not in svc.CONNECTEURS_OAUTH and c.secret_renseigne('url_ical'):
            taches.lancer_si_libre('reprise_historique', c.pk, owner)
        elif synchro.lit_paiements(c) and c.secret_renseigne('cle_api'):
            taches.lancer_si_libre('reprise_historique', c.pk, owner)

    def perform_update(self, serializer):
        avait_cle = serializer.instance.secret_renseigne('cle_api')
        c = serializer.save()
        if synchro.lit_paiements(c) and not avait_cle and c.secret_renseigne('cle_api') and c.historique_importe_le is None:
            taches.lancer_si_libre('reprise_historique', c.pk, c.owner_email)

    @action(detail=True, methods=['post'], url_path='regenerer-jeton-webhook')
    def regenerer_jeton_webhook(self, request, pk=None):
        """Nouvelle adresse de webhook Stripe : l'ancienne cesse aussitôt de fonctionner."""
        exiger_proprietaire(request)
        c = self.get_object()
        if c.type.slug != 'stripe':
            raise Conflit('Seule une connexion Stripe a une adresse de webhook.')
        c.jeton_webhook = secrets.token_urlsafe(32)
        c.save(update_fields=['jeton_webhook'])
        return Response({'adresse_webhook': adresse_webhook(request, c.jeton_webhook)})

    @action(detail=True, methods=['post'])
    def tester(self, request, pk=None):
        """Vérifie la connexion ; met à jour son état avec un message lisible (jamais une exception)."""
        exiger_proprietaire(request)
        c = self.get_object()
        reponse = {'etat': 'connectee', 'message': svc.MSG['ok']}
        try:
            if synchro.lit_paiements(c):
                reponse['message'] = synchro.adaptateur(c).tester(c)
            elif not svc.lit_agenda(c):
                if c.type.champs_configuration and not any(c.secret_renseigne(n) for n in Connexion.SECRETS):
                    raise Conflit('Renseignez d’abord les réglages de cette connexion.')
                reponse['message'] = 'Réglages enregistrés.'
            elif c.type.slug in svc.CONNECTEURS_OAUTH:
                agendas = svc.agendas(c, oauth_hub_client.jeton_keycloak(request))
                reponse['message'] = f'Connexion vérifiée : {len(agendas)} agenda(s) visible(s).'
                if not c.agendas_selectionnes:
                    reponse['message'] += ' Choisissez les agendas à lire.'
            else:
                svc.lecteur(c)()
        except svc.ErreurAgenda as exc:
            reponse = _erreur(exc)
        except (ErreurStripe, ErreurSumup) as exc:
            reponse = {'etat': 'a_reconnecter' if exc.cle == 'cle_refusee' else 'erreur', 'message': exc.message}
        c.etat = reponse['etat']
        c.dernier_message_erreur = '' if c.etat == 'connectee' else reponse['message'][:255]
        c.save(update_fields=['etat', 'dernier_message_erreur'])
        return Response(reponse)

    @action(detail=True, methods=['get'])
    def agendas(self, request, pk=None):
        """Agendas Google ou Outlook visibles par le compte relié (pour choisir ceux à lire et celui où écrire)."""
        exiger_proprietaire(request)
        c = self.get_object()
        if c.type.slug not in svc.CONNECTEURS_OAUTH:
            raise Conflit('Seule une connexion Google ou Outlook propose une liste d’agendas.')
        try:
            return Response({'agendas': svc.agendas(c, oauth_hub_client.jeton_keycloak(request))})
        except svc.ErreurAgenda as exc:
            return Response(_erreur(exc), status=status.HTTP_409_CONFLICT)

    @action(detail=True, methods=['get'])
    def diagnostic(self, request, pk=None):
        """Règle « Diagnostic par connexion » : 30 derniers jours, calculé à chaque lecture, jamais stocké."""
        from ..services.aide import diagnostic_connexion
        return Response(diagnostic_connexion(self.get_object()))

    @action(detail=True, methods=['post'])
    def reprise(self, request, pk=None):
        """Reprise des 12 derniers mois (une fois de plus, à la demande)."""
        exiger_proprietaire(request)
        c = self.get_object()
        if synchro.lit_paiements(c):
            t = taches.lancer_si_libre('reprise_historique', c.pk, c.owner_email)
            return Response({'connexion': c.pk, 'etat': c.etat, 'job': str(t.pk) if t else '',
                             'message': 'Reprise des 12 derniers mois lancée.' if t else 'Une reprise est déjà en cours.'})
        if not svc.lit_agenda(c):
            raise Conflit(svc.MSG['sans_lecture'])
        return Response(synchroniser_connexion(c, request, reprise=True))


class ExecutionSynchroViewSet(ProViewSet):
    queryset = ExecutionSynchro.objects.all()
    serializer_class = ExecutionSynchroSerializer
    chemin_proprietaire = 'connexion__owner_email'
    lisible_par_comptable = False
    http_method_names = LECTURE

    def get_queryset(self):
        qs = super().get_queryset()
        if (self.request.query_params.get('connexion') or '').isdigit():
            qs = qs.filter(connexion_id=int(self.request.query_params['connexion']))
        return qs


class RegleImportViewSet(ProViewSet):
    queryset = RegleImport.objects.select_related('prestation_defaut')
    serializer_class = RegleImportSerializer
    lisible_par_comptable = False


class TraceAgendaViewSet(ProViewSet):
    """Traces : écrites par la synchronisation et la résolution des conflits, jamais par l'API."""

    queryset = TraceAgenda.objects.all()
    serializer_class = TraceAgendaSerializer
    chemin_proprietaire = 'rendez_vous__owner_email'
    lisible_par_comptable = False
    http_method_names = LECTURE

    def get_queryset(self):
        qs = super().get_queryset()
        if (self.request.query_params.get('rendez_vous') or '').isdigit():
            qs = qs.filter(rendez_vous_id=int(self.request.query_params['rendez_vous']))
        return qs


class ConflitAgendaViewSet(ProViewSet):
    """Conflits : créés par la synchronisation ; modifiés seulement par « résoudre »."""

    queryset = ConflitAgenda.objects.select_related('rendez_vous__client')
    serializer_class = ConflitAgendaSerializer
    chemin_proprietaire = 'rendez_vous__owner_email'
    lisible_par_comptable = False
    http_method_names = ['get', 'post', 'head', 'options']

    def get_queryset(self):
        qs = super().get_queryset()
        if self.action == 'list' and self.request.query_params.get('tous') not in ('1', 'true'):
            qs = qs.filter(resolu_le__isnull=True)
        if (self.request.query_params.get('rendez_vous') or '').isdigit():
            qs = qs.filter(rendez_vous_id=int(self.request.query_params['rendez_vous']))
        return qs

    def create(self, request, *args, **kwargs):
        from rest_framework.exceptions import MethodNotAllowed
        raise MethodNotAllowed('POST')

    @action(detail=True, methods=['post'])
    def resoudre(self, request, pk=None):
        exiger_proprietaire(request)
        conflit = svc.resoudre(self.get_object(), request.data.get('choix'))
        return Response(self.get_serializer(conflit).data)


class AgendaSynchroniserView(AccesMixin, APIView):
    """Synchronise tout de suite les agendas du professionnel (après avoir terminé ses écritures en attente)."""

    def post(self, request):
        exiger_proprietaire(request)
        owner = self.acces().owner_email
        ecriture.executer_ecritures(owner, oauth_hub_client.jeton_keycloak(request))
        connexions = [c for c in Connexion.objects.filter(owner_email=owner, type__statut='disponible').select_related('type')
                      if svc.lit_agenda(c)]
        if not connexions:
            raise Conflit('Aucun agenda relié : ajoutez une connexion d’agenda dans les Réglages.')
        resultats = []
        for c in connexions:
            resultats.append(synchroniser_connexion(c, request))
        jobs = [r['job'] for r in resultats if r.get('job')]
        return Response({'job': jobs[0] if jobs else '', 'resultats': resultats})


class AgendaEcrireView(AccesMixin, APIView):
    """Exécute les écritures d'agenda en attente du professionnel (tâche `ecrire_agenda`), avec son jeton,
    hors de la requête qui a modifié le RDV (D3, D22). L'interface l'appelle juste après chaque
    création, déplacement ou annulation. Réservé au professionnel."""

    def post(self, request):
        exiger_proprietaire(request)
        return Response(ecriture.executer_ecritures(self.acces().owner_email, oauth_hub_client.jeton_keycloak(request)))
