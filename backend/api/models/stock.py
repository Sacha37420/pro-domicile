"""Module stock : fournisseurs, articles, achats et leurs lignes, mouvements de stock (journal),
recettes des prestations. Quantité en stock et CUMP se calculent depuis les mouvements, jamais saisis."""
from decimal import Decimal

from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q, Sum

from .base import TAUX_TVA, Possede, montant, pourcentage

ZERO = Decimal('0')


def quantite(**kw):
    """Quantité (unité d'usage ou d'achat), trois décimales."""
    return models.DecimalField(max_digits=12, decimal_places=3, **kw)


def cout_unitaire(**kw):
    """Coût unitaire HT : six décimales (un flacon de 500 ml à 12,50 € → 0,025 € le ml)."""
    return models.DecimalField(max_digits=16, decimal_places=6, validators=[MinValueValidator(ZERO)], **kw)


class Fournisseur(Possede):
    """Fournisseur de produits. Le pays sert à l'autoliquidation de TVA sur les achats hors de France."""

    nom = models.CharField(max_length=160)
    email = models.EmailField(blank=True)
    site = models.URLField(blank=True)
    pays = models.CharField(max_length=2, default='FR', validators=[RegexValidator(r'^[A-Z]{2}$')])

    class Meta:
        ordering = ['nom']
        constraints = [models.UniqueConstraint(fields=['owner_email', 'nom'], name='fournisseur_nom_unique')]

    def __str__(self):
        return self.nom


class Article(Possede):
    """Produit consommable suivi en stock. Facteur de conversion = unités d'usage par unité d'achat."""

    UNITES = [('ml', 'ml'), ('g', 'g'), ('piece', 'pièce'), ('cm', 'cm'), ('dose', 'dose')]

    nom = models.CharField(max_length=160)
    reference = models.CharField(max_length=80, blank=True)
    unite_usage = models.CharField(max_length=6, choices=UNITES)
    unite_achat = models.CharField(max_length=80)
    facteur_conversion = models.DecimalField(max_digits=12, decimal_places=4, validators=[MinValueValidator(ZERO)])
    seuil_alerte = quantite(null=True, blank=True, validators=[MinValueValidator(ZERO)])
    taux_tva_achat = models.CharField(max_length=4, choices=TAUX_TVA, default='20')
    actif = models.BooleanField(default=True)
    import_origine = models.ForeignKey('Import', on_delete=models.SET_NULL, null=True, blank=True,
                                       related_name='articles_crees')

    class Meta:
        ordering = ['nom']
        constraints = [
            models.UniqueConstraint(fields=['owner_email', 'nom'], name='article_nom_unique'),
            models.CheckConstraint(condition=Q(facteur_conversion__gt=0), name='article_facteur_positif'),
        ]

    def __str__(self):
        return self.nom

    def quantite_en_stock(self) -> Decimal:
        return self.mouvements.aggregate(s=Sum('quantite'))['s'] or ZERO


class Achat(Possede):
    """Facture d'achat fournisseur. Valider crée les entrées de stock ; un achat validé est figé.
    Totaux recalculés par le serveur depuis les lignes."""

    STATUTS = [('brouillon', 'Brouillon'), ('valide', 'Validé')]

    date = models.DateField()
    numero_facture_fournisseur = models.CharField(max_length=80, blank=True)
    total_ht = montant(default=ZERO)
    total_tva = montant(default=ZERO)
    total_ttc = montant(default=ZERO)
    piece = models.CharField(max_length=500, blank=True, help_text='Chemin de la pièce dans le service storage.')
    paye_le = models.DateField(null=True, blank=True)
    statut = models.CharField(max_length=10, choices=STATUTS, default='brouillon')
    fournisseur = models.ForeignKey(Fournisseur, on_delete=models.PROTECT, null=True, blank=True,
                                    related_name='achats')

    class Meta:
        ordering = ['-date', '-id']

    def __str__(self):
        return f'Achat du {self.date:%d/%m/%Y}'

    def etranger(self) -> bool:
        return bool(self.fournisseur and self.fournisseur.pays != 'FR')


class LigneAchat(models.Model):
    quantite_achat = quantite()
    prix_unitaire_ht = models.DecimalField(max_digits=12, decimal_places=4, validators=[MinValueValidator(ZERO)])
    taux_tva = models.CharField(max_length=4, choices=TAUX_TVA, default='20')
    tva_recuperable_pct = pourcentage(default=Decimal('100'))
    achat = models.ForeignKey(Achat, on_delete=models.CASCADE, related_name='lignes')
    article = models.ForeignKey(Article, on_delete=models.PROTECT, related_name='lignes_achat')

    class Meta:
        ordering = ['id']
        constraints = [
            models.CheckConstraint(condition=Q(quantite_achat__gt=0), name='ligne_achat_quantite_positive'),
            models.CheckConstraint(condition=Q(tva_recuperable_pct__gte=0) & Q(tva_recuperable_pct__lte=100),
                                   name='ligne_achat_tva_recup_0_100'),
        ]

    def montant_ht(self) -> Decimal:
        return (self.quantite_achat * self.prix_unitaire_ht).quantize(Decimal('0.01'))

    def montant_tva(self) -> Decimal:
        return (self.montant_ht() * Decimal(self.taux_tva) / 100).quantize(Decimal('0.01'))


class MouvementStock(Possede):
    """Journal du stock, jamais modifié : quantité signée en unité d'usage, coût unitaire HT du moment.
    Une erreur se corrige par un mouvement inverse."""

    TYPES = [('entree_achat', 'Entrée (achat)'), ('sortie_rdv', 'Sortie (rendez-vous)'),
             ('ajustement_inventaire', 'Ajustement d’inventaire'), ('perte', 'Perte'), ('retour', 'Retour')]

    type = models.CharField(max_length=22, choices=TYPES)
    quantite = quantite()
    cout_unitaire_ht = cout_unitaire()
    date = models.DateTimeField()
    commentaire = models.CharField(max_length=255, blank=True)
    article = models.ForeignKey(Article, on_delete=models.PROTECT, related_name='mouvements')
    achat = models.ForeignKey(Achat, on_delete=models.SET_NULL, null=True, blank=True, related_name='mouvements')
    rendez_vous = models.ForeignKey('RendezVous', on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='mouvements_stock')

    class Meta:
        ordering = ['-date', '-id']
        constraints = [models.CheckConstraint(condition=~Q(quantite=0), name='mouvement_quantite_non_nulle')]


class LigneRecette(models.Model):
    """Quantité d'un article (unité d'usage) consommée par une prestation. Avec une variante, la
    ligne ne vaut que pour cette variante ; sans variante, pour toute la prestation."""

    quantite = quantite()
    prestation = models.ForeignKey('Prestation', on_delete=models.CASCADE, related_name='recette')
    article = models.ForeignKey(Article, on_delete=models.PROTECT, related_name='recettes')
    variante = models.ForeignKey('VariantePrestation', on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='recette')

    class Meta:
        ordering = ['id']
        constraints = [
            models.UniqueConstraint(fields=['prestation', 'article'], name='ligne_recette_unique'),
            models.CheckConstraint(condition=Q(quantite__gt=0), name='ligne_recette_quantite_positive'),
        ]
