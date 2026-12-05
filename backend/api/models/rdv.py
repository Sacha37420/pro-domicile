"""Rendez-vous, pivot de l'application : lignes au prix figé, cycle de vie, réouvertures."""
import secrets
from decimal import Decimal

from django.core.validators import MinValueValidator, RegexValidator
from django.db import IntegrityError, models, transaction
from django.db.models import Q

from .base import TAUX_TVA, Possede, positif

# Alphabet sans O, 0, I, 1 (lisible au téléphone) — motif ^[A-HJ-NP-Z2-9]{6}$.
ALPHABET_CODE = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
MOTIF_CODE = r'^[A-HJ-NP-Z2-9]{6}$'


def tirer_code() -> str:
    return ''.join(secrets.choice(ALPHABET_CODE) for _ in range(6))


class RendezVous(Possede):
    """Rendez-vous du professionnel. Calculés, non stockés : montant attendu TTC, avance payée,
    commission attendue (voir `services/rdv.py`)."""

    STATUTS = [('a_qualifier', 'À qualifier'), ('prevu', 'Prévu'), ('confirme', 'Confirmé'),
               ('effectue', 'Effectué'), ('cloture', 'Clôturé'), ('annule', 'Annulé'),
               ('non_honore', 'Non honoré'), ('ignore', 'Ignoré')]
    SOURCES = [('app', "L'app"), ('google', 'Google'), ('outlook', 'Outlook'), ('ical', 'iCal'), ('autre', 'Autre')]
    NATURES_AVANCE = [('arrhes', 'Arrhes'), ('acompte', 'Acompte')]

    debut = models.DateTimeField()
    fin = models.DateTimeField()
    statut = models.CharField(max_length=12, choices=STATUTS, default='a_qualifier')
    source = models.CharField(max_length=10, choices=SOURCES, default='app')
    identifiant_externe = models.CharField(max_length=255, null=True, blank=True)
    agenda_externe = models.CharField(max_length=255, blank=True)
    titre_externe = models.CharField(max_length=255, blank=True)
    code_reference = models.CharField(max_length=6, editable=False,
                                      validators=[RegexValidator(MOTIF_CODE, 'Code de référence invalide.')])
    avance_demandee = positif(default=Decimal('0'))
    nature_avance = models.CharField(max_length=8, choices=NATURES_AVANCE, blank=True)
    commentaire = models.TextField(blank=True)
    etag_externe = models.CharField(max_length=255, blank=True)
    synchronise_le = models.DateTimeField(null=True, blank=True)
    modifie_dans_app_le = models.DateTimeField(null=True, blank=True)
    client = models.ForeignKey('Client', on_delete=models.PROTECT, related_name='rendez_vous')
    adresse = models.ForeignKey('AdresseClient', on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='rendez_vous')
    canal = models.ForeignKey('CanalVente', on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='rendez_vous')

    class Meta:
        ordering = ['debut']
        constraints = [
            models.UniqueConstraint(fields=['owner_email', 'code_reference'], name='rdv_code_reference_unique'),
            models.UniqueConstraint(fields=['owner_email', 'source', 'identifiant_externe'],
                                    condition=Q(identifiant_externe__isnull=False),
                                    name='rdv_identifiant_externe_unique_par_source'),
            models.CheckConstraint(condition=Q(fin__gt=models.F('debut')), name='rdv_fin_apres_debut'),
            models.CheckConstraint(condition=Q(avance_demandee__gte=0), name='rdv_avance_positive'),
        ]
        indexes = [models.Index(fields=['owner_email', 'debut'])]

    def __str__(self):
        return f'RDV {self.code_reference} ({self.debut:%d/%m/%Y %H:%M})'

    def save(self, *args, **kwargs):
        """Règle « Code de référence du RDV » : tiré à la création, nouveau tirage en cas de
        collision, jamais modifié ensuite (champ non éditable)."""
        if self.pk or self.code_reference:
            return super().save(*args, **kwargs)
        for _ in range(20):
            self.code_reference = tirer_code()
            if RendezVous.objects.filter(owner_email=self.owner_email, code_reference=self.code_reference).exists():
                continue
            try:
                with transaction.atomic():
                    return super().save(*args, **kwargs)
            except IntegrityError as exc:
                if 'rdv_code_reference_unique' not in str(exc):
                    raise
        raise IntegrityError('rdv_code_reference_unique : aucun code libre après 20 tirages')


class LigneRdv(models.Model):
    """Prestation d'un RDV. Prix unitaire TTC et taux de TVA figés à l'ajout (prix canal, sinon
    variante, sinon prestation). Figée quand le RDV est clôturé. `remise` : euros, sur la ligne."""

    quantite = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    prix_unitaire_ttc = positif()
    remise = positif(default=Decimal('0'))
    taux_tva = models.CharField(max_length=4, choices=TAUX_TVA)
    rendez_vous = models.ForeignKey(RendezVous, on_delete=models.CASCADE, related_name='lignes')
    prestation = models.ForeignKey('Prestation', on_delete=models.PROTECT, related_name='lignes_rdv')
    variante = models.ForeignKey('VariantePrestation', on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='lignes_rdv')

    class Meta:
        ordering = ['id']
        constraints = [
            models.CheckConstraint(condition=Q(quantite__gte=1), name='ligne_quantite_positive'),
            models.CheckConstraint(condition=Q(remise__gte=0), name='ligne_remise_positive'),
        ]

    def montant_ttc(self) -> Decimal:
        return max(Decimal('0'), self.prix_unitaire_ttc * self.quantite - self.remise)

    def duree_minutes(self) -> int:
        source = self.variante or self.prestation
        return source.duree_minutes * self.quantite


class ReouvertureRdv(models.Model):
    """Trace d'une réouverture d'un RDV clôturé (journal jamais modifié)."""

    motif = models.TextField()
    rouvert_le = models.DateTimeField()
    rouvert_par = models.EmailField()
    etat_avant_reouverture = models.JSONField()
    rendez_vous = models.ForeignKey(RendezVous, on_delete=models.CASCADE, related_name='reouvertures')

    class Meta:
        ordering = ['-rouvert_le']
