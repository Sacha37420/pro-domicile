"""Paiements (journal immuable et chaîné), affectations aux RDV, annulations, factures."""
import hashlib
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q

from .base import Possede, montant, positif

ZERO = Decimal('0')


class PaiementImmuable(Exception):
    """Un paiement ne se modifie ni ne se supprime (règle « Paiement immuable et chaîné »)."""


class PaiementQuerySet(models.QuerySet):
    def delete(self):
        raise PaiementImmuable('Un paiement ne se supprime jamais : saisissez une correction de signe inverse.')

    def update(self, **kwargs):
        if set(kwargs) - {'statut'}:
            raise PaiementImmuable('Seul le statut d’un paiement évolue.')
        return super().update(**kwargs)


class Paiement(Possede):
    """Paiement reçu, quelle qu'en soit la source : chaque source écrit ici par un adaptateur.
    Journal : jamais modifié ni supprimé ; une correction est un paiement de signe inverse
    (`corrige`). Seul le statut évolue, par l'adaptateur de la source."""

    SOURCES = [('stripe', 'Stripe'), ('sumup', 'SumUp'), ('wecasa_releve', 'Relevé Wecasa'),
               ('zen_agenda', 'Zen Agenda'), ('manuel', 'Saisie manuelle')]
    NATURES = [('arrhes', 'Arrhes'), ('acompte', 'Acompte'), ('solde', 'Solde'),
               ('vente_bon_cadeau', 'Vente de bon cadeau'), ('utilisation_bon_cadeau', 'Utilisation de bon cadeau'),
               ('versement_plateforme', 'Versement de plateforme'), ('remboursement', 'Remboursement'),
               ('pourboire', 'Pourboire'), ('autre', 'Autre')]
    STATUTS = [('en_attente', 'En attente'), ('encaisse', 'Encaissé'), ('rembourse', 'Remboursé'),
               ('echoue', 'Échoué')]
    MOYENS = [('carte_en_ligne', 'Carte en ligne'), ('terminal', 'Terminal'), ('especes', 'Espèces'),
              ('cheque', 'Chèque'), ('virement', 'Virement'), ('lydia', 'Lydia / Sumeria'), ('paypal', 'PayPal'),
              ('autre', 'Autre')]
    NATURES_AVANCE = ('arrhes', 'acompte')

    source = models.CharField(max_length=16, choices=SOURCES)
    identifiant_externe = models.CharField(max_length=255)
    nature = models.CharField(max_length=24, choices=NATURES)
    statut = models.CharField(max_length=12, choices=STATUTS, default='encaisse')
    montant_brut = montant()
    frais_prestataire = montant(default=ZERO)
    net = montant()
    devise = models.CharField(max_length=3, default='EUR', validators=[RegexValidator(r'^[A-Z]{3}$')])
    date_encaissement = models.DateTimeField()
    libelle = models.CharField(max_length=500, blank=True)
    payeur_nom = models.CharField(max_length=160, blank=True)
    payeur_email = models.EmailField(blank=True)
    payeur_telephone = models.CharField(max_length=30, blank=True)
    moyen = models.CharField(max_length=16, choices=MOYENS)
    metadonnees_brutes = models.JSONField(default=dict, blank=True)
    empreinte_chainage = models.CharField(max_length=64, editable=False,
                                          validators=[RegexValidator(r'^[0-9a-f]{64}$')])
    canal = models.ForeignKey('CanalVente', on_delete=models.SET_NULL, null=True, blank=True, related_name='paiements')
    corrige = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='corrections')
    cree_le = models.DateTimeField(auto_now_add=True)

    objects = PaiementQuerySet.as_manager()

    class Meta:
        ordering = ['-date_encaissement', '-id']
        constraints = [
            models.UniqueConstraint(fields=['owner_email', 'source', 'identifiant_externe'],
                                    name='paiement_identifiant_externe_unique_par_source'),
            models.CheckConstraint(condition=Q(net=F('montant_brut') - F('frais_prestataire')),
                                   name='paiement_net_coherent'),
        ]

    def __str__(self):
        return f'Paiement {self.pk} ({self.montant_brut} €)'

    # ── Immuabilité ──
    def save(self, *args, **kwargs):
        if self.pk and not self._state.adding:
            champs = kwargs.get('update_fields')
            if champs is None or set(champs) - {'statut'}:
                raise PaiementImmuable('Un paiement ne se modifie jamais : seul son statut évolue.')
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PaiementImmuable('Un paiement ne se supprime jamais : saisissez une correction de signe inverse.')

    # ── Chaînage ──
    def champs_immuables(self) -> str:
        from datetime import timezone as tz
        date = self.date_encaissement.astimezone(tz.utc).isoformat()
        valeurs = [self.owner_email, self.source, self.identifiant_externe, self.nature,
                   f'{Decimal(self.montant_brut):.2f}', f'{Decimal(self.frais_prestataire):.2f}',
                   f'{Decimal(self.net):.2f}', self.devise, date, self.moyen, self.libelle, self.payeur_nom,
                   self.payeur_email, self.payeur_telephone]
        return '\x1f'.join(str(v) for v in valeurs)

    def calculer_empreinte(self, precedente: str) -> str:
        return hashlib.sha256(f'{precedente}\x1e{self.champs_immuables()}'.encode()).hexdigest()

    def montant_affecte(self) -> Decimal:
        return sum((a.montant_affecte for a in self.affectations.filter(validee=True)), ZERO)

    def reste_a_affecter(self) -> Decimal:
        return self.montant_brut - self.montant_affecte()


class Affectation(models.Model):
    """Part d'un paiement affectée à un RDV ; garde la méthode et la raison (diagnostic)."""

    METHODES = [('lien_direct', 'Lien direct'), ('saisie_depuis_rdv', 'Saisie depuis le RDV'),
                ('code_reference', 'Code de référence'), ('score_auto', 'Score'), ('manuelle', 'Manuelle')]

    montant_affecte = montant()
    frais_affectes = montant(default=ZERO)
    methode = models.CharField(max_length=20, choices=METHODES)
    raison = models.CharField(max_length=255)
    score = models.DecimalField(max_digits=4, decimal_places=3, null=True, blank=True,
                                validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('1'))])
    validee = models.BooleanField(default=False)
    validee_le = models.DateTimeField(null=True, blank=True)
    rejetee_le = models.DateTimeField(null=True, blank=True)
    paiement = models.ForeignKey(Paiement, on_delete=models.PROTECT, related_name='affectations')
    rendez_vous = models.ForeignKey('RendezVous', on_delete=models.PROTECT, related_name='affectations')

    class Meta:
        ordering = ['id']
        constraints = [
            models.UniqueConstraint(fields=['paiement', 'rendez_vous'], name='affectation_unique'),
            models.CheckConstraint(condition=Q(score__isnull=True) | (Q(score__gte=0) & Q(score__lte=1)),
                                   name='affectation_score_0_1'),
        ]


class Annulation(models.Model):
    """Annulation d'un RDV et sort de son avance (proposé par l'app, confirmé par l'utilisateur)."""

    INITIATIVES = [('client', 'Client'), ('pro', 'Professionnel')]
    ISSUES = [('remboursee', 'Remboursée'), ('conservee', 'Conservée'), ('reportee', 'Reportée'),
              ('restituee_au_double', 'Restituée au double')]

    date = models.DateTimeField()
    initiative = models.CharField(max_length=8, choices=INITIATIVES)
    issue_avance = models.CharField(max_length=20, choices=ISSUES)
    montant_concerne = positif(default=ZERO)
    motif = models.TextField(blank=True)
    rendez_vous = models.OneToOneField('RendezVous', on_delete=models.CASCADE, related_name='annulation')
    nouveau_rdv = models.ForeignKey('RendezVous', on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='reports_recus')

    class Meta:
        ordering = ['-date']
        constraints = [
            models.CheckConstraint(condition=~Q(issue_avance='reportee') | Q(nouveau_rdv__isnull=False),
                                   name='annulation_report_avec_nouveau_rdv'),
            models.CheckConstraint(condition=~Q(issue_avance='restituee_au_double') | Q(initiative='pro'),
                                   name='annulation_double_si_pro'),
        ]

    def clean(self):
        if self.issue_avance == 'reportee' and not self.nouveau_rdv_id:
            raise ValidationError({'nouveau_rdv': 'Un report exige le nouveau rendez-vous.'})
        if self.issue_avance == 'restituee_au_double' and self.initiative != 'pro':
            raise ValidationError({'issue_avance': 'La restitution au double ne vaut que si le professionnel annule.'})


class Facture(Possede):
    """Facture ou avoir (module désactivable). Numéro attribué à l'émission dans une séquence
    continue sans trou ; une facture émise ne se modifie plus (avoir)."""

    TYPES = [('facture', 'Facture'), ('avoir', 'Avoir')]
    STATUTS = [('brouillon', 'Brouillon'), ('emise', 'Émise'), ('envoyee', 'Envoyée'), ('payee', 'Payée')]

    numero = models.CharField(max_length=40, null=True, blank=True)
    type = models.CharField(max_length=8, choices=TYPES, default='facture')
    date = models.DateField()
    totaux_par_taux = models.JSONField(default=dict, blank=True)
    total_ttc = montant(default=ZERO)
    mentions = models.JSONField(default=dict, blank=True)
    pdf = models.CharField(max_length=500, blank=True, help_text='Chemin du PDF dans le service storage.')
    statut = models.CharField(max_length=10, choices=STATUTS, default='brouillon')
    client = models.ForeignKey('Client', on_delete=models.PROTECT, related_name='factures')
    rendez_vous = models.ForeignKey('RendezVous', on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='factures')
    facture_origine = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True,
                                        related_name='avoirs')

    class Meta:
        ordering = ['-date', '-id']
        constraints = [models.UniqueConstraint(fields=['owner_email', 'numero'], condition=Q(numero__isnull=False),
                                               name='facture_numero_unique')]

    def __str__(self):
        return self.numero or f'Brouillon {self.pk}'


class SequenceFacture(models.Model):
    """Dernier numéro attribué, par professionnel et par année (verrou de ligne à l'émission)."""

    owner_email = models.EmailField(max_length=255)
    annee = models.PositiveIntegerField()
    dernier = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['owner_email', 'annee'], name='sequence_facture_unique')]


class LienPaiement(Possede):
    """Lien de paiement Stripe créé depuis un RDV (usage unique). Garde l'identifiant Stripe du lien :
    le paiement reçu par ce lien est affecté au RDV en lien direct, même sans métadonnées."""

    NATURES = [('arrhes', 'Arrhes'), ('acompte', 'Acompte'), ('solde', 'Solde')]

    rendez_vous = models.ForeignKey('RendezVous', on_delete=models.CASCADE, related_name='liens_paiement')
    nature = models.CharField(max_length=8, choices=NATURES)
    montant = positif()
    identifiant_stripe = models.CharField(max_length=255)
    url = models.URLField(max_length=500)
    cree_le = models.DateTimeField()
    envoye_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-cree_le']
        constraints = [models.UniqueConstraint(fields=['owner_email', 'identifiant_stripe'], name='lien_paiement_unique')]
