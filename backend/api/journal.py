"""Filtre de journal : l'adresse d'un webhook Stripe porte un jeton secret ; il n'apparaît jamais
dans les journaux (Django écrit le chemin des réponses 4xx dans `django.request`)."""
import logging
import re

_JETON = re.compile(r'(/webhooks/stripe/)[^/\s]+')


def masquer(texte):
    return _JETON.sub(r'\1***', texte) if isinstance(texte, str) else texte


class MasquerJetonWebhook(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = masquer(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(masquer(a) for a in record.args)
        elif isinstance(record.args, dict):
            record.args = {k: masquer(v) for k, v in record.args.items()}
        return True
