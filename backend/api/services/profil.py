"""Profil du professionnel : création, canaux de départ, prestations proposées."""
from decimal import Decimal

from django.db import transaction

from ..models import CanalVente, ModelePrestation, Prestation, ProfilPro
from .prestations import historiser_creation

CANAUX_DE_DEPART = [
    {'nom': 'Direct', 'type': 'direct', 'mode_encaissement': 'cliente_paie_la_pro'},
    {'nom': 'Zen Agenda en ligne', 'type': 'agenda_en_ligne', 'mode_encaissement': 'cliente_paie_la_pro'},
    {'nom': 'Wecasa', 'type': 'plateforme', 'mode_encaissement': 'plateforme_reverse'},
]
DUREE_PAR_DEFAUT = 30  # minutes, quand le modèle n'en donne pas (DECISIONS.md, D8)


def apres_creation_profil(profil: ProfilPro) -> None:
    """Effets de la création d'un profil (règle « Canaux créés au démarrage », puis les risques
    modèles au lot des risques). Idempotent : rien n'est recréé ni écrasé."""
    for canal in CANAUX_DE_DEPART:
        CanalVente.objects.get_or_create(
            owner_email=profil.owner_email, nom=canal['nom'],
            defaults={'type': canal['type'], 'mode_encaissement': canal['mode_encaissement'],
                      'commission_pourcentage': Decimal('0'), 'commission_fixe': Decimal('0')})
    from . import crochets
    for crochet in crochets.APRES_CREATION_PROFIL:
        crochet(profil)


def prestations_proposees(profil: ProfilPro) -> list[dict]:
    """Prestations modèles des métiers du profil, à cocher ; n'écrit rien."""
    copiees = set(Prestation.objects.filter(owner_email=profil.owner_email, modele_origine__isnull=False)
                  .values_list('modele_origine_id', flat=True))
    modeles = ModelePrestation.objects.filter(metier__in=profil.metiers()).select_related('metier')
    return [{'id': m.id, 'nom': m.nom, 'metier': m.metier.nom, 'metier_id': m.metier_id,
             'duree_minutes': m.duree_minutes, 'taux_tva': m.taux_tva,
             'prix_indicatif_min': m.prix_indicatif_min, 'prix_indicatif_max': m.prix_indicatif_max,
             'deja_copiee': m.id in copiees} for m in modeles]


@transaction.atomic
def copier_modeles(owner_email: str, user_email: str, ids: list[int]) -> tuple[list[Prestation], list[int]]:
    """Crée une prestation par modèle coché (règle « Prestation copiée depuis un modèle ») : nom,
    durée, taux de TVA et prix indicatif copiés ; la copie est au professionnel. Ne modifie aucune
    prestation existante ; un modèle déjà copié n'est pas recopié (rendu dans `ignores`)."""
    deja = set(Prestation.objects.filter(owner_email=owner_email, modele_origine_id__in=ids)
               .values_list('modele_origine_id', flat=True))
    creees, ignores = [], []
    for m in ModelePrestation.objects.filter(id__in=ids).order_by('id'):
        if m.id in deja:
            ignores.append(m.id)
            continue
        prix = m.prix_indicatif_min if m.prix_indicatif_min is not None else (m.prix_indicatif_max or Decimal('0'))
        p = Prestation.objects.create(owner_email=owner_email, nom=m.nom,
                                      duree_minutes=m.duree_minutes or DUREE_PAR_DEFAUT,
                                      prix_ttc=prix, taux_tva=m.taux_tva, modele_origine=m)
        historiser_creation(p, user_email)
        creees.append(p)
    return creees, ignores
