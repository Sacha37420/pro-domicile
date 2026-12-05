"""Charges fixes du professionnel (ramenées au mois, réparties sur les RDV au prorata du temps)."""
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from .base import TAUX_TVA, Possede, pourcentage, positif


class ChargeFixe(Possede):
    """Assurance, téléphone, logiciel, cotisations, formation, loyer, matériel amorti… Montant saisi
    TTC (celui de la facture). Cotisations : un montant, ou un taux du CA. Matériel amorti : montant
    réparti sur la durée d'amortissement. Jamais d'amende ni de coût de risque."""

    CATEGORIES = [('assurance', 'Assurance'), ('telephone', 'Téléphone'), ('logiciel', 'Logiciel'),
                  ('cotisations', 'Cotisations'), ('formation', 'Formation'), ('loyer', 'Loyer'),
                  ('materiel_amorti', 'Matériel amorti'), ('autre', 'Autre')]
    PERIODICITES = [('mensuelle', 'Mensuelle'), ('trimestrielle', 'Trimestrielle'), ('annuelle', 'Annuelle'),
                    ('ponctuelle', 'Ponctuelle')]

    libelle = models.CharField(max_length=160)
    categorie = models.CharField(max_length=16, choices=CATEGORIES)
    montant = positif(null=True, blank=True)
    taux_ca_pct = pourcentage(null=True, blank=True)
    periodicite = models.CharField(max_length=14, choices=PERIODICITES, default='mensuelle')
    taux_tva = models.CharField(max_length=4, choices=TAUX_TVA, default='20')
    active = models.BooleanField(default=True)
    duree_amortissement_annees = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1)])
    date_debut = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ['-active', 'categorie', 'libelle']
        constraints = [
            models.CheckConstraint(condition=~Q(categorie='materiel_amorti') | Q(duree_amortissement_annees__isnull=False,
                                                                                 duree_amortissement_annees__gte=1),
                                   name='charge_amortissement_duree'),
        ]

    def __str__(self):
        return self.libelle


ZERO = Decimal('0')
