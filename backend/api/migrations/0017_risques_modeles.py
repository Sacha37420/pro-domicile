"""Règle « Risques modèles désactivés » pour les profils créés avant le lot des risques : mêmes
risques que services/risques.py (MODELES), désactivés, probabilité et montants à 0. Idempotente."""
from decimal import Decimal

from django.db import migrations

MODELES = [
    ('PV de stationnement', 'stationnement', 'par_rdv_en_zone_urbaine'),
    ('Excès de vitesse', 'vitesse', 'par_100_km'),
    ('Fourrière', 'fourriere', 'par_rdv_en_zone_urbaine'),
    ('Sinistre avec franchise', 'sinistre', 'par_1000_km'),
    ('Conduite après une soirée (amende, suspension de permis, hausse d’assurance)', 'comportement',
     'par_trajet_lendemain_de_soiree'),
]


def creer(apps, schema_editor):
    ProfilPro = apps.get_model('api', 'ProfilPro')
    Risque = apps.get_model('api', 'Risque')
    for owner in ProfilPro.objects.values_list('owner_email', flat=True):
        for libelle, categorie, unite in MODELES:
            Risque.objects.get_or_create(owner_email=owner, libelle=libelle,
                                         defaults={'categorie': categorie, 'unite_exposition': unite,
                                                   'probabilite': Decimal('0'), 'actif': False})


class Migration(migrations.Migration):
    dependencies = [('api', '0016_risques')]
    operations = [migrations.RunPython(creer, migrations.RunPython.noop)]
