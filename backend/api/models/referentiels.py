"""Listes communes : lues par tout membre, écrites par le seul groupe admins."""
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q

from .base import TAUX_TVA, positif


class Metier(models.Model):
    """Liste commune des métiers."""

    nom = models.CharField(max_length=80)
    slug = models.CharField(max_length=80, unique=True,
                            validators=[RegexValidator(r'^[a-z0-9-]+$', 'Minuscules, chiffres et tirets seulement.')])
    actif = models.BooleanField(default=True)
    donnees_sante_possibles = models.BooleanField(default=False)
    modules_par_defaut = models.JSONField(default=dict, blank=True)
    ordre_affichage = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['ordre_affichage', 'nom']
        constraints = [models.UniqueConstraint(fields=['slug'], name='metier_slug_unique')]

    def __str__(self):
        return self.nom


class ModelePrestation(models.Model):
    """Prestation modèle d'un métier, proposée à cocher."""

    metier = models.ForeignKey(Metier, on_delete=models.CASCADE, related_name='prestations_modeles')
    nom = models.CharField(max_length=120)
    duree_minutes = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1)])
    taux_tva = models.CharField(max_length=4, choices=TAUX_TVA, default='20')
    prix_indicatif_min = positif(null=True, blank=True)
    prix_indicatif_max = positif(null=True, blank=True)
    recette_suggeree = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ['metier__ordre_affichage', 'nom']
        constraints = [
            models.UniqueConstraint(fields=['metier', 'nom'], name='modele_prestation_unique_par_metier'),
            models.CheckConstraint(
                condition=Q(prix_indicatif_min__isnull=True) | Q(prix_indicatif_max__isnull=True)
                | Q(prix_indicatif_min__lte=F('prix_indicatif_max')),
                name='modele_prestation_prix_coherents'),
        ]

    def __str__(self):
        return f'{self.nom} ({self.metier})'
