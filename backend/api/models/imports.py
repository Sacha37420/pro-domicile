"""Imports de prestations, clients ou articles (comportement : lot 6). Les modèles existent dès le
socle parce que les données importées gardent leur `import_origine`."""
from django.db import models

from .base import Possede

OBJETS = [('prestations', 'Prestations'), ('clients', 'Clients'), ('articles', 'Articles')]
SOURCES = [('csv', 'CSV'), ('excel', 'Excel'), ('copier_coller', 'Copier-coller'),
           ('modeles_metier', 'Modèles du métier'), ('historique_agenda', "Historique d'agenda"),
           ('export_plateforme', 'Export de plateforme'), ('vcard', 'vCard'),
           ('export_pro_domicile', 'Export Pro Domicile')]


class Import(Possede):
    STATUTS = [('depose', 'Déposé'), ('analyse', 'En analyse'), ('a_valider', 'À valider'),
               ('applique', 'Appliqué'), ('annule', 'Annulé')]

    objet = models.CharField(max_length=20, choices=OBJETS)
    source = models.CharField(max_length=24, choices=SOURCES)
    fichier = models.CharField(max_length=500, blank=True)  # chemin dans le service storage
    contenu_colle = models.TextField(blank=True)
    correspondance = models.JSONField(default=dict, blank=True)
    apercu = models.JSONField(default=dict, blank=True)
    statut = models.CharField(max_length=12, choices=STATUTS, default='depose')
    rapport = models.JSONField(default=dict, blank=True)
    cree_le = models.DateTimeField()
    applique_le = models.DateTimeField(null=True, blank=True)
    annule_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-cree_le']


class CorrespondanceMemorisee(Possede):
    source = models.CharField(max_length=24, choices=SOURCES)
    objet = models.CharField(max_length=20, choices=OBJETS)
    correspondance = models.JSONField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['owner_email', 'source', 'objet'],
                                               name='une_correspondance_par_source_et_objet')]
