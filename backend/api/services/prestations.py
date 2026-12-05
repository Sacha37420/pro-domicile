"""Prestations : historique des prix, duplication, archivage."""
from django.db import transaction
from django.utils import timezone

from ..models import HistoriquePrix, Prestation, PrixCanal, VariantePrestation
from . import crochets


def historiser_creation(objet, user_email: str) -> HistoriquePrix:
    """Première ligne d'historique d'une prestation ou d'une variante."""
    if isinstance(objet, VariantePrestation):
        return HistoriquePrix.objects.create(prestation=objet.prestation, variante=objet, prix_ttc=objet.prix_ttc,
                                             taux_tva=objet.prestation.taux_tva, date_effet=timezone.now(),
                                             modifie_par=user_email)
    return HistoriquePrix.objects.create(prestation=objet, prix_ttc=objet.prix_ttc, taux_tva=objet.taux_tva,
                                         date_effet=timezone.now(), modifie_par=user_email)


def historiser_changement(objet, avant: dict, user_email: str, rdv_futurs_suivent: bool) -> HistoriquePrix | None:
    """Règle « Changement de prix historisé » : tout changement de prix TTC ou de taux de TVA crée
    une ligne. Les RDV futurs non clôturés ne suivent que sur demande ; les RDV passés jamais."""
    if isinstance(objet, VariantePrestation):
        taux_apres, prestation, variante = objet.prestation.taux_tva, objet.prestation, objet
    else:
        taux_apres, prestation, variante = objet.taux_tva, objet, None
    if avant['prix_ttc'] == objet.prix_ttc and avant['taux_tva'] == taux_apres:
        return None
    suivis = 0
    if rdv_futurs_suivent:
        for crochet in crochets.RDV_FUTURS_SUIVENT:
            suivis += crochet(objet)
    return HistoriquePrix.objects.create(prestation=prestation, variante=variante, prix_ttc=objet.prix_ttc,
                                         taux_tva=taux_apres, date_effet=timezone.now(), modifie_par=user_email,
                                         rdv_futurs_mis_a_jour=bool(rdv_futurs_suivent))


def utilisations(objet) -> list[str]:
    hooks = crochets.UTILISATIONS_VARIANTE if isinstance(objet, VariantePrestation) else crochets.UTILISATIONS_PRESTATION
    out = []
    for h in hooks:
        out += h(objet)
    return out


@transaction.atomic
def dupliquer(p: Prestation, user_email: str) -> Prestation:
    """Règle « Duplication d'une prestation » : copie nommée « … (copie) » avec ses variantes, sa
    recette (y compris les recettes propres des variantes) et ses prix par canal ; l'historique de
    prix de la copie démarre à la duplication."""
    variantes = list(p.variantes.all())
    prix = list(p.prix_canaux.all())
    recette = list(p.recette.all()) if hasattr(p, 'recette') else []
    copie = Prestation.objects.get(pk=p.pk)
    copie.pk = None
    copie.nom = f'{p.nom} (copie)'[:120]
    copie.save()
    historiser_creation(copie, user_email)
    correspondance = {}
    for v in variantes:
        ancien = v.pk
        v.pk, v.prestation = None, copie
        v.save()
        correspondance[ancien] = v
        historiser_creation(v, user_email)
    for pc in prix:
        PrixCanal.objects.create(prestation=copie, canal=pc.canal, prix_ttc=pc.prix_ttc)
    for ligne in recette:
        ligne.pk, ligne.prestation = None, copie
        if getattr(ligne, 'variante_id', None):
            ligne.variante = correspondance.get(ligne.variante_id)
        ligne.save()
    return copie
