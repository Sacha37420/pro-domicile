"""Relevé de versements d'une plateforme (Wecasa…) : un Paiement « versement de plateforme » par
versement, sans doublon, puis répartition sur les RDV du canal (suggestions)."""
import hashlib
import re
from datetime import datetime, time
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from ..models import CanalVente, Paiement
from . import paiements as svc_paiements
from .imports import ErreurLecture, _decoder, lire_excel, lire_prix, lire_texte_tabulaire, normaliser

# Colonne → synonymes (en-têtes normalisés : sans accents, minuscules).
COLONNES = {
    'date': ('date', 'date versement', 'date du versement', 'date de versement', 'date paiement', 'jour'),
    'brut': ('montant brut', 'brut', 'montant', 'total', 'montant ttc', 'chiffre d affaires', 'ca'),
    'commission': ('commission', 'frais', 'commission plateforme', 'frais de service'),
    'net': ('net', 'montant net', 'verse', 'montant verse', 'virement', 'montant vire'),
    'reference': ('reference', 'ref', 'id', 'identifiant', 'numero', 'n versement', 'numero de versement'),
    'periode_debut': ('debut', 'periode debut', 'debut de periode', 'du'),
    'periode_fin': ('fin', 'periode fin', 'fin de periode', 'au'),
}


def _date(v: str):
    v = (v or '').strip()
    for fmt in ('%d/%m/%Y', '%d/%m/%y', '%Y-%m-%d', '%d-%m-%Y', '%d.%m.%Y'):
        try:
            return datetime.strptime(v[:10], fmt).date()
        except ValueError:
            continue
    return None


def lire_releve(octets: bytes, nom: str) -> list[dict]:
    try:
        if nom.lower().endswith('.xlsx'):
            entetes, lignes = lire_excel(octets)
        else:
            entetes, lignes = lire_texte_tabulaire(_decoder(octets))
    except ErreurLecture as exc:
        raise ValidationError({'fichier': str(exc)}) from None
    index = {}
    for i, e in enumerate(entetes):
        cle = re.sub(r'[^a-z0-9]+', ' ', normaliser(e)).strip()
        for champ, synonymes in COLONNES.items():
            if champ not in index and cle in synonymes:
                index[champ] = i
    if 'date' not in index or not ({'brut', 'net'} & set(index)):
        raise ValidationError({'fichier': 'Relevé illisible : colonnes « date » et « montant » (ou « net ») attendues.'})
    sortie = []
    for n, ligne in enumerate(lignes, start=2):
        val = lambda c: ligne[index[c]] if c in index and index[c] < len(ligne) else ''  # noqa: E731
        if not any(str(x).strip() for x in ligne):
            continue
        d = _date(val('date'))
        brut, commission, net = lire_prix(val('brut')), lire_prix(val('commission')) or Decimal('0'), lire_prix(val('net'))
        if brut is None and net is not None:
            brut = net + commission
        if commission == 0 and brut is not None and net is not None:
            commission = brut - net
        if d is None or brut is None or brut <= 0:
            sortie.append({'ligne': n, 'erreur': 'date ou montant illisible'})
            continue
        sortie.append({'ligne': n, 'date': d, 'brut': brut, 'commission': max(commission, Decimal('0')),
                       'reference': str(val('reference')).strip(), 'periode_debut': val('periode_debut'),
                       'periode_fin': val('periode_fin')})
    return sortie


def importer(owner_email: str, canal: CanalVente, octets: bytes, nom: str, chemin: str = '') -> dict:
    importes, ignores, erreurs, nouveaux = 0, 0, [], []
    for v in lire_releve(octets, nom):
        if 'erreur' in v:
            erreurs.append(v)
            continue
        ident = v['reference'] or hashlib.sha256(
            f"{canal.pk}|{v['date']}|{v['brut']}|{v['commission']}".encode()).hexdigest()[:40]
        ident = f'{canal.pk}-{ident}'[:255]
        if Paiement.objects.filter(owner_email=owner_email, source='wecasa_releve', identifiant_externe=ident).exists():
            ignores += 1
            continue
        try:
            with transaction.atomic():
                p = svc_paiements.enregistrer(
                    owner_email, source='wecasa_releve', identifiant_externe=ident, nature='versement_plateforme',
                    moyen='virement', montant_brut=v['brut'], frais_prestataire=v['commission'], canal=canal,
                    date_encaissement=timezone.make_aware(datetime.combine(v['date'], time(12))),
                    libelle=f"Versement {canal.nom}" + (f" {v['reference']}" if v['reference'] else ''),
                    metadonnees_brutes={'releve': chemin, 'periode_debut': str(v['periode_debut'] or ''),
                                        'periode_fin': str(v['periode_fin'] or '')})
        except IntegrityError:
            ignores += 1
            continue
        importes += 1
        nouveaux.append(p.pk)
    from .. import taches
    transaction.on_commit(lambda: [taches.lancer_si_libre('rapprocher', pk, owner_email) for pk in nouveaux])
    return {'importes': importes, 'ignores': ignores, 'erreurs': erreurs, 'paiements': nouveaux}
