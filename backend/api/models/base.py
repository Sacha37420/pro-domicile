"""Briques communes aux modèles de l'app."""
from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

TAUX_TVA = [('20', '20 %'), ('10', '10 %'), ('5.5', '5,5 %'), ('0', '0 %')]
TAUX_TVA_VALEURS = [c[0] for c in TAUX_TVA]


def taux(valeur) -> Decimal:
    """Taux de TVA (« 20 », « 5.5 »…) en fraction décimale : « 20 » → 0.20."""
    return Decimal(str(valeur)) / Decimal(100)


def montant(**kw):
    """Montant en euros, deux décimales."""
    return models.DecimalField(max_digits=12, decimal_places=2, **kw)


def positif(**kw):
    """Montant en euros, deux décimales, jamais négatif."""
    validators = kw.pop('validators', []) + [MinValueValidator(Decimal('0'))]
    return models.DecimalField(max_digits=12, decimal_places=2, validators=validators, **kw)


def pourcentage(**kw):
    return models.DecimalField(
        max_digits=6, decimal_places=2,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))], **kw)


def latitude(**kw):
    return models.DecimalField(
        max_digits=9, decimal_places=6,
        validators=[MinValueValidator(Decimal('-90')), MaxValueValidator(Decimal('90'))], **kw)


def longitude(**kw):
    return models.DecimalField(
        max_digits=9, decimal_places=6,
        validators=[MinValueValidator(Decimal('-180')), MaxValueValidator(Decimal('180'))], **kw)


class Possede(models.Model):
    """Donnée qui appartient à un professionnel (portée owner) : son email en est la clé."""

    owner_email = models.EmailField(max_length=255, db_index=True, editable=False)

    class Meta:
        abstract = True
