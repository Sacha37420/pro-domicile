"""Profil du professionnel et partage avec son comptable."""
from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models

from .base import Possede, latitude, longitude, pourcentage, positif
from .referentiels import Metier


def modules_par_defaut():
    return {'stock': True, 'deplacements': True, 'risques': True, 'tva': True, 'avances': True}


class PartageComptable(Possede):
    """Invitation nominative d'un comptable : lecture seule, hors notes clients, fiches santé
    et réglages de connexion. Porte le rôle d'objet « comptable »."""

    email_comptable = models.EmailField()
    invite_le = models.DateTimeField()
    accepte_le = models.DateTimeField(null=True, blank=True)
    actif = models.BooleanField(default=True)

    class Meta:
        ordering = ['-invite_le']
        constraints = [models.UniqueConstraint(fields=['owner_email', 'email_comptable'],
                                               name='partage_comptable_unique')]

    def save(self, *args, **kwargs):
        self.email_comptable = (self.email_comptable or '').strip().lower()
        super().save(*args, **kwargs)


class ProfilPro(Possede):
    """Réglages du professionnel : une ligne par professionnel."""

    REGIMES = [('franchise_tva', 'Franchise en base de TVA'), ('reel_simplifie', 'Réel simplifié'),
               ('reel_normal', 'Réel normal')]
    EXIGIBILITES = [('encaissements', 'Sur les encaissements'), ('debits', 'Sur les débits')]
    PERIODICITES = [('mensuelle', 'Mensuelle'), ('trimestrielle', 'Trimestrielle'), ('annuelle', 'Annuelle')]
    NATURES_AVANCE = [('arrhes', 'Arrhes'), ('acompte', 'Acompte')]
    MODES_AVANCE = [('montant', 'Montant'), ('pourcentage', 'Pourcentage')]
    AGENDAS = [('app', "L'app"), ('agenda_externe', "L'agenda externe")]
    TRAITEMENTS_TVA = [('soumise_tva', 'Soumise à TVA'), ('hors_champ_tva', 'Hors champ de la TVA')]
    NATURES_BON = [('usage_unique', 'Usage unique'), ('usages_multiples', 'Usages multiples')]
    REPARTITIONS = [('dernier_rdv', 'Au dernier RDV'), ('prorata', 'Au prorata des km aller')]

    raison_sociale = models.CharField(max_length=160, blank=True)
    siret = models.CharField(max_length=14, blank=True,
                             validators=[RegexValidator(r'^[0-9]{14}$', 'Le SIRET compte 14 chiffres.')])
    regime_fiscal = models.CharField(max_length=20, choices=REGIMES, default='franchise_tva')
    exigibilite_tva = models.CharField(max_length=20, choices=EXIGIBILITES, default='encaissements')
    periodicite_declaration = models.CharField(max_length=20, choices=PERIODICITES, blank=True)
    adresse_depart = models.CharField(max_length=255, blank=True)
    latitude_depart = latitude(null=True, blank=True)
    longitude_depart = longitude(null=True, blank=True)
    ca_journalier_moyen = positif(null=True, blank=True)
    cout_horaire_temps = positif(null=True, blank=True)
    modules_actives = models.JSONField(default=modules_par_defaut)
    avance_nature_defaut = models.CharField(max_length=10, choices=NATURES_AVANCE, default='arrhes')
    avance_mode_defaut = models.CharField(max_length=12, choices=MODES_AVANCE, default='montant', blank=True)
    avance_valeur_defaut = positif(null=True, blank=True)
    delai_annulation_heures = models.PositiveIntegerField(default=48)
    conditions_reservation = models.TextField(blank=True)
    agenda_qui_fait_foi = models.CharField(max_length=20, choices=AGENDAS, default='app')
    module_factures_actif = models.BooleanField(default=False)
    etape_assistant = models.PositiveIntegerField(default=0)
    delai_relance_avance_heures = models.PositiveIntegerField(default=48, validators=[MinValueValidator(1)])
    traitement_tva_avance_conservee = models.CharField(max_length=20, choices=TRAITEMENTS_TVA, default='soumise_tva')
    traitement_tva_bon_expire = models.CharField(max_length=20, choices=TRAITEMENTS_TVA, default='soumise_tva')
    bon_cadeau_nature_tva_defaut = models.CharField(max_length=20, choices=NATURES_BON, default='usages_multiples')
    prefixe_facture = models.CharField(max_length=20, blank=True)
    methode_repartition_retour = models.CharField(max_length=12, choices=REPARTITIONS, default='prorata')
    heure_debut_nuit = models.PositiveIntegerField(default=21, validators=[MaxValueValidator(23)])
    heure_fin_nuit = models.PositiveIntegerField(default=6, validators=[MaxValueValidator(23)])
    alerte_seuil_franchise_pct = pourcentage(default=Decimal('90'))
    nature_activite_tva = models.CharField(max_length=20, default='prestations_services',
                                           choices=[('prestations_services', 'Prestations de services'),
                                                    ('ventes', 'Ventes de marchandises')])
    metier_principal = models.ForeignKey(Metier, on_delete=models.PROTECT, null=True, blank=True,
                                         related_name='profils_principaux')
    metiers_secondaires = models.ManyToManyField(Metier, blank=True, related_name='profils_secondaires')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['owner_email'], name='profil_unique_par_professionnel')]

    def metiers(self):
        """Métier principal et métiers secondaires."""
        ids = set(self.metiers_secondaires.values_list('id', flat=True))
        if self.metier_principal_id:
            ids.add(self.metier_principal_id)
        return Metier.objects.filter(id__in=ids)

    def donnees_sante_possibles(self) -> bool:
        return self.metiers().filter(donnees_sante_possibles=True).exists()

    def module_actif(self, nom: str) -> bool:
        if nom == 'factures':
            return self.module_factures_actif
        return bool((self.modules_actives or {}).get(nom, False))
