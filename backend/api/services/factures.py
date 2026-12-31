"""Factures : brouillon depuis un RDV, émission (numéro sans trou, totaux figés, PDF, email), avoir."""
import logging
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from .. import storage_client
from ..erreurs import Conflit
from ..lab_mail import LabMailError
from ..models import Facture, ProfilPro, SequenceFacture
from ..models.base import taux
from . import crochets, emails, pdf

logger = logging.getLogger(__name__)
ZERO = Decimal('0')
MSG_MODULE_INACTIF = ('Le module factures est désactivé dans vos réglages : activez « Émettre des factures » '
                      'pour créer ou émettre une facture.')
MENTION_FRANCHISE = 'TVA non applicable, art. 293 B du CGI'


def arrondi(v: Decimal) -> Decimal:
    return Decimal(v).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def exiger_module(owner_email: str) -> ProfilPro:
    """Règle « Facture émise figée » : tout endpoint de facture est refusé si le module est désactivé."""
    profil = ProfilPro.objects.filter(owner_email=owner_email).first()
    if profil is None or not profil.module_factures_actif:
        raise PermissionDenied(MSG_MODULE_INACTIF)
    return profil


def totaux_du_rdv(rdv) -> tuple[dict, Decimal]:
    """Totaux par taux de TVA depuis les lignes (prix TTC figés) : HT, TVA, TTC."""
    par_taux: dict[str, dict[str, Decimal]] = {}
    for ligne in rdv.lignes.all():
        ttc = ligne.montant_ttc()
        t = par_taux.setdefault(ligne.taux_tva, {'ttc': ZERO})
        t['ttc'] += ttc
    resultat, total = {}, ZERO
    for code, t in par_taux.items():
        ht = arrondi(t['ttc'] / (1 + taux(code)))
        resultat[code] = {'ht': str(ht), 'tva': str(arrondi(t['ttc'] - ht)), 'ttc': str(arrondi(t['ttc']))}
        total += t['ttc']
    return resultat, arrondi(total)


def mentions(profil: ProfilPro, facture: Facture) -> dict:
    from .rdv import avance_payee
    m = {'emetteur': profil.raison_sociale or profil.owner_email, 'siret': profil.siret,
         'regime_fiscal': profil.get_regime_fiscal_display()}
    if profil.regime_fiscal == 'franchise_tva':
        m['tva'] = MENTION_FRANCHISE
    rdv = facture.rendez_vous
    if rdv is not None:
        m['code_reference'] = rdv.code_reference
        payee = avance_payee(rdv)
        if rdv.avance_demandee > ZERO or payee > ZERO:
            # Règle « Nature de l'avance affichée » : sans choix, ce sont des arrhes.
            nature = rdv.nature_avance or 'arrhes'
            m['avance'] = {'nature': nature, 'libelle': 'Arrhes' if nature == 'arrhes' else 'Acompte',
                           'montant_paye': str(payee)}
    if facture.type == 'avoir' and facture.facture_origine_id:
        m['avoir_de'] = facture.facture_origine.numero
    return m


def creer_depuis_rdv(rdv, owner_email: str) -> Facture:
    totaux, total = totaux_du_rdv(rdv)
    return Facture.objects.create(owner_email=owner_email, client=rdv.client, rendez_vous=rdv,
                                  date=timezone.localdate(), totaux_par_taux=totaux, total_ttc=total)


def exiger_brouillon(f: Facture) -> None:
    if f.statut != 'brouillon':
        raise Conflit('Facture émise : elle ne se modifie plus. Faites un avoir pour la corriger.', proposition='avoir')


def prochain_numero(owner_email: str, prefixe: str, annee: int) -> str:
    """Séquence continue sans trou : verrou de ligne sur le compteur, dans la transaction d'émission."""
    seq, _ = SequenceFacture.objects.select_for_update().get_or_create(owner_email=owner_email, annee=annee)
    seq.dernier += 1
    seq.save(update_fields=['dernier'])
    return f'{prefixe}{annee}-{seq.dernier:05d}'


def lignes_pdf(f: Facture) -> list[tuple[str, int, bool]]:
    m = f.mentions or {}
    titre = 'AVOIR' if f.type == 'avoir' else 'FACTURE'
    lignes = [(f'{titre} n° {f.numero}', 18, True), (f'Date : {f.date:%d/%m/%Y}', 11, False),
              (f"Émetteur : {m.get('emetteur', '')}", 11, False)]
    if m.get('siret'):
        lignes.append((f"SIRET : {m['siret']}", 11, False))
    lignes.append((f'Client : {f.client}', 11, False))
    if m.get('code_reference'):
        lignes.append((f"Rendez-vous : {m['code_reference']}", 11, False))
    if m.get('avoir_de'):
        lignes.append((f"Avoir de la facture n° {m['avoir_de']}", 11, False))
    lignes.append(('', 8, False))
    if f.rendez_vous_id:
        for ligne in f.rendez_vous.lignes.select_related('prestation', 'variante'):
            nom = ligne.prestation.nom + (f' — {ligne.variante.libelle}' if ligne.variante_id else '')
            lignes.append((f'{ligne.quantite} × {nom} : {ligne.montant_ttc()} € TTC (TVA {ligne.taux_tva} %)', 10, False))
    for code, t in (f.totaux_par_taux or {}).items():
        lignes.append((f"TVA {code} % : HT {t['ht']} € — TVA {t['tva']} € — TTC {t['ttc']} €", 10, False))
    lignes.append((f'Total TTC : {f.total_ttc} €', 13, True))
    if m.get('avance'):
        lignes.append((f"{m['avance']['libelle']} versé(e)s : {m['avance']['montant_paye']} €", 10, False))
    if m.get('tva'):
        lignes.append((m['tva'], 10, False))
    return lignes


def _verrouiller(f: Facture) -> Facture:
    return Facture.objects.select_for_update(of=('self',)).select_related('client', 'rendez_vous').get(pk=f.pk)


def _refuser(f: Facture) -> None:
    raise Conflit(f'Action impossible : la facture est déjà « {f.get_statut_display().lower()} ». '
                  'Seule une facture émise peut encore être envoyée par email.', statut=f.statut)


def _exiger_email(f: Facture) -> None:
    if not f.client.email:
        raise ValidationError({'envoyer_email': 'Ce client n’a pas d’email.'})


def _numeroter(f: Facture, profil: ProfilPro) -> bytes:
    """brouillon → emise, en base seulement : numéro, totaux et mentions figés. Rend le PDF à déposer."""
    if f.rendez_vous_id and f.type == 'facture':
        f.totaux_par_taux, f.total_ttc = totaux_du_rdv(f.rendez_vous)
    f.numero = prochain_numero(f.owner_email, profil.prefixe_facture, f.date.year)
    f.mentions = mentions(profil, f)
    f.statut = 'emise'
    f.save()
    return pdf.document(lignes_pdf(f))


def _deposer_pdf(f: Facture, contenu: bytes) -> str:
    """Dépose le PDF dans storage ; rend la raison d'un échec, ou ''."""
    try:
        f.pdf = storage_client.deposer(f.owner_email, f'factures/{f.numero}.pdf', contenu, 'application/pdf')
    except storage_client.StorageIndisponible as exc:
        # Le numéro reste attribué (pas de trou) ; le PDF pourra être régénéré (DECISIONS.md, D4).
        return str(exc)
    f.save(update_fields=['pdf'])
    return ''


@transaction.atomic
def _envoyer(f: Facture, profil: ProfilPro, request) -> dict:
    """emise → envoyee, seulement si l'email est parti. Le verrou de ligne évite un double envoi."""
    f = _verrouiller(f)
    if f.statut != 'emise':
        _refuser(f)
    _exiger_email(f)
    avoir_ = f.type == 'avoir'
    try:
        emails.envoyer_au_client(
            profil, f.owner_email, f.client.email, f"{'Avoir' if avoir_ else 'Facture'} {f.numero}",
            f'Bonjour,\n\nVotre {"avoir" if avoir_ else "facture"} n° {f.numero} '
            f'du {f.date:%d/%m/%Y} : {f.total_ttc} € TTC.\n\n{(f.mentions or {}).get("emetteur", "")}', request)
    except LabMailError as exc:
        return emails.avis(exc)
    f.statut = 'envoyee'
    f.save(update_fields=['statut'])
    return {}


def emettre(f: Facture, envoyer_email: bool = False, request=None) -> dict:
    """brouillon → emise (numéro, totaux figés, PDF) ; → envoyee si l'email part.

    Trois temps, chacun validé en base avant le suivant (DECISIONS.md, D27) : le numéro, le PDF
    (storage), l'email. Un échec du PDF ou de l'email n'annule rien : la raison est dans `message`."""
    with transaction.atomic():
        f = _verrouiller(f)
        profil = exiger_module(f.owner_email)
        nouvelle = f.statut == 'brouillon'
        if not nouvelle and not (envoyer_email and f.statut == 'emise'):
            _refuser(f)
        if envoyer_email:
            _exiger_email(f)
        if nouvelle:
            contenu = _numeroter(f, profil)
    messages = [_deposer_pdf(f, contenu)] if nouvelle else []
    avis = _envoyer(f, profil, request) if envoyer_email else {}
    messages.append(avis.pop('message', ''))
    f.refresh_from_db(fields=['statut', 'pdf'])
    return {'numero': f.numero, 'statut': f.statut, 'pdf': f.pdf or None,
            'message': ' '.join(m for m in messages if m), **avis}


@transaction.atomic
def avoir(f: Facture) -> Facture:
    exiger_module(f.owner_email)
    if f.statut == 'brouillon':
        raise Conflit('Une facture brouillon se modifie directement : l’avoir ne concerne qu’une facture émise.')
    if f.type == 'avoir':
        raise Conflit('On ne fait pas l’avoir d’un avoir.')
    totaux = {code: {k: str(-Decimal(v)) for k, v in t.items()} for code, t in (f.totaux_par_taux or {}).items()}
    return Facture.objects.create(owner_email=f.owner_email, type='avoir', client=f.client, rendez_vous=f.rendez_vous,
                                  facture_origine=f, date=timezone.localdate(), totaux_par_taux=totaux,
                                  total_ttc=-f.total_ttc)


def effets_cloture(rdv, corps: dict, resultat: dict, acces) -> None:
    """Facture à la clôture si demandée et si le module est actif."""
    if not corps.get('facturer'):
        return
    profil = exiger_module(rdv.owner_email)
    f = creer_depuis_rdv(rdv, rdv.owner_email)
    contenu = _numeroter(f, profil)
    resultat['facture'] = f.pk
    # Le PDF ne part dans storage qu'une fois la clôture validée : un effet suivant (stock…) peut
    # encore tout annuler, et le numéro resservirait alors pour une autre facture.
    transaction.on_commit(lambda: _deposer_pdf(f, contenu), robust=True)


crochets.CLOTURE_EFFETS.append(effets_cloture)
