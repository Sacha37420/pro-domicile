"""Bons cadeaux et leurs utilisations, événements de webhook, attestations de plateforme."""
from decimal import Decimal

from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q, Sum

from .base import Possede, montant, positif

ZERO = Decimal('0')
ALPHABET_CODE = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'


class BonCadeau(Possede):
    """Bon cadeau vendu par le professionnel. Solde = montant initial − utilisations.
    Son utilisation sur un RDV est un moyen de paiement du RDV, pas un nouvel encaissement."""

    TYPES = [('montant', 'Montant'), ('prestation', 'Prestation')]
    NATURES_TVA = [('usage_unique', 'Usage unique'), ('usages_multiples', 'Usages multiples')]
    STATUTS = [('actif', 'Actif'), ('partiellement_utilise', 'Partiellement utilisé'), ('utilise', 'Utilisé'),
               ('expire', 'Expiré'), ('annule', 'Annulé')]
    ORIGINES = [('stripe', 'Stripe'), ('zen_agenda', 'Zen Agenda'), ('saisi', 'Saisi')]
    UTILISABLES = ('actif', 'partiellement_utilise')

    code = models.CharField(max_length=12, validators=[RegexValidator(r'^[A-HJ-NP-Z2-9]{6,12}$')])
    acheteur_nom = models.CharField(max_length=160)
    acheteur_email = models.EmailField(blank=True)
    beneficiaire_nom = models.CharField(max_length=160, blank=True)
    beneficiaire_email = models.EmailField(blank=True)
    type = models.CharField(max_length=10, choices=TYPES, default='montant')
    montant_initial = positif()
    vendu_le = models.DateField()
    valable_jusqu_au = models.DateField()
    nature_tva = models.CharField(max_length=16, choices=NATURES_TVA)
    statut = models.CharField(max_length=22, choices=STATUTS, default='actif')
    pdf = models.CharField(max_length=500, blank=True, help_text='Chemin du PDF dans le service storage.')
    origine = models.CharField(max_length=10, choices=ORIGINES, default='saisi')
    prestation_offerte = models.ForeignKey('Prestation', on_delete=models.SET_NULL, null=True, blank=True,
                                           related_name='bons_cadeaux')
    paiement_vente = models.OneToOneField('Paiement', on_delete=models.SET_NULL, null=True, blank=True,
                                          related_name='bon_cadeau_vendu')

    class Meta:
        ordering = ['-vendu_le', '-id']
        constraints = [
            models.UniqueConstraint(fields=['owner_email', 'code'], name='bon_code_unique'),
            models.CheckConstraint(condition=~Q(type='prestation') | Q(prestation_offerte__isnull=False),
                                   name='bon_prestation_si_type_prestation'),
        ]

    def __str__(self):
        return f'Bon {self.code}'

    def utilise(self) -> Decimal:
        return self.utilisations.aggregate(s=Sum('montant_utilise'))['s'] or ZERO

    def solde(self) -> Decimal:
        return self.montant_initial - self.utilise()


class UtilisationBon(models.Model):
    montant_utilise = montant(validators=[MinValueValidator(Decimal('0.01'))])
    date = models.DateField()
    bon = models.ForeignKey(BonCadeau, on_delete=models.PROTECT, related_name='utilisations')
    rendez_vous = models.ForeignKey('RendezVous', on_delete=models.PROTECT, related_name='bons_utilises')

    class Meta:
        ordering = ['-date', '-id']
        constraints = [models.CheckConstraint(condition=Q(montant_utilise__gt=0), name='utilisation_montant_positif')]


class EvenementWebhook(Possede):
    """Événement de webhook reçu : sert à l'idempotence. Aucune donnée de carte n'y est gardée."""

    FOURNISSEURS = [('stripe', 'Stripe'), ('sumup', 'SumUp')]

    fournisseur = models.CharField(max_length=10, choices=FOURNISSEURS)
    identifiant_evenement = models.CharField(max_length=255)
    type_evenement = models.CharField(max_length=120)
    recu_le = models.DateTimeField()
    traite = models.BooleanField(default=False)

    class Meta:
        ordering = ['-recu_le']
        constraints = [models.UniqueConstraint(fields=['fournisseur', 'identifiant_evenement'],
                                               name='evenement_webhook_unique')]


class AttestationPlateforme(Possede):
    annee = models.PositiveIntegerField(validators=[MinValueValidator(2000)])
    montant_declare = positif()
    document = models.CharField(max_length=500, blank=True, help_text='Chemin du document dans le service storage.')
    canal = models.ForeignKey('CanalVente', on_delete=models.PROTECT, related_name='attestations')

    class Meta:
        ordering = ['-annee']
        constraints = [models.UniqueConstraint(fields=['owner_email', 'canal', 'annee'], name='attestation_unique')]
