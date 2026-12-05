from django.apps import AppConfig


class ApiConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'api'
    verbose_name = 'Pro Domicile API'

    def ready(self):
        import logging

        from .journal import MasquerJetonWebhook
        for nom in ('django.request', 'django.server'):
            logging.getLogger(nom).addFilter(MasquerJetonWebhook())
        from . import taches
        taches.charger()
        # Les services s'inscrivent aux points d'extension (services/crochets.py) à l'import.
        # L'ordre compte : à la clôture, le paiement est rattaché avant que la facture soit émise.
        from .services import rdv  # noqa: F401
        from .services import bons  # noqa: F401 — avant les paiements : le reste à payer tient compte des bons
        from .services import paiements  # noqa: F401
        from .services import factures  # noqa: F401
        from .services import agenda  # noqa: F401
        from .services import stock  # noqa: F401
        from .services import deplacements  # noqa: F401
        from .services import risques  # noqa: F401
        from .services import tva  # noqa: F401
        from .services import rentabilite  # noqa: F401
        from .services import ecriture_agenda  # noqa: F401 — tâche ecrire_agenda (lot 16)
