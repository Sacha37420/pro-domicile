"""Sérialiseur des charges fixes (règles de saisie : services/rentabilite.valider_charge)."""
from ..models import ChargeFixe
from ..services import rentabilite as svc
from .base import ProSerializer


class ChargeFixeSerializer(ProSerializer):
    class Meta:
        model = ChargeFixe
        fields = ['id', 'libelle', 'categorie', 'montant', 'taux_ca_pct', 'periodicite', 'taux_tva', 'active',
                  'duree_amortissement_annees', 'date_debut']

    def validate(self, attrs):
        return svc.valider_charge(attrs, self.instance)
