"""Tests backend — lancés par le lab avant chaque mise en service (`python manage.py test`).

Chaque classe est importée ici pour répondre aux noms de la feuille de route
(`python manage.py test api.tests.<Classe>`)."""
from .test_gabarit import *  # noqa: F401,F403
from .test_modeles_socle import *  # noqa: F401,F403
from .test_acces_socle import *  # noqa: F401,F403
from .test_api_socle import *  # noqa: F401,F403
from .test_regles_socle import *  # noqa: F401,F403
from .test_infra import *  # noqa: F401,F403
from .test_modeles_rdv import *  # noqa: F401,F403
from .test_acces_rdv import *  # noqa: F401,F403
from .test_etats_rdv import *  # noqa: F401,F403
from .test_api_rdv import *  # noqa: F401,F403
from .test_regles_rdv import *  # noqa: F401,F403
from .test_modeles_paiements import *  # noqa: F401,F403
from .test_acces_paiements import *  # noqa: F401,F403
from .test_api_paiements import *  # noqa: F401,F403
from .test_regles_paiements import *  # noqa: F401,F403
from .test_imports import *  # noqa: F401,F403
from .test_agenda import *  # noqa: F401,F403
from .test_bons_stripe import *  # noqa: F401,F403
from .test_stock import *  # noqa: F401,F403
from .test_deplacements import *  # noqa: F401,F403
from .test_risques import *  # noqa: F401,F403
from .test_tva import *  # noqa: F401,F403
from .test_rentabilite import *  # noqa: F401,F403
from .test_liens_paiement import *  # noqa: F401,F403
from .test_rapprochement_code import *  # noqa: F401,F403
from .test_ecriture_agenda import *  # noqa: F401,F403
from .test_aide import *  # noqa: F401,F403
from .test_lab_ai_identite import *  # noqa: F401,F403
from .test_lab_ai import *  # noqa: F401,F403
from .test_enregistrer_ia import *  # noqa: F401,F403
from .test_lab_mail import *  # noqa: F401,F403
from .test_emails import *  # noqa: F401,F403
from .test_nettoyage import *  # noqa: F401,F403
from .test_sites import *  # noqa: F401,F403
from .test_publication import *  # noqa: F401,F403
from .test_assistant import *  # noqa: F401,F403
from .test_acceptation import TestsDAcceptationExigesRuleTests  # noqa: F401
