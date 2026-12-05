from django.apps import AppConfig


class ApiConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'api'
    verbose_name = 'Pro Domicile API'

    def ready(self):
        from . import taches
        taches.charger()
        # Les services s'inscrivent aux points d'extension (services/crochets.py) à l'import.
        from .services import rdv  # noqa: F401
