"""Sérialiseurs de la TVA : périodes (montants calculés par le serveur seul) et seuils de franchise."""
from rest_framework import serializers

from ..models import PeriodeTVA, SeuilTVA
from ..services import tva as svc
from .base import ProSerializer


class PeriodeTVASerializer(ProSerializer):
    """Seuls `debut`, `fin` et `formulaire` s'écrivent ; le reste vient du calcul et des actions."""

    cases = serializers.SerializerMethodField()
    mention = serializers.SerializerMethodField()

    class Meta:
        model = PeriodeTVA
        fields = ['id', 'debut', 'fin', 'statut', 'formulaire', 'tva_collectee_par_taux',
                  'tva_deductible_biens_services', 'tva_deductible_immobilisations', 'tva_autoliquidee',
                  'credit_reporte', 'montant_du', 'declaree_le', 'payee_le', 'cases', 'mention']
        read_only_fields = ['statut', 'tva_collectee_par_taux', 'tva_deductible_biens_services',
                            'tva_deductible_immobilisations', 'tva_autoliquidee', 'credit_reporte', 'montant_du',
                            'declaree_le', 'payee_le']
        extra_kwargs = {'formulaire': {'required': False}}
        validators = []  # chevauchement et doublon vérifiés dans validate, avec un message lisible

    def get_cases(self, obj):
        return (obj.instantane_calcul or {}).get('cases', [])

    def get_mention(self, obj):
        return (obj.instantane_calcul or {}).get('mention', '')

    def to_internal_value(self, data):
        if hasattr(data, 'keys') and 'statut' in data:
            raise serializers.ValidationError({'statut': 'Le statut change par les actions calculer, déclarer, payer.'})
        return super().to_internal_value(data)

    def validate(self, attrs):
        debut = attrs.get('debut', getattr(self.instance, 'debut', None))
        fin = attrs.get('fin', getattr(self.instance, 'fin', None))
        if debut and fin and fin < debut:
            raise serializers.ValidationError({'fin': 'La fin précède le début.'})
        acces = self.context.get('acces')
        if acces is not None and debut and fin and svc.chevauche(acces.owner_email, debut, fin,
                                                                 sauf=getattr(self.instance, 'pk', None)):
            raise serializers.ValidationError({'debut': 'Cette période chevauche une période existante.'})
        if self.instance is None and 'formulaire' not in attrs and acces is not None:
            profil = svc.profil_de(acces.owner_email)
            attrs['formulaire'] = svc.formulaire(profil) if profil else 'CA3'
        return attrs


class PeriodeTVADetailSerializer(PeriodeTVASerializer):
    instantane_calcul = serializers.JSONField(read_only=True)

    class Meta(PeriodeTVASerializer.Meta):
        fields = PeriodeTVASerializer.Meta.fields + ['instantane_calcul']


class SeuilTVASerializer(serializers.ModelSerializer):
    class Meta:
        model = SeuilTVA
        fields = ['id', 'annee', 'nature_activite', 'seuil_franchise', 'seuil_majore', 'source', 'verifie_le']
        validators = []

    def validate(self, attrs):
        annee = attrs.get('annee', getattr(self.instance, 'annee', None))
        nature = attrs.get('nature_activite', getattr(self.instance, 'nature_activite', 'prestations_services'))
        qs = SeuilTVA.objects.filter(annee=annee, nature_activite=nature)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError({'annee': 'Un seuil existe déjà pour cette année et cette nature.'})
        majore = attrs.get('seuil_majore', getattr(self.instance, 'seuil_majore', None))
        seuil = attrs.get('seuil_franchise', getattr(self.instance, 'seuil_franchise', None))
        if majore is not None and seuil is not None and majore < seuil:
            raise serializers.ValidationError({'seuil_majore': 'Le seuil majoré ne peut être inférieur au seuil.'})
        return attrs
