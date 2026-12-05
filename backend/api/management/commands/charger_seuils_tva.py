"""Charge les seuils de franchise en base de TVA officiels (idempotent : ne remplace jamais une ligne
déjà présente). Mêmes données que la migration 0019, jouée au démarrage du conteneur."""
import importlib

from django.apps import apps
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Charge les seuils de franchise en base de TVA officiels (idempotent).'

    def handle(self, *args, **options):
        donnees = importlib.import_module('api.migrations.0019_seuils_tva_officiels')
        crees = donnees.charger(apps)
        self.stdout.write(f'{crees} seuil(s) ajouté(s) ; source : {donnees.SOURCE}')
