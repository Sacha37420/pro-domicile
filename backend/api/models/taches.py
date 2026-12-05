"""File des tâches de fond (voir DECISIONS.md, D2) : écrite par la requête, lue par le worker."""
from django.db import models


class TacheFond(models.Model):
    STATUTS = [('en_attente', 'En attente'), ('en_cours', 'En cours'), ('reussie', 'Réussie'),
               ('echouee', 'Échouée')]

    nom = models.CharField(max_length=60, db_index=True)
    objet_id = models.BigIntegerField(null=True, blank=True)
    owner_email = models.EmailField(max_length=255, blank=True)
    parametres = models.JSONField(default=dict, blank=True)
    statut = models.CharField(max_length=12, choices=STATUTS, default='en_attente', db_index=True)
    cree_le = models.DateTimeField(auto_now_add=True)
    debut = models.DateTimeField(null=True, blank=True)
    fin = models.DateTimeField(null=True, blank=True)
    # Message lisible et fixe en cas d'échec : jamais une exception brute (URL, clé…).
    message = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['cree_le', 'id']
        indexes = [models.Index(fields=['nom', 'objet_id', 'statut'])]
