"""Sérialiseurs du module déplacements."""
from rest_framework import serializers

from ..models import BaremeKm, RendezVous, Trajet, Vehicule
from .base import ProSerializer

CHAMPS_COUT_REEL = ('consommation_100km', 'prix_energie')


class VehiculeSerializer(ProSerializer):
    class Meta:
        model = Vehicule
        fields = ['id', 'nom', 'energie', 'genre', 'puissance_fiscale', 'methode_cout', 'consommation_100km',
                  'prix_energie', 'entretien_par_km', 'pneus_par_km', 'assurance_annuelle', 'amortissement_annuel',
                  'km_annuels_estimes', 'part_usage_pro_pct', 'tva_recuperable_energie_pct', 'par_defaut']

    def validate(self, attrs):
        """Règle « Coût certain : barème OU coût réel » : le coût réel exige consommation et prix de
        l'énergie ; jamais les deux méthodes à la fois (une seule `methode_cout`)."""
        def valeur(c):
            return attrs.get(c, getattr(self.instance, c, None))
        if valeur('methode_cout') == 'cout_reel':
            manquants = [c for c in CHAMPS_COUT_REEL if valeur(c) in (None, '')]
            if manquants:
                raise serializers.ValidationError({c: 'Requis pour la méthode « coût réel ».' for c in manquants})
        return attrs


class BaremeKmSerializer(serializers.ModelSerializer):
    class Meta:
        model = BaremeKm
        fields = ['id', 'annee', 'genre', 'puissance_min', 'puissance_max', 'km_min', 'km_max', 'coefficient_a',
                  'constante_b', 'majoration_electrique_pct', 'source', 'publie_le']

    def validate(self, attrs):
        def valeur(c):
            return attrs.get(c, getattr(self.instance, c, None))
        if valeur('puissance_max') is not None and valeur('puissance_max') < valeur('puissance_min'):
            raise serializers.ValidationError({'puissance_max': 'Inférieure à la puissance minimale.'})
        if valeur('km_max') is not None and valeur('km_max') < valeur('km_min'):
            raise serializers.ValidationError({'km_max': 'Inférieur au minimum de la tranche.'})
        return attrs


class TrajetSerializer(ProSerializer):
    liens_possedes = {'rdv_arrivee': 'owner_email', 'vehicule': 'owner_email'}
    rdv_arrivee = serializers.PrimaryKeyRelatedField(queryset=RendezVous.objects.all(), required=False, allow_null=True)
    vehicule = serializers.PrimaryKeyRelatedField(queryset=Vehicule.objects.all(), required=False, allow_null=True)
    client_nom = serializers.SerializerMethodField()
    vehicule_nom = serializers.CharField(source='vehicule.nom', read_only=True, default=None)

    class Meta:
        model = Trajet
        fields = ['id', 'date', 'depart_le', 'origine_latitude', 'origine_longitude', 'destination_latitude',
                  'destination_longitude', 'km', 'duree_minutes', 'methode', 'de_nuit', 'lendemain_de_soiree',
                  'cout_certain', 'cout_risque_attendu', 'rdv_arrivee', 'client_nom', 'retour', 'vehicule',
                  'vehicule_nom']
        read_only_fields = ['methode', 'de_nuit', 'lendemain_de_soiree', 'cout_certain', 'cout_risque_attendu']

    def get_client_nom(self, obj):
        return str(obj.rdv_arrivee.client) if obj.rdv_arrivee_id else None

    def validate(self, attrs):
        if self.instance is not None:
            rdv = self.instance.rdv_arrivee
            if rdv is not None and rdv.statut == 'cloture' and set(attrs) - {'vehicule'}:
                from ..erreurs import Conflit
                raise Conflit('Ce trajet appartient à un rendez-vous clôturé : rouvrez le rendez-vous pour le corriger.')
        return attrs
