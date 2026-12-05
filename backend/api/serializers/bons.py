"""Sérialiseurs des bons cadeaux, utilisations, événements de webhook et attestations de plateforme."""

from decimal import Decimal

from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework import serializers

from ..models import (AttestationPlateforme, BonCadeau, CanalVente, EvenementWebhook, Paiement, Prestation, RendezVous,
                      UtilisationBon)
from .base import ProSerializer


class BonCadeauSerializer(ProSerializer):
    liens_possedes = {'prestation_offerte': 'owner_email'}
    prestation_offerte = serializers.PrimaryKeyRelatedField(queryset=Prestation.objects.all(), required=False,
                                                            allow_null=True)
    code = serializers.CharField(required=False, max_length=12)
    vendu_le = serializers.DateField(required=False)
    valable_jusqu_au = serializers.DateField(required=False)
    nature_tva = serializers.ChoiceField(choices=BonCadeau.NATURES_TVA, required=False)
    solde = serializers.SerializerMethodField()
    prestation_nom = serializers.CharField(source='prestation_offerte.nom', read_only=True, default=None)
    moyen_paiement = serializers.ChoiceField(
        choices=[c for c in Paiement.MOYENS if c[0] not in ('carte_en_ligne', 'terminal')], write_only=True,
        required=False, allow_blank=True,
        help_text='Saisie d’une vente encaissée hors Stripe : crée le paiement « vente de bon cadeau ».')

    class Meta:
        model = BonCadeau
        fields = ['id', 'code', 'acheteur_nom', 'acheteur_email', 'beneficiaire_nom', 'beneficiaire_email', 'type',
                  'montant_initial', 'vendu_le', 'valable_jusqu_au', 'nature_tva', 'statut', 'pdf', 'origine',
                  'prestation_offerte', 'prestation_nom', 'paiement_vente', 'solde', 'moyen_paiement']
        read_only_fields = ['statut', 'pdf', 'origine', 'paiement_vente']
        extra_kwargs = {'montant_initial': {'required': False}}

    def get_solde(self, obj):
        return str(obj.solde())

    def validate_code(self, v):
        v = v.strip().upper()
        BonCadeau._meta.get_field('code').run_validators(v)
        return v

    def validate(self, attrs):
        if self.instance is not None:
            if self.instance.statut not in BonCadeau.UTILISABLES:
                raise serializers.ValidationError(
                    f'Bon « {self.instance.get_statut_display().lower()} » : il ne se modifie plus.')
            for gele in ('code', 'montant_initial', 'type', 'moyen_paiement'):
                if gele in attrs and attrs[gele] != getattr(self.instance, gele, None):
                    raise serializers.ValidationError({gele: 'Ce champ ne se modifie plus après la vente.'})
        type_ = attrs.get('type', getattr(self.instance, 'type', 'montant'))
        prestation = attrs.get('prestation_offerte', getattr(self.instance, 'prestation_offerte', None))
        if type_ == 'prestation' and prestation is None:
            raise serializers.ValidationError({'prestation_offerte': 'Un bon « prestation » indique la prestation offerte.'})
        vendu = attrs.get('vendu_le', getattr(self.instance, 'vendu_le', None)) or timezone.localdate()
        valable = attrs.get('valable_jusqu_au', getattr(self.instance, 'valable_jusqu_au', None))
        if valable is not None and valable < vendu:
            raise serializers.ValidationError({'valable_jusqu_au': 'La date de validité doit suivre la date de vente.'})
        if self.instance is None and attrs.get('code'):
            acces = self.context.get('acces')
            if acces and BonCadeau.objects.filter(owner_email=acces.owner_email, code=attrs['code']).exists():
                raise serializers.ValidationError({'code': 'Ce code de bon existe déjà.'})
        if self.instance is None and 'montant_initial' not in attrs and type_ == 'prestation' and prestation:
            attrs['montant_initial'] = prestation.prix_ttc
        if self.instance is None and attrs.get('montant_initial') in (None, '') :
            raise serializers.ValidationError({'montant_initial': 'Ce champ est obligatoire.'})
        if self.instance is None and attrs['montant_initial'] <= 0:
            raise serializers.ValidationError({'montant_initial': 'Le montant du bon doit être positif.'})
        return attrs


class UtilisationBonSerializer(serializers.ModelSerializer):
    bon_code = serializers.CharField(source='bon.code', read_only=True)
    date = serializers.DateField(required=False)

    class Meta:
        model = UtilisationBon
        fields = ['id', 'bon', 'bon_code', 'rendez_vous', 'montant_utilise', 'date']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        acces = self.context.get('acces')
        proprio = acces.owner_email if acces else None
        self.fields['bon'].queryset = BonCadeau.objects.filter(owner_email=proprio)
        self.fields['rendez_vous'].queryset = RendezVous.objects.filter(owner_email=proprio)


class EvenementWebhookSerializer(serializers.ModelSerializer):
    class Meta:
        model = EvenementWebhook
        fields = ['id', 'fournisseur', 'identifiant_evenement', 'type_evenement', 'recu_le', 'traite']


def total_encaisse(owner_email: str, canal: CanalVente, annee: int) -> Decimal:
    """Règle « Comparaison annuelle des plateformes » : encaissé par l'app sur le canal dans l'année
    (paiements du canal, ou affectés à ses RDV)."""
    qs = (Paiement.objects.filter(owner_email=owner_email, statut='encaisse', date_encaissement__year=annee)
          .filter(Q(canal=canal) | Q(affectations__rendez_vous__canal=canal, affectations__validee=True))
          .exclude(nature='vente_bon_cadeau').distinct())
    return Paiement.objects.filter(pk__in=qs.values('pk')).aggregate(s=Sum('montant_brut'))['s'] or Decimal('0')


class AttestationPlateformeSerializer(ProSerializer):
    liens_possedes = {'canal': 'owner_email'}
    canal = serializers.PrimaryKeyRelatedField(queryset=CanalVente.objects.all())
    canal_nom = serializers.CharField(source='canal.nom', read_only=True)
    total_app = serializers.SerializerMethodField()
    ecart = serializers.SerializerMethodField()

    class Meta:
        model = AttestationPlateforme
        fields = ['id', 'annee', 'canal', 'canal_nom', 'montant_declare', 'document', 'total_app', 'ecart']
        read_only_fields = ['document']

    def get_total_app(self, obj):
        return str(total_encaisse(obj.owner_email, obj.canal, obj.annee))

    def get_ecart(self, obj):
        return str(obj.montant_declare - total_encaisse(obj.owner_email, obj.canal, obj.annee))

    def validate(self, attrs):
        canal = attrs.get('canal', getattr(self.instance, 'canal', None))
        if canal is not None and canal.type != 'plateforme':
            raise serializers.ValidationError(
                {'canal': f'« {canal.nom} » n’est pas un canal de type plateforme : pas d’attestation à comparer.'})
        annee = attrs.get('annee', getattr(self.instance, 'annee', None))
        if annee is not None and annee > timezone.localdate().year:
            raise serializers.ValidationError({'annee': 'L’attestation porte sur une année passée ou en cours.'})
        acces = self.context.get('acces')
        if acces and canal is not None and annee is not None:
            doublon = AttestationPlateforme.objects.filter(owner_email=acces.owner_email, canal=canal, annee=annee)
            if self.instance is not None:
                doublon = doublon.exclude(pk=self.instance.pk)
            if doublon.exists():
                raise serializers.ValidationError({'annee': 'Une attestation existe déjà pour ce canal et cette année.'})
        return attrs


