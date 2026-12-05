"""Catalogue du professionnel : catégories, prestations, variantes, prix par canal, historique."""
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from .base import TAUX_TVA, Possede, pourcentage, positif
from .referentiels import ModelePrestation

MODES_AVANCE = [('montant', 'Montant'), ('pourcentage', 'Pourcentage')]


class CategoriePrestation(Possede):
    nom = models.CharField(max_length=80)
    ordre = models.PositiveIntegerField(default=0)
    import_origine = models.ForeignKey('Import', on_delete=models.SET_NULL, null=True, blank=True,
                                       related_name='categories_creees')

    class Meta:
        ordering = ['ordre', 'nom']

    def __str__(self):
        return self.nom


class Prestation(Possede):
    """Prestation du professionnel (créée librement ou copiée d'un modèle, puis la sienne)."""

    nom = models.CharField(max_length=120)
    duree_minutes = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    prix_ttc = positif()
    taux_tva = models.CharField(max_length=4, choices=TAUX_TVA, default='20')
    active = models.BooleanField(default=True)
    avance_mode = models.CharField(max_length=12, choices=MODES_AVANCE, blank=True)
    avance_valeur = positif(null=True, blank=True)
    archivee = models.BooleanField(default=False)
    modele_origine = models.ForeignKey(ModelePrestation, on_delete=models.SET_NULL, null=True, blank=True,
                                       related_name='prestations_copiees')
    categorie = models.ForeignKey(CategoriePrestation, on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name='prestations')
    import_origine = models.ForeignKey('Import', on_delete=models.SET_NULL, null=True, blank=True,
                                       related_name='prestations_creees')

    class Meta:
        ordering = ['categorie__ordre', 'nom']
        constraints = [
            models.CheckConstraint(condition=Q(prix_ttc__gte=0), name='prestation_prix_positif'),
            models.CheckConstraint(condition=Q(duree_minutes__gt=0), name='prestation_duree_positive'),
        ]

    def __str__(self):
        return self.nom


class VariantePrestation(models.Model):
    """Variante d'une prestation (« 30 min », « 60 min ») avec sa durée, son prix, sa recette."""

    prestation = models.ForeignKey(Prestation, on_delete=models.CASCADE, related_name='variantes')
    libelle = models.CharField(max_length=60)
    duree_minutes = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    prix_ttc = positif()
    active = models.BooleanField(default=True)
    archivee = models.BooleanField(default=False)
    import_origine = models.ForeignKey('Import', on_delete=models.SET_NULL, null=True, blank=True,
                                       related_name='variantes_creees')

    class Meta:
        ordering = ['prix_ttc', 'id']

    def __str__(self):
        return f'{self.prestation.nom} — {self.libelle}'


class HistoriquePrix(models.Model):
    """Journal des prix : une ligne par changement de prix ou de TVA. Jamais modifié."""

    prestation = models.ForeignKey(Prestation, on_delete=models.CASCADE, related_name='historique_prix')
    variante = models.ForeignKey(VariantePrestation, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='historique_prix')
    prix_ttc = positif()
    taux_tva = models.CharField(max_length=4, choices=TAUX_TVA)
    date_effet = models.DateTimeField()
    modifie_par = models.EmailField()
    rdv_futurs_mis_a_jour = models.BooleanField(default=False)

    class Meta:
        ordering = ['-date_effet', '-id']


class CanalVente(Possede):
    """Canal par lequel arrive un RDV (direct, agenda en ligne, plateforme)."""

    TYPES = [('direct', 'Direct'), ('agenda_en_ligne', 'Agenda en ligne'), ('plateforme', 'Plateforme')]
    MODES = [('cliente_paie_la_pro', 'La cliente paie la professionnelle'),
             ('plateforme_reverse', 'La plateforme reverse')]

    nom = models.CharField(max_length=80)
    type = models.CharField(max_length=20, choices=TYPES, default='direct')
    commission_pourcentage = pourcentage(default=0)
    commission_fixe = positif(default=0)
    taux_tva_commission = models.CharField(max_length=4, choices=TAUX_TVA, default='20')
    mode_encaissement = models.CharField(max_length=24, choices=MODES, default='cliente_paie_la_pro')
    delai_versement_jours = models.PositiveIntegerField(default=0)
    regle_reconnaissance = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['id']
        constraints = [models.UniqueConstraint(fields=['owner_email', 'nom'], name='canal_nom_unique')]

    def __str__(self):
        return self.nom


class PrixCanal(models.Model):
    """Prix TTC d'une prestation sur un canal ; vide = prix de la prestation."""

    prestation = models.ForeignKey(Prestation, on_delete=models.CASCADE, related_name='prix_canaux')
    canal = models.ForeignKey(CanalVente, on_delete=models.CASCADE, related_name='prix_prestations')
    prix_ttc = positif(null=True, blank=True)

    class Meta:
        ordering = ['canal_id']
        constraints = [models.UniqueConstraint(fields=['prestation', 'canal'], name='prix_canal_unique')]
