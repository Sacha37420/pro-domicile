"""TVA : périodes de déclaration (calculées, déclarées puis figées) et seuils de franchise (liste commune)."""
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q

from .base import Possede, montant

ZERO = Decimal('0')


class PeriodeTVA(Possede):
    """Période de déclaration de TVA (module masqué en franchise). Rend les montants à reporter sur
    la CA3 ou la CA12 sans rien déposer. Déclarée ou payée : figée avec l'instantané de son calcul."""

    STATUTS = [('ouverte', 'Ouverte'), ('calculee', 'Calculée'), ('declaree', 'Déclarée'), ('payee', 'Payée')]
    FORMULAIRES = [('CA3', 'CA3 (mensuelle ou trimestrielle)'), ('CA12', 'CA12 (annuelle)')]
    FIGES = ('declaree', 'payee')

    debut = models.DateField()
    fin = models.DateField()
    statut = models.CharField(max_length=10, choices=STATUTS, default='ouverte')
    formulaire = models.CharField(max_length=4, choices=FORMULAIRES)
    tva_collectee_par_taux = models.JSONField(default=dict, blank=True)
    tva_deductible_biens_services = montant(default=ZERO)
    tva_deductible_immobilisations = montant(default=ZERO)
    tva_autoliquidee = montant(default=ZERO)
    credit_reporte = montant(default=ZERO)
    montant_du = montant(default=ZERO)
    instantane_calcul = models.JSONField(default=dict, blank=True)
    declaree_le = models.DateTimeField(null=True, blank=True)
    payee_le = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ['-debut']
        constraints = [
            models.UniqueConstraint(fields=['owner_email', 'debut'], name='periode_tva_unique'),
            models.CheckConstraint(condition=Q(fin__gte=F('debut')), name='periode_tva_dates'),
        ]

    def __str__(self):
        return f'TVA du {self.debut:%d/%m/%Y} au {self.fin:%d/%m/%Y}'

    @property
    def figee(self) -> bool:
        return self.statut in self.FIGES


class SeuilTVA(models.Model):
    """Seuils de franchise en base de TVA par année et nature d'activité (liste commune éditée par un
    administrateur). Jamais codés en dur : chargés depuis la source officielle (source gardée)."""

    NATURES = [('prestations_services', 'Prestations de services'), ('ventes', 'Ventes de marchandises')]

    annee = models.PositiveIntegerField(validators=[MinValueValidator(2000)])
    nature_activite = models.CharField(max_length=20, choices=NATURES, default='prestations_services')
    seuil_franchise = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(ZERO)])
    seuil_majore = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
                                       validators=[MinValueValidator(ZERO)])
    source = models.URLField(max_length=500)
    verifie_le = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ['-annee', 'nature_activite']
        constraints = [models.UniqueConstraint(fields=['annee', 'nature_activite'], name='seuil_tva_unique')]

    def __str__(self):
        return f'Seuil de franchise {self.annee} ({self.nature_activite})'
