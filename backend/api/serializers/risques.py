"""Sérialiseurs des risques, incidents et soirées (données du seul professionnel)."""
from decimal import Decimal

from rest_framework import serializers

from ..models import Incident, Risque, SoireeDeclaree, Trajet
from ..services import risques as svc
from .base import ProSerializer

ZERO = Decimal('0')


class RisqueSerializer(ProSerializer):
    class Meta:
        model = Risque
        fields = ['id', 'libelle', 'categorie', 'unite_exposition', 'probabilite', 'montant_moyen',
                  'jours_immobilisation', 'hausse_assurance_annuelle', 'conditions', 'actif']
        validators = []  # doublon vérifié dans validate_libelle, avec un message lisible

    def validate_conditions(self, v):
        return svc.valider_conditions(v)

    def validate_libelle(self, v):
        v = v.strip()
        acces = self.context.get('acces')
        if acces is not None:
            doublon = Risque.objects.filter(owner_email=acces.owner_email, libelle__iexact=v)
            if self.instance is not None:
                doublon = doublon.exclude(pk=self.instance.pk)
            if doublon.exists():
                raise serializers.ValidationError('Un risque porte déjà ce libellé.')
        return v

    def validate(self, attrs):
        """Règle « Risques modèles désactivés » : un risque ne s'active qu'une fois sa probabilité et son
        coût confirmés (non nuls)."""
        def valeur(c, defaut=ZERO):
            v = attrs.get(c, getattr(self.instance, c, None))
            return defaut if v is None else v
        if valeur('actif', False):
            if valeur('probabilite') <= 0:
                raise serializers.ValidationError(
                    {'probabilite': 'Confirmez la probabilité (supérieure à 0) avant d’activer ce risque.'})
            if valeur('montant_moyen') <= 0 and valeur('jours_immobilisation') <= 0 and valeur('hausse_assurance_annuelle') <= 0:
                raise serializers.ValidationError(
                    {'montant_moyen': 'Confirmez le montant moyen (ou les jours d’immobilisation, ou la hausse '
                                      'd’assurance) avant d’activer ce risque.'})
        return attrs


class IncidentSerializer(ProSerializer):
    liens_possedes = {'risque': 'owner_email', 'trajet': 'owner_email'}
    trajet = serializers.PrimaryKeyRelatedField(queryset=Trajet.objects.all(), required=False, allow_null=True)
    risque_libelle = serializers.CharField(source='risque.libelle', read_only=True)
    a_une_piece = serializers.SerializerMethodField()

    class Meta:
        model = Incident
        fields = ['id', 'date', 'montant_reel', 'jours_immobilisation_reels', 'piece', 'a_une_piece', 'commentaire',
                  'risque', 'risque_libelle', 'trajet']
        read_only_fields = ['piece']

    def get_a_une_piece(self, obj):
        return bool(obj.piece)


class SoireeDeclareeSerializer(ProSerializer):
    fin_le = serializers.DateTimeField(required=False)

    class Meta:
        model = SoireeDeclaree
        fields = ['id', 'fin_le']
