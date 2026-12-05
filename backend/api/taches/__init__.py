"""Tâches de fond (DECISIONS.md, D2) : la requête écrit une ligne `TacheFond`, le worker
(`python manage.py worker`) l'exécute hors de la requête. Dans les tests, la file est simulée :
le test appelle `executer_en_attente()` lui-même.

- `one_per` : une seule tâche de ce nom en attente ou en cours pour un même objet ; un second
  lancement est refusé (`TacheDejaEnCours`).
- `every` : tâche planifiée, relancée par le worker quand son dernier lancement date de plus de
  `every` secondes.
- Un échec est enregistré (statut « echouee ») avec un message lisible et fixe — jamais le texte
  d'une exception, qui peut porter une URL ou une clé.
"""
import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Callable

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

MSG_ECHEC = 'La tâche a échoué (erreur interne). Elle sera relancée au prochain passage.'


class TacheDejaEnCours(Exception):
    """Une tâche du même nom tourne déjà pour cet objet (concurrence one_per)."""


class ErreurLisible(Exception):
    """Échec attendu dont le message, fixe et sans donnée sensible, peut être montré."""


@dataclass
class Definition:
    nom: str
    fonction: Callable
    one_per: str | None = None
    every: int | None = None
    session: bool = False  # exige le jeton de l'utilisateur (D3) : jamais prise par le worker


REGISTRE: dict[str, Definition] = {}


def tache(nom: str, one_per: str | None = None, every: int | None = None, session: bool = False):
    def deco(fn):
        REGISTRE[nom] = Definition(nom, fn, one_per, every, session)
        return fn
    return deco


def lancer(nom: str, objet_id: int | None = None, owner_email: str = '', **parametres):
    """Met une tâche en file. Refuse un second lancement concurrent (one_per)."""
    from ..models import TacheFond

    definition = REGISTRE[nom]
    if definition.one_per and objet_id is not None:
        if TacheFond.objects.filter(nom=nom, objet_id=objet_id, statut__in=['en_attente', 'en_cours']).exists():
            raise TacheDejaEnCours(f'La tâche {nom} est déjà en cours pour cet objet.')
    return TacheFond.objects.create(nom=nom, objet_id=objet_id, owner_email=owner_email, parametres=parametres)


def lancer_si_libre(nom: str, objet_id: int | None = None, owner_email: str = '', **parametres):
    """Comme `lancer`, mais sans erreur si la même tâche attend déjà : elle fera le travail."""
    try:
        return lancer(nom, objet_id, owner_email, **parametres)
    except TacheDejaEnCours:
        return None


def executer(t) -> None:
    definition = REGISTRE.get(t.nom)
    t.statut, t.debut = 'en_cours', timezone.now()
    t.save(update_fields=['statut', 'debut'])
    try:
        if definition is None:
            raise ErreurLisible('Tâche inconnue.')
        definition.fonction(t)
    except ErreurLisible as exc:
        t.statut, t.message = 'echouee', str(exc)[:255]
    except Exception as exc:  # noqa: BLE001 — l'échec est enregistré, jamais silencieux
        logger.error('Tâche %s n° %s échouée (%s).', t.nom, t.pk, type(exc).__name__)
        t.statut, t.message = 'echouee', MSG_ECHEC
    else:
        t.statut = 'reussie'
    t.fin = timezone.now()
    t.save(update_fields=['statut', 'message', 'fin'])


def prendre_suivante():
    """Réserve la prochaine tâche en attente (plusieurs workers ne prennent jamais la même)."""
    from ..models import TacheFond

    with transaction.atomic():
        t = (TacheFond.objects.select_for_update(skip_locked=True)
             .filter(statut='en_attente').exclude(nom__in=[d.nom for d in REGISTRE.values() if d.session])
             .order_by('cree_le', 'id').first())
        if t is None:
            return None
        t.statut = 'en_cours'
        t.save(update_fields=['statut'])
    return t


def executer_en_attente(limite: int | None = None) -> int:
    """Exécute les tâches en attente ; rend leur nombre. Utilisé par le worker et par les tests."""
    n = 0
    while limite is None or n < limite:
        t = prendre_suivante()
        if t is None:
            break
        executer(t)
        n += 1
    return n


def planifier(maintenant=None) -> list[str]:
    """Met en file les tâches planifiées dont le dernier lancement est trop ancien."""
    from ..models import TacheFond

    maintenant = maintenant or timezone.now()
    lancees = []
    for d in REGISTRE.values():
        if not d.every:
            continue
        derniere = TacheFond.objects.filter(nom=d.nom, objet_id__isnull=True).order_by('-cree_le').first()
        if derniere is None or derniere.cree_le <= maintenant - timedelta(seconds=d.every):
            TacheFond.objects.create(nom=d.nom)
            lancees.append(d.nom)
    return lancees


def charger():
    """Importe les modules qui déclarent des tâches (appelé au démarrage de l'app)."""
    from . import definitions  # noqa: F401
