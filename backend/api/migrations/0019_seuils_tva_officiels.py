"""Seuils de franchise en base de TVA de l'année, recopiés le 2026-12-05 depuis la fiche officielle
service-public (Entreprendre Service Public / DILA, F21746, « Vérifié le 01 janvier 2026 ») : « Pour
l'année 2026, les seuils de franchise en base de TVA française applicables restent inchangés » ;
le seuil unique de 25 000 € prévu par la loi de finances pour 2025 « a été abandonné ». Voir
DECISIONS.md, D18. Idempotente : une ligne déjà présente (saisie ou corrigée par un administrateur)
n'est jamais remplacée. Rejouée aussi par la commande `charger_seuils_tva`."""
from datetime import date
from decimal import Decimal

from django.db import migrations

SOURCE = 'https://entreprendre.service-public.gouv.fr/vosdroits/F21746'
VERIFIE_LE = date(2026, 1, 1)

# (année, nature d'activité, seuil de franchise (CA N-1), seuil majoré (CA N))
SEUILS = [
    (2026, 'prestations_services', '37500', '41250'),
    (2026, 'ventes', '85000', '93500'),
]


def charger(apps, schema_editor=None):
    SeuilTVA = apps.get_model('api', 'SeuilTVA')
    crees = 0
    for annee, nature, seuil, majore in SEUILS:
        _, cree = SeuilTVA.objects.get_or_create(
            annee=annee, nature_activite=nature,
            defaults={'seuil_franchise': Decimal(seuil), 'seuil_majore': Decimal(majore), 'source': SOURCE,
                      'verifie_le': VERIFIE_LE})
        crees += cree
    return crees


class Migration(migrations.Migration):
    dependencies = [('api', '0018_tva')]
    operations = [migrations.RunPython(charger, migrations.RunPython.noop)]
