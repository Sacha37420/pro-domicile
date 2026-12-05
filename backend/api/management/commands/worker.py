"""Worker des tâches de fond (DECISIONS.md, D2) : lancé dans le conteneur backend."""
import logging
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from api import taches

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Exécute les tâches de fond en attente et lance les tâches planifiées.'

    def add_arguments(self, parser):
        parser.add_argument('--une-fois', action='store_true', help='Un seul passage, puis sortie.')
        parser.add_argument('--pause', type=float, default=3.0)

    def handle(self, *args, **opts):
        taches.charger()
        while True:
            close_old_connections()
            try:
                taches.planifier()
                taches.executer_en_attente(limite=50)
            except Exception as exc:  # noqa: BLE001 — le worker ne meurt pas sur une erreur passagère
                logger.error('Passage du worker interrompu (%s).', type(exc).__name__)
            if opts['une_fois']:
                return
            time.sleep(opts['pause'])
