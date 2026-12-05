"""Sérialiseurs des connexions, exécutions de synchro, règles d'import, traces et conflits d'agenda.
Les secrets d'une connexion s'écrivent mais ne se relisent jamais : seul « renseigné » est rendu."""
from urllib.parse import urlsplit

from rest_framework import serializers

from ..models import ConflitAgenda, Connexion, ExecutionSynchro, Prestation, RegleImport, TraceAgenda, TypeConnecteur
from .base import ProSerializer

def adresse_webhook(request, jeton: str) -> str:
    from django.conf import settings
    chemin = f"{settings.FORCE_SCRIPT_NAME or ''}/api/webhooks/stripe/{jeton}/"
    if request is None:
        return chemin
    url = request.build_absolute_uri(chemin)
    return url if settings.DEBUG else url.replace('http://', 'https://', 1)


CHAMPS_CONFIGURABLES = ('cle_api', 'secret_webhook', 'url_ical', 'agendas_selectionnes', 'agenda_ecriture')


class ConnexionSerializer(ProSerializer):
    type = serializers.PrimaryKeyRelatedField(queryset=TypeConnecteur.objects.all())
    type_slug = serializers.CharField(source='type.slug', read_only=True)
    type_nom = serializers.CharField(source='type.nom', read_only=True)
    categorie = serializers.CharField(source='type.categorie', read_only=True)
    cle_api = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=500)
    secret_webhook = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=500)
    url_ical = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=2000)
    secrets_renseignes = serializers.SerializerMethodField()
    adresse_webhook = serializers.SerializerMethodField()

    class Meta:
        model = Connexion
        fields = ['id', 'type', 'type_slug', 'type_nom', 'categorie', 'etat', 'derniere_synchro',
                  'historique_importe_le', 'dernier_message_erreur', 'agendas_selectionnes', 'agenda_ecriture',
                  'liens_stripe_declares', 'cle_api', 'secret_webhook', 'url_ical', 'secrets_renseignes',
                  'adresse_webhook']
        read_only_fields = ['etat', 'derniere_synchro', 'historique_importe_le', 'dernier_message_erreur']

    champs_proprietaire = ('adresse_webhook',)

    def get_adresse_webhook(self, obj):
        """Adresse à coller dans Stripe (connexion Stripe seulement) ; montrée au seul propriétaire."""
        if obj.type.slug != 'stripe' or not obj.jeton_webhook:
            return None
        return adresse_webhook(self.context.get('request'), obj.jeton_webhook)

    def get_secrets_renseignes(self, obj):
        return {nom: obj.secret_renseigne(nom) for nom in Connexion.SECRETS}

    def validate(self, attrs):
        type_ = attrs.get('type', getattr(self.instance, 'type', None))
        if self.instance is not None and 'type' in attrs and attrs['type'] != self.instance.type:
            raise serializers.ValidationError({'type': 'Le connecteur d’une connexion ne change pas : créez-en une autre.'})
        # Règle « Connexion d'un connecteur disponible ».
        if type_.statut != 'disponible':
            raise serializers.ValidationError(
                {'type': f'« {type_.nom} » n’est pas encore disponible : la connexion ne peut pas être créée.'})
        permis = {c.get('cle') for c in (type_.champs_configuration or [])}
        for champ in CHAMPS_CONFIGURABLES:
            if champ in self.initial_data and champ not in permis:
                raise serializers.ValidationError(
                    {champ: f'Le connecteur « {type_.nom} » ne demande pas ce réglage.'
                            + (' Google se relie par votre compte Google (oauth-hub), sans clé ni adresse.'
                               if type_.slug in ('google_agenda', 'zen_agenda', 'outlook') else '')})
        if 'liens_stripe_declares' in self.initial_data and type_.slug != 'stripe':
            raise serializers.ValidationError({'liens_stripe_declares': 'Réservé à la connexion Stripe.'})
        liens = attrs.get('liens_stripe_declares')
        if liens is not None:
            valeurs = ('bon_cadeau', 'acompte', 'arrhes', 'solde')
            if not isinstance(liens, dict) or not all(isinstance(k, str) and k and v in valeurs for k, v in liens.items()):
                raise serializers.ValidationError({'liens_stripe_declares': (
                    'Attendu : {identifiant du lien de paiement ou du produit Stripe : bon_cadeau | acompte | arrhes | solde}.')})
        url = attrs.get('url_ical')
        if url:
            p = urlsplit(url.strip())
            if p.scheme.lower() not in ('https', 'webcal') or not p.hostname:
                raise serializers.ValidationError(
                    {'url_ical': 'Adresse iCal attendue : elle commence par https:// ou webcal://.'})
        agendas = attrs.get('agendas_selectionnes')
        if agendas is not None and (not isinstance(agendas, list) or not all(isinstance(a, str) and a for a in agendas)):
            raise serializers.ValidationError({'agendas_selectionnes': 'Attendu : une liste d’identifiants d’agenda.'})
        return attrs

    def _poser(self, instance, secrets):
        for nom, valeur in secrets.items():
            instance.poser_secret(nom, valeur.strip())

    def create(self, validated_data):
        secrets = {n: validated_data.pop(n) for n in Connexion.SECRETS if n in validated_data}
        instance = Connexion(**validated_data)
        self._poser(instance, secrets)
        instance.save()
        return instance

    def update(self, instance, validated_data):
        secrets = {n: validated_data.pop(n) for n in Connexion.SECRETS if n in validated_data}
        for k, v in validated_data.items():
            setattr(instance, k, v)
        self._poser(instance, secrets)
        if secrets:
            instance.jeton_synchro = ''  # nouvelle source : relecture complète
            if instance.etat == 'connectee':
                instance.etat = 'non_connectee'
        if 'agendas_selectionnes' in validated_data:
            instance.jeton_synchro = ''
        instance.save()
        return instance


class ExecutionSynchroSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExecutionSynchro
        fields = ['id', 'connexion', 'type', 'debut', 'fin', 'status', 'progress', 'nombre_importes', 'message']


class RegleImportSerializer(ProSerializer):
    liens_possedes = {'prestation_defaut': 'owner_email'}
    prestation_defaut = serializers.PrimaryKeyRelatedField(queryset=Prestation.objects.all(), required=False,
                                                           allow_null=True)
    prestation_nom = serializers.CharField(source='prestation_defaut.nom', read_only=True, default=None)

    class Meta:
        model = RegleImport
        fields = ['id', 'agenda_source', 'motif_titre', 'action', 'active', 'prestation_defaut', 'prestation_nom']

    def validate(self, attrs):
        action = attrs.get('action', getattr(self.instance, 'action', None))
        prestation = attrs.get('prestation_defaut', getattr(self.instance, 'prestation_defaut', None))
        if action == 'qualifier_avec_prestation' and prestation is None:
            raise serializers.ValidationError({'prestation_defaut': 'Choisissez la prestation à appliquer.'})
        motif = attrs.get('motif_titre', getattr(self.instance, 'motif_titre', ''))
        if not (motif or '').strip():
            raise serializers.ValidationError({'motif_titre': 'Indiquez le titre (ou une partie du titre) à reconnaître.'})
        acces = self.context.get('acces')
        agenda = attrs.get('agenda_source', getattr(self.instance, 'agenda_source', ''))
        if acces is not None:
            doublon = RegleImport.objects.filter(owner_email=acces.owner_email, agenda_source=agenda,
                                                 motif_titre=motif.strip())
            if self.instance is not None:
                doublon = doublon.exclude(pk=self.instance.pk)
            if doublon.exists():
                raise serializers.ValidationError({'motif_titre': 'Une règle existe déjà pour ce titre et cet agenda.'})
        if 'motif_titre' in attrs:
            attrs['motif_titre'] = attrs['motif_titre'].strip()
        return attrs


class TraceAgendaSerializer(serializers.ModelSerializer):
    class Meta:
        model = TraceAgenda
        fields = ['id', 'rendez_vous', 'type', 'avant', 'apres', 'date']


class ConflitAgendaSerializer(serializers.ModelSerializer):
    client_nom = serializers.SerializerMethodField()

    class Meta:
        model = ConflitAgenda
        fields = ['id', 'rendez_vous', 'client_nom', 'detecte_le', 'version_app', 'version_agenda', 'choix', 'resolu_le']
        read_only_fields = fields

    def get_client_nom(self, obj):
        return str(obj.rendez_vous.client)
