"""Risques probabilistes des déplacements, incidents réellement survenus, soirées déclarées.
Données sensibles (comportement) : le professionnel seul les voit. Ne servent qu'à la rentabilité
réelle, jamais à la TVA ni aux charges déductibles."""
from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from .base import Possede, montant, positif

ZERO = Decimal('0')


class Risque(Possede):
    CATEGORIES = [('stationnement', 'Stationnement'), ('vitesse', 'Vitesse'), ('fourriere', 'Fourrière'),
                  ('sinistre', 'Sinistre'), ('comportement', 'Comportement'), ('autre', 'Autre')]
    UNITES = [('par_trajet', 'Par trajet'), ('par_100_km', 'Par 100 km'), ('par_1000_km', 'Par 1 000 km'),
              ('par_rdv_en_zone_urbaine', 'Par RDV en zone urbaine'), ('par_trajet_de_nuit', 'Par trajet de nuit'),
              ('par_trajet_lendemain_de_soiree', 'Par trajet le lendemain d’une soirée')]

    libelle = models.CharField(max_length=120)
    categorie = models.CharField(max_length=14, choices=CATEGORIES)
    unite_exposition = models.CharField(max_length=32, choices=UNITES)
    probabilite = models.DecimalField(max_digits=8, decimal_places=6,
                                      validators=[MinValueValidator(ZERO), MaxValueValidator(Decimal('1'))])
    montant_moyen = positif(default=ZERO)
    jours_immobilisation = models.DecimalField(max_digits=6, decimal_places=2, default=ZERO,
                                               validators=[MinValueValidator(ZERO)])
    hausse_assurance_annuelle = positif(default=ZERO)
    conditions = models.JSONField(default=dict, blank=True)
    actif = models.BooleanField(default=False)

    class Meta:
        ordering = ['-actif', 'libelle']
        constraints = [
            models.CheckConstraint(condition=Q(probabilite__gte=0) & Q(probabilite__lte=1), name='risque_probabilite_0_1'),
            models.UniqueConstraint(fields=['owner_email', 'libelle'], name='risque_libelle_unique'),
        ]

    def __str__(self):
        return self.libelle


class Incident(Possede):
    """Incident réellement survenu, jamais modifié. Déclenche une proposition de recalibrage."""

    date = models.DateTimeField()
    montant_reel = montant(default=ZERO, validators=[MinValueValidator(ZERO)])
    jours_immobilisation_reels = models.DecimalField(max_digits=6, decimal_places=2, default=ZERO,
                                                     validators=[MinValueValidator(ZERO)])
    piece = models.CharField(max_length=500, blank=True, help_text='Chemin de la pièce dans le service storage.')
    commentaire = models.TextField(blank=True)
    risque = models.ForeignKey(Risque, on_delete=models.PROTECT, related_name='incidents')
    trajet = models.ForeignKey('Trajet', on_delete=models.SET_NULL, null=True, blank=True, related_name='incidents')

    class Meta:
        ordering = ['-date', '-id']


class SoireeDeclaree(Possede):
    """Soirée déclarée en un geste : les trajets du lendemain matin sont « lendemain de soirée »."""

    fin_le = models.DateTimeField()

    class Meta:
        ordering = ['-fin_le']
