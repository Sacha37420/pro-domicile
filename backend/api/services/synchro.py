"""Exécution suivie d'une synchronisation de paiements (Stripe, SumUp) : ExecutionSynchro,
état de la connexion, message lisible (jamais une exception brute)."""
from django.utils import timezone

from ..models import Connexion, ExecutionSynchro

MSG_INTERNE = 'La synchronisation a échoué (erreur interne). Elle sera relancée au prochain passage.'


def adaptateur(connexion: Connexion):
    from . import stripe, sumup
    return {'stripe': stripe, 'sumup': sumup}.get(connexion.type.slug)


def lit_paiements(connexion: Connexion) -> bool:
    return bool((connexion.type.capacites or {}).get('lit_paiements')) and adaptateur(connexion) is not None


def executer(connexion: Connexion, type_: str, lire) -> ExecutionSynchro:
    from .stripe import ErreurStripe
    from .sumup import ErreurSumup
    ex = ExecutionSynchro.objects.create(connexion=connexion, type=type_, debut=timezone.now(), progress=10)
    try:
        n = lire()
    except (ErreurStripe, ErreurSumup) as exc:
        ex.status, ex.message, ex.fin = 'echouee', exc.message[:255], timezone.now()
        ex.save(update_fields=['status', 'message', 'fin'])
        connexion.etat = 'a_reconnecter' if exc.cle == 'cle_refusee' else 'erreur'
        connexion.dernier_message_erreur = exc.message[:255]
        connexion.save(update_fields=['etat', 'dernier_message_erreur'])
        raise
    except Exception:
        ex.status, ex.message, ex.fin = 'echouee', MSG_INTERNE, timezone.now()
        ex.save(update_fields=['status', 'message', 'fin'])
        connexion.etat, connexion.dernier_message_erreur = 'erreur', MSG_INTERNE
        connexion.save(update_fields=['etat', 'dernier_message_erreur'])
        raise
    ex.status, ex.progress, ex.fin, ex.nombre_importes = 'reussie', 100, timezone.now(), n
    ex.message = f'{n} paiement(s) importé(s).'
    ex.save()
    connexion.etat, connexion.dernier_message_erreur, connexion.derniere_synchro = 'connectee', '', timezone.now()
    champs = ['etat', 'dernier_message_erreur', 'derniere_synchro']
    if type_ == 'reprise_historique':
        connexion.historique_importe_le = timezone.now()
        champs.append('historique_importe_le')
    connexion.save(update_fields=champs)
    return ex
