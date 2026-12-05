"""Sérialiseurs des paiements, affectations, annulations et factures."""
from decimal import Decimal

from rest_framework import serializers

from ..models import Affectation, Annulation, Facture, Paiement, RendezVous
from .base import ProSerializer


class AffectationSerializer(ProSerializer):
    rdv_code = serializers.CharField(source='rendez_vous.code_reference', read_only=True)
    rdv_debut = serializers.DateTimeField(source='rendez_vous.debut', read_only=True)
    rdv_client = serializers.SerializerMethodField()
    paiement_montant = serializers.DecimalField(source='paiement.montant_brut', max_digits=12, decimal_places=2,
                                                read_only=True)
    paiement_date = serializers.DateTimeField(source='paiement.date_encaissement', read_only=True)
    paiement_payeur = serializers.CharField(source='paiement.payeur_nom', read_only=True)

    class Meta:
        model = Affectation
        fields = ['id', 'paiement', 'rendez_vous', 'montant_affecte', 'frais_affectes', 'methode', 'raison', 'score',
                  'validee', 'validee_le', 'rejetee_le', 'rdv_code', 'rdv_debut', 'rdv_client', 'paiement_montant',
                  'paiement_date', 'paiement_payeur']
        read_only_fields = ['methode', 'raison', 'score', 'validee', 'validee_le', 'rejetee_le', 'paiement',
                            'rendez_vous']

    def get_rdv_client(self, obj):
        return str(obj.rendez_vous.client)


class PaiementSerializer(ProSerializer):
    affectations = AffectationSerializer(many=True, read_only=True)
    montant_affecte = serializers.SerializerMethodField()
    reste_a_affecter = serializers.SerializerMethodField()

    class Meta:
        model = Paiement
        fields = ['id', 'source', 'identifiant_externe', 'nature', 'statut', 'montant_brut', 'frais_prestataire', 'net',
                  'devise', 'date_encaissement', 'libelle', 'payeur_nom', 'payeur_email', 'payeur_telephone', 'moyen',
                  'empreinte_chainage', 'canal', 'corrige', 'affectations', 'montant_affecte', 'reste_a_affecter']
        read_only_fields = fields

    def get_montant_affecte(self, obj):
        return str(obj.montant_affecte())

    def get_reste_a_affecter(self, obj):
        return str(obj.reste_a_affecter())


MOYENS_MANUELS = ('especes', 'cheque', 'virement', 'lydia', 'paypal', 'autre')


class PaiementManuelSerializer(serializers.Serializer):
    """Saisie d'un paiement espèces, chèque, virement, Lydia ou PayPal (ou d'une correction)."""

    moyen = serializers.ChoiceField(choices=MOYENS_MANUELS)
    nature = serializers.ChoiceField(choices=[c for c, _ in Paiement.NATURES], default='solde')
    montant_brut = serializers.DecimalField(max_digits=12, decimal_places=2)
    date_encaissement = serializers.DateTimeField()
    libelle = serializers.CharField(max_length=500, required=False, allow_blank=True, default='')
    payeur_nom = serializers.CharField(max_length=160, required=False, allow_blank=True, default='')
    payeur_email = serializers.EmailField(required=False, allow_blank=True, default='')
    rendez_vous = serializers.IntegerField(required=False, allow_null=True)
    corrige = serializers.IntegerField(required=False, allow_null=True)
    canal = serializers.IntegerField(required=False, allow_null=True)

    def validate(self, attrs):
        acces = self.context['acces']
        montant = attrs['montant_brut']
        if attrs.get('corrige'):
            origine = Paiement.objects.filter(pk=attrs['corrige'], owner_email=acces.owner_email).first()
            if origine is None:
                raise serializers.ValidationError({'corrige': 'Paiement à corriger introuvable.'})
            deja = sum((c.montant_brut for c in origine.corrections.all()), Decimal('0'))
            if montant == 0 or (montant > 0) == (origine.montant_brut > 0):
                raise serializers.ValidationError(
                    {'montant_brut': 'Une correction est un paiement de signe inverse au paiement corrigé.'})
            if abs(deja + montant) > abs(origine.montant_brut):
                raise serializers.ValidationError(
                    {'montant_brut': f'La correction dépasse le paiement corrigé ({origine.montant_brut} €, '
                                     f'déjà corrigé de {deja} €).'})
            attrs['_origine'] = origine
        elif montant <= 0:
            raise serializers.ValidationError({'montant_brut': 'Le montant doit être positif (une correction indique le paiement corrigé).'})
        if attrs.get('rendez_vous'):
            rdv = RendezVous.objects.filter(pk=attrs['rendez_vous'], owner_email=acces.owner_email).first()
            if rdv is None:
                raise serializers.ValidationError({'rendez_vous': 'Rendez-vous introuvable.'})
            attrs['_rdv'] = rdv
        if attrs.get('canal'):
            from ..models import CanalVente
            canal = CanalVente.objects.filter(pk=attrs['canal'], owner_email=acces.owner_email).first()
            if canal is None:
                raise serializers.ValidationError({'canal': 'Canal introuvable.'})
            attrs['_canal'] = canal
        return attrs


class AffectationCreationSerializer(serializers.Serializer):
    """Affectation manuelle, ou répartition d'un versement de plateforme sur plusieurs RDV."""

    paiement = serializers.IntegerField()
    rendez_vous = serializers.IntegerField(required=False)
    montant_affecte = serializers.DecimalField(max_digits=12, decimal_places=2, required=False)
    frais_affectes = serializers.DecimalField(max_digits=12, decimal_places=2, required=False)
    repartition = serializers.ListField(child=serializers.DictField(), required=False)

    def validate(self, attrs):
        if not attrs.get('repartition') and not attrs.get('rendez_vous'):
            raise serializers.ValidationError({'rendez_vous': 'Indiquez le rendez-vous, ou une répartition.'})
        return attrs


class AnnulationSerializer(ProSerializer):
    """Sort de l'avance d'un RDV annulé. Création directe : seulement pour un RDV déjà annulé sans
    issue (annulation venue de l'agenda) ; sinon, POST /api/rdv/{id}/annuler/."""

    liens_possedes = {'rendez_vous': 'owner_email', 'nouveau_rdv': 'owner_email'}
    rdv_code = serializers.CharField(source='rendez_vous.code_reference', read_only=True)

    class Meta:
        model = Annulation
        fields = ['id', 'rendez_vous', 'rdv_code', 'date', 'initiative', 'issue_avance', 'montant_concerne', 'motif',
                  'nouveau_rdv']
        read_only_fields = ['date', 'montant_concerne']

    def validate(self, attrs):
        rdv = attrs.get('rendez_vous', getattr(self.instance, 'rendez_vous', None))
        if self.instance is not None and 'rendez_vous' in attrs and attrs['rendez_vous'] != self.instance.rendez_vous:
            raise serializers.ValidationError({'rendez_vous': 'Le rendez-vous d’une annulation ne change pas.'})
        if self.instance is None:
            if rdv is None:
                raise serializers.ValidationError({'rendez_vous': 'Ce champ est obligatoire.'})
            if rdv.statut != 'annule':
                raise serializers.ValidationError(
                    {'rendez_vous': 'Ce rendez-vous n’est pas annulé : annulez-le par POST /api/rdv/{id}/annuler/.'})
            if Annulation.objects.filter(rendez_vous=rdv).exists():
                raise serializers.ValidationError({'rendez_vous': 'L’issue de cette annulation est déjà décidée.'})
        issue = attrs.get('issue_avance', getattr(self.instance, 'issue_avance', None))
        initiative = attrs.get('initiative', getattr(self.instance, 'initiative', None))
        nouveau = attrs.get('nouveau_rdv', getattr(self.instance, 'nouveau_rdv', None))
        if issue == 'reportee' and nouveau is None:
            raise serializers.ValidationError({'nouveau_rdv': 'Un report exige le nouveau rendez-vous.'})
        if issue == 'restituee_au_double' and initiative != 'pro':
            raise serializers.ValidationError(
                {'issue_avance': 'La restitution au double ne vaut que si le professionnel annule.'})
        if nouveau is not None and rdv is not None and nouveau.pk == rdv.pk:
            raise serializers.ValidationError({'nouveau_rdv': 'Le nouveau rendez-vous doit être un autre RDV.'})
        return attrs


class FactureSerializer(ProSerializer):
    liens_possedes = {'client': 'owner_email', 'rendez_vous': 'owner_email', 'facture_origine': 'owner_email'}
    client_nom = serializers.SerializerMethodField()
    rdv_code = serializers.CharField(source='rendez_vous.code_reference', read_only=True, default=None)

    class Meta:
        model = Facture
        fields = ['id', 'numero', 'type', 'date', 'totaux_par_taux', 'total_ttc', 'mentions', 'pdf', 'statut', 'client',
                  'client_nom', 'rendez_vous', 'rdv_code', 'facture_origine']
        read_only_fields = ['numero', 'type', 'mentions', 'pdf', 'statut', 'facture_origine']

    def get_client_nom(self, obj):
        return str(obj.client)

    def validate(self, attrs):
        if 'statut' in self.initial_data and (self.instance is None or self.initial_data['statut'] != self.instance.statut):
            raise serializers.ValidationError({'statut': 'Le statut change par l’émission (POST …/emettre/), jamais directement.'})
        rdv = attrs.get('rendez_vous')
        client = attrs.get('client', getattr(self.instance, 'client', None))
        if rdv is not None and client is not None and rdv.client_id != client.pk:
            raise serializers.ValidationError({'rendez_vous': 'Ce rendez-vous n’est pas celui de ce client.'})
        return attrs
