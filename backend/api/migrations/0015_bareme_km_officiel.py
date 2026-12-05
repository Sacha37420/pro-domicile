"""Barème kilométrique fiscal officiel le plus récent, recopié le 2026-12-05 depuis le BOFiP
(BOI-BAREME-000001-20230720, version en vigueur, barèmes « revenus 2022 » ; arrêté du 27 mars 2023,
seul arrêté cité par service-public.gouv.fr, page F1989 vérifiée le 15 avril 2026). Voir DECISIONS.md, D16.
Idempotente : une ligne déjà présente (saisie ou corrigée par un administrateur) n'est jamais remplacée."""
from datetime import date
from decimal import Decimal

from django.db import migrations

SOURCE = 'https://bofip.impots.gouv.fr/bofip/2185-PGP.html/identifiant=BOI-BAREME-000001-20230720'
PUBLIE_LE = date(2023, 7, 20)
ANNEE = 2022
MAJORATION_ELECTRIQUE = Decimal('20')  # + 20 % pour les véhicules électriques (CGI, ann. IV, art. 6 B, II)

# (genre, puissance_min, puissance_max, km_min, km_max, a, b)
LIGNES = [
    # Voitures : 3 CV et moins, 4, 5, 6, 7 CV et plus ; d ≤ 5 000 / 5 001 à 20 000 / > 20 000.
    ('voiture', 0, 3, 0, 5000, '0.529', '0'), ('voiture', 0, 3, 5001, 20000, '0.316', '1065'),
    ('voiture', 0, 3, 20001, None, '0.370', '0'),
    ('voiture', 4, 4, 0, 5000, '0.606', '0'), ('voiture', 4, 4, 5001, 20000, '0.340', '1330'),
    ('voiture', 4, 4, 20001, None, '0.407', '0'),
    ('voiture', 5, 5, 0, 5000, '0.636', '0'), ('voiture', 5, 5, 5001, 20000, '0.357', '1395'),
    ('voiture', 5, 5, 20001, None, '0.427', '0'),
    ('voiture', 6, 6, 0, 5000, '0.665', '0'), ('voiture', 6, 6, 5001, 20000, '0.374', '1457'),
    ('voiture', 6, 6, 20001, None, '0.447', '0'),
    ('voiture', 7, None, 0, 5000, '0.697', '0'), ('voiture', 7, None, 5001, 20000, '0.394', '1515'),
    ('voiture', 7, None, 20001, None, '0.470', '0'),
    # Motocyclettes (> 50 cm3) : 1 ou 2 CV, 3 à 5 CV, plus de 5 CV ; d ≤ 3 000 / 3 001 à 6 000 / > 6 000.
    ('deux_roues_moto', 1, 2, 0, 3000, '0.395', '0'), ('deux_roues_moto', 1, 2, 3001, 6000, '0.099', '891'),
    ('deux_roues_moto', 1, 2, 6001, None, '0.248', '0'),
    ('deux_roues_moto', 3, 5, 0, 3000, '0.468', '0'), ('deux_roues_moto', 3, 5, 3001, 6000, '0.082', '1158'),
    ('deux_roues_moto', 3, 5, 6001, None, '0.275', '0'),
    ('deux_roues_moto', 6, None, 0, 3000, '0.606', '0'), ('deux_roues_moto', 6, None, 3001, 6000, '0.079', '1583'),
    ('deux_roues_moto', 6, None, 6001, None, '0.343', '0'),
    # Cyclomoteurs (≤ 50 cm3) : toutes puissances.
    ('cyclomoteur', 0, None, 0, 3000, '0.315', '0'), ('cyclomoteur', 0, None, 3001, 6000, '0.079', '711'),
    ('cyclomoteur', 0, None, 6001, None, '0.198', '0'),
]


def charger(apps, schema_editor):
    BaremeKm = apps.get_model('api', 'BaremeKm')
    for genre, pmin, pmax, kmin, kmax, a, b in LIGNES:
        BaremeKm.objects.get_or_create(
            annee=ANNEE, genre=genre, puissance_min=pmin, km_min=kmin,
            defaults={'puissance_max': pmax, 'km_max': kmax, 'coefficient_a': Decimal(a), 'constante_b': Decimal(b),
                      'majoration_electrique_pct': MAJORATION_ELECTRIQUE, 'source': SOURCE, 'publie_le': PUBLIE_LE})


class Migration(migrations.Migration):
    dependencies = [('api', '0014_deplacements')]
    operations = [migrations.RunPython(charger, migrations.RunPython.noop)]
