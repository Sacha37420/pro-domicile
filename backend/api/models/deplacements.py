"""Module déplacements : véhicules, barème kilométrique (liste commune), trajets des tournées."""
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from .base import Possede, latitude, longitude, montant, pourcentage

ZERO = Decimal('0')


def decimal_positif(chiffres=12, decimales=4, **kw):
    return models.DecimalField(max_digits=chiffres, decimal_places=decimales, validators=[MinValueValidator(ZERO)], **kw)


class Vehicule(Possede):
    """Véhicule du professionnel. Méthode de coût : barème fiscal OU coût réel, jamais les deux."""

    ENERGIES = [('essence', 'Essence'), ('gazole', 'Gazole'), ('electrique', 'Électrique'), ('hybride', 'Hybride'),
                ('gpl', 'GPL')]
    GENRES = [('voiture_particuliere', 'Voiture particulière'), ('utilitaire', 'Utilitaire'),
              ('deux_roues', 'Deux-roues')]
    METHODES = [('bareme_fiscal', 'Barème fiscal'), ('cout_reel', 'Coût réel')]

    nom = models.CharField(max_length=80)
    energie = models.CharField(max_length=10, choices=ENERGIES)
    genre = models.CharField(max_length=22, choices=GENRES, default='voiture_particuliere')
    puissance_fiscale = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    methode_cout = models.CharField(max_length=14, choices=METHODES, default='bareme_fiscal')
    consommation_100km = decimal_positif(8, 3, null=True, blank=True)
    prix_energie = decimal_positif(8, 4, null=True, blank=True)
    entretien_par_km = decimal_positif(8, 4, null=True, blank=True)
    pneus_par_km = decimal_positif(8, 4, null=True, blank=True)
    assurance_annuelle = decimal_positif(12, 2, null=True, blank=True)
    amortissement_annuel = decimal_positif(12, 2, null=True, blank=True)
    km_annuels_estimes = models.PositiveIntegerField(default=15000, validators=[MinValueValidator(1)])
    part_usage_pro_pct = pourcentage(default=Decimal('100'))
    tva_recuperable_energie_pct = pourcentage(default=Decimal('80'))
    par_defaut = models.BooleanField(default=False)

    class Meta:
        ordering = ['-par_defaut', 'nom']
        constraints = [
            models.CheckConstraint(condition=Q(part_usage_pro_pct__gte=0) & Q(part_usage_pro_pct__lte=100),
                                   name='vehicule_part_pro_0_100'),
            models.CheckConstraint(condition=Q(tva_recuperable_energie_pct__gte=0) & Q(tva_recuperable_energie_pct__lte=100),
                                   name='vehicule_tva_energie_0_100'),
        ]

    def __str__(self):
        return self.nom


class BaremeKm(models.Model):
    """Ligne du barème kilométrique fiscal (liste commune, éditée par un administrateur) :
    coût annuel = a × d + b, d = km annuels. Aucune valeur codée en dur dans l'application."""

    GENRES = [('voiture', 'Voiture'), ('deux_roues_moto', 'Motocyclette'), ('cyclomoteur', 'Cyclomoteur')]

    annee = models.PositiveIntegerField(validators=[MinValueValidator(2000)])
    genre = models.CharField(max_length=16, choices=GENRES, default='voiture')
    puissance_min = models.PositiveIntegerField()
    puissance_max = models.PositiveIntegerField(null=True, blank=True)
    km_min = models.PositiveIntegerField()
    km_max = models.PositiveIntegerField(null=True, blank=True)
    coefficient_a = decimal_positif(8, 4)
    constante_b = models.DecimalField(max_digits=10, decimal_places=2, default=ZERO)
    majoration_electrique_pct = decimal_positif(6, 2, default=ZERO)
    source = models.URLField(max_length=500)
    publie_le = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ['-annee', 'genre', 'puissance_min', 'km_min']
        constraints = [models.UniqueConstraint(fields=['annee', 'genre', 'puissance_min', 'km_min'],
                                               name='bareme_ligne_unique')]

    def __str__(self):
        return f'Barème {self.annee} {self.genre} {self.puissance_min}+ CV {self.km_min}+ km'


class Trajet(Possede):
    """Segment de tournée (domicile → RDV1 → … → domicile), attribué à son RDV d'arrivée ; le retour
    au domicile n'a pas de RDV d'arrivée. Coûts figés par le calcul."""

    METHODES = [('itineraire_api', 'Itinéraire IGN'), ('saisie', 'Saisie')]

    date = models.DateField()
    depart_le = models.DateTimeField()
    origine_latitude = latitude()
    origine_longitude = longitude()
    destination_latitude = latitude()
    destination_longitude = longitude()
    km = models.DecimalField(max_digits=8, decimal_places=2, validators=[MinValueValidator(ZERO)])
    duree_minutes = models.PositiveIntegerField()
    methode = models.CharField(max_length=14, choices=METHODES, default='itineraire_api')
    de_nuit = models.BooleanField(default=False)
    lendemain_de_soiree = models.BooleanField(default=False)
    cout_certain = montant(default=ZERO, validators=[MinValueValidator(ZERO)])
    cout_risque_attendu = montant(default=ZERO, validators=[MinValueValidator(ZERO)])
    rdv_arrivee = models.ForeignKey('RendezVous', on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='trajets')
    vehicule = models.ForeignKey(Vehicule, on_delete=models.SET_NULL, null=True, blank=True, related_name='trajets')
    # Retour au domicile (D16) : sans ce marqueur, un trajet dont le RDV a été supprimé (SET_NULL)
    # se confondrait avec le retour.
    retour = models.BooleanField(default=False)

    class Meta:
        ordering = ['-date', 'depart_le', 'id']
        constraints = [models.CheckConstraint(condition=Q(km__gte=0), name='trajet_km_positif')]

