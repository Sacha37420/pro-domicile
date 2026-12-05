"""Factures : brouillon depuis un RDV, émission (numéro sans trou, totaux figés, PDF, email), avoir."""
import logging
from decimal import ROUND_HALF_UP, Decimal

from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from .. import storage_client
from ..erreurs import Conflit
from ..models import Facture, ProfilPro, SequenceFacture
from ..models.base import taux
from . import crochets, pdf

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


@transaction.atomic
def emettre(f: Facture, envoyer_email: bool = False) -> dict:
    """brouillon → emise (numéro, totaux figés, PDF) ; → envoyee si l'email part."""
    f = Facture.objects.select_for_update(of=('self',)).select_related('client', 'rendez_vous').get(pk=f.pk)
    profil = exiger_module(f.owner_email)
    message = ''
    if f.statut == 'brouillon':
        if f.rendez_vous_id and f.type == 'facture':
            f.totaux_par_taux, f.total_ttc = totaux_du_rdv(f.rendez_vous)
        f.numero = prochain_numero(f.owner_email, profil.prefixe_facture, f.date.year)
        f.mentions = mentions(profil, f)
        f.statut = 'emise'
        f.save()
        try:
            chemin = f'factures/{f.numero}.pdf'
            f.pdf = storage_client.deposer(f.owner_email, chemin, pdf.document(lignes_pdf(f)), 'application/pdf')
            f.save(update_fields=['pdf'])
        except storage_client.StorageIndisponible as exc:
            # Le numéro reste attribué (pas de trou) ; le PDF pourra être régénéré (DECISIONS.md, D4).
            message = str(exc)
    elif f.statut != 'emise' or not envoyer_email:
        raise Conflit(f'Action impossible : la facture est déjà « {f.get_statut_display().lower()} ». '
                      'Seule une facture émise peut encore être envoyée par email.', statut=f.statut)
    if envoyer_email:
        if not f.client.email:
            raise ValidationError({'envoyer_email': 'Ce client n’a pas d’email.'})
        send_mail(subject=f"{'Avoir' if f.type == 'avoir' else 'Facture'} {f.numero}",
                  message=f'Bonjour,\n\nVotre {"avoir" if f.type == "avoir" else "facture"} n° {f.numero} '
                          f'du {f.date:%d/%m/%Y} : {f.total_ttc} € TTC.\n\n{(f.mentions or {}).get("emetteur", "")}',
                  from_email=None, recipient_list=[f.client.email])
        f.statut = 'envoyee'
        f.save(update_fields=['statut'])
    return {'numero': f.numero, 'statut': f.statut, 'pdf': f.pdf or None, 'message': message}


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
    exiger_module(rdv.owner_email)
    f = creer_depuis_rdv(rdv, rdv.owner_email)
    emettre(f)
    resultat['facture'] = f.pk


crochets.CLOTURE_EFFETS.append(effets_cloture)
