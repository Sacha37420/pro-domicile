"""Emails envoyés au client par le professionnel : son nom affiché, son adresse de réponse, son compte.

L'envoi passe par oauth-hub (`api/lab_mail.py`) ; un échec lève `LabMailError`."""
from email.utils import parseaddr, quote

from django.conf import settings
from django.core.mail import EmailMessage

from .. import lab_mail


def expediteur(profil) -> str | None:
    """« "Raison sociale" <…> », ou None (nom par défaut de l'app) si elle n'est pas renseignée.

    `email.utils.formataddr` encoderait les accents (`=?utf-8?…`) et le client lirait ce code : le nom
    est donc seulement mis entre guillemets, ce qui protège virgules, guillemets et parenthèses."""
    nom = ' '.join((getattr(profil, 'raison_sociale', '') or '').split())
    return f'"{quote(nom)}" <{parseaddr(settings.DEFAULT_FROM_EMAIL)[1]}>' if nom else None


def envoyer_au_client(profil, owner_email: str, destinataire: str, sujet: str, texte: str, request=None) -> None:
    """Part avec le compte de la personne connectée (`request`) ; les réponses vont au professionnel."""
    with lab_mail.au_nom_de(request):
        EmailMessage(sujet, texte, expediteur(profil), [destinataire], reply_to=[owner_email]).send()


def avis(exc: lab_mail.LabMailError) -> dict:
    """Échec d'un envoi dont l'action principale a réussi : `message`, et le lien pour corriger s'il y en a un."""
    corps = exc.as_dict()
    return {'message': corps['detail'], **{k: corps[k] for k in ('manage_url', 'manage_label') if k in corps}}
