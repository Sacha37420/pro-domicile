"""Clients, fiches santé et adresses d'intervention."""
from django.db import models

from .base import Possede, latitude, longitude

AVERTISSEMENT_NOTES = ("Ne notez pas ici de données de santé (allergies, contre-indications…) : "
                       "utilisez la fiche santé.")


class Client(Possede):
    """Client du professionnel. Les notes ne contiennent pas de données de santé (FicheSante)."""

    nom = models.CharField(max_length=120)
    prenom = models.CharField(max_length=120, blank=True)
    telephone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    notes = models.TextField(blank=True)
    consentement_rgpd = models.DateTimeField(null=True, blank=True)
    source = models.CharField(max_length=80, blank=True)
    archive = models.BooleanField(default=False)
    import_origine = models.ForeignKey('Import', on_delete=models.SET_NULL, null=True, blank=True,
                                       related_name='clients_crees')

    class Meta:
        ordering = ['nom', 'prenom']

    def __str__(self):
        return f'{self.prenom} {self.nom}'.strip()


class FicheSante(models.Model):
    """Données de santé d'un client (une au plus) : professionnel seul, jamais exportées."""

    client = models.OneToOneField(Client, on_delete=models.CASCADE, related_name='fiche_sante')
    contre_indications = models.TextField(blank=True)
    allergies = models.TextField(blank=True)
    consentement_explicite = models.DateTimeField()
    mis_a_jour_le = models.DateTimeField(null=True, blank=True)


class AdresseClient(models.Model):
    """Adresse d'intervention d'un client ; une seule par défaut."""

    ZONES = [('urbaine', 'Urbaine'), ('periurbaine', 'Périurbaine'), ('rurale', 'Rurale')]

    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name='adresses')
    libelle = models.CharField(max_length=80, blank=True)
    adresse = models.CharField(max_length=255)
    code_postal = models.CharField(max_length=10, blank=True)
    ville = models.CharField(max_length=120, blank=True)
    latitude = latitude(null=True, blank=True)
    longitude = longitude(null=True, blank=True)
    zone = models.CharField(max_length=12, choices=ZONES, blank=True)
    instructions_acces = models.TextField(blank=True)
    par_defaut = models.BooleanField(default=False)
    # Géocodage (tâche geocoder_adresse) : message lisible en cas d'échec, jamais une exception brute.
    geocodage_message = models.CharField(max_length=255, blank=True, editable=False)

    class Meta:
        ordering = ['-par_defaut', 'id']

    def texte_complet(self) -> str:
        return ' '.join(p for p in [self.adresse, self.code_postal, self.ville] if p)
