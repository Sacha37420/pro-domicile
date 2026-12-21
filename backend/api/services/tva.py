"""TVA : périodes (calcul, déclaration, paiement), seuil de franchise, ouverture des périodes.

Le calcul part d'« éléments » datés (part de paiement affectée, utilisation ou vente de bon, frais de
prestataire, achat validé), chacun avec sa contribution. Une période figée garde dans son instantané
la contribution de chaque élément : un élément arrivé ou changé après coup (affectation tardive, achat
validé en retard, avance devenue hors champ) n'y est jamais recalculé, la différence s'impute sur la
période non figée suivante, avec mention. L'app ne dépose rien : elle rend les montants à reporter."""
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from ..erreurs import Conflit
from ..models import Achat, Affectation, BonCadeau, Paiement, PeriodeTVA, ProfilPro, SeuilTVA, UtilisationBon
from ..models.base import TAUX_TVA_VALEURS
from . import a_traiter

ZERO = Decimal('0')
CENT = Decimal('0.01')
TAUX_FRAIS = '20'  # frais des prestataires de paiement étrangers : autoliquidés au taux normal
SOURCES_ETRANGERES = ('stripe', 'sumup')
NATURES_HORS_AFFECTATION = ('vente_bon_cadeau', 'utilisation_bon_cadeau', 'pourboire')
NATURES_HORS_CA = ('utilisation_bon_cadeau', 'pourboire')

MSG_FRANCHISE = ('Vous êtes en franchise en base de TVA : pas de déclaration de TVA. Seul le suivi du seuil de '
                 'franchise reste affiché.')
MSG_MODULE_INACTIF = ('Le module TVA est désactivé dans vos réglages : réactivez-le pour suivre vos périodes '
                      '(vos données sont conservées).')


def arrondi(v) -> Decimal:
    return Decimal(v).quantize(CENT, rounding=ROUND_HALF_UP)


# ── Module ───────────────────────────────────────────────────────────────────
def profil_de(owner_email: str):
    return ProfilPro.objects.filter(owner_email=owner_email).first()


def raison_refus(profil) -> str:
    """Message du refus, ou '' si le module TVA est ouvert (règle « Module TVA masqué en franchise »)."""
    if profil is None or profil.regime_fiscal == 'franchise_tva':
        return MSG_FRANCHISE
    if not profil.module_actif('tva'):
        return MSG_MODULE_INACTIF
    return ''


def module_actif(owner_email: str, profil=None) -> bool:
    return not raison_refus(profil if profil is not None else profil_de(owner_email))


def exiger_module(owner_email: str):
    profil = profil_de(owner_email)
    msg = raison_refus(profil)
    if msg:
        raise PermissionDenied(msg)
    return profil


# ── Périodes ─────────────────────────────────────────────────────────────────
def periodicite(profil) -> str:
    """Périodicité du profil ; à défaut, mensuelle au réel normal, annuelle au réel simplifié."""
    return profil.periodicite_declaration or ('annuelle' if profil.regime_fiscal == 'reel_simplifie' else 'mensuelle')


def formulaire(profil) -> str:
    return 'CA12' if periodicite(profil) == 'annuelle' else 'CA3'


def bornes(profil, jour: date) -> tuple[date, date]:
    """Période de déclaration qui contient `jour`, selon la périodicité du profil."""
    p = periodicite(profil)
    if p == 'annuelle':
        return date(jour.year, 1, 1), date(jour.year, 12, 31)
    mois = jour.month if p == 'mensuelle' else 3 * ((jour.month - 1) // 3) + 1
    debut = date(jour.year, mois, 1)
    n = 1 if p == 'mensuelle' else 3
    a, m = divmod(mois - 1 + n, 12)
    return debut, date(jour.year + a, m + 1, 1) - timedelta(days=1)


def chevauche(owner_email: str, debut: date, fin: date, sauf=None) -> bool:
    qs = PeriodeTVA.objects.filter(owner_email=owner_email, debut__lte=fin, fin__gte=debut)
    if sauf is not None:
        qs = qs.exclude(pk=sauf)
    return qs.exists()


def ouvrir_periodes(profil, jour=None) -> list:
    """Crée la période ouverte du jour et, s'il en manque depuis la dernière, celles d'entre-deux."""
    jour = jour or timezone.localdate()
    if not module_actif(profil.owner_email, profil):
        return []
    derniere = PeriodeTVA.objects.filter(owner_email=profil.owner_email).order_by('-fin').first()
    d = derniere.fin + timedelta(days=1) if derniere else bornes(profil, jour)[0]
    crees = []
    for _ in range(400):
        if d > jour:
            break
        fin = bornes(profil, d)[1]
        if not chevauche(profil.owner_email, d, fin):
            crees.append(PeriodeTVA.objects.create(owner_email=profil.owner_email, debut=d, fin=fin,
                                                   formulaire=formulaire(profil)))
        d = fin + timedelta(days=1)
    return crees


# ── Éléments et contributions ────────────────────────────────────────────────
def _ajouter(c: dict, cle: str, v) -> None:
    v = arrondi(v)
    if v:
        c[cle] = c.get(cle, ZERO) + v


def _collectee(c: dict, code: str, ttc) -> None:
    """TTC au taux `code` → base HT et TVA (clés « c:<taux>:base » et « c:<taux>:tva »)."""
    ttc = arrondi(ttc)
    tva = arrondi(ttc - ttc / (1 + Decimal(code) / 100))
    _ajouter(c, f'c:{code}:base', ttc - tva)
    _ajouter(c, f'c:{code}:tva', tva)


def ventiler(rdv, ttc) -> tuple[dict, bool]:
    """Ventile un montant TTC payé pour un RDV par taux, au prorata des lignes (prix TTC figés).
    Un RDV sans ligne chiffrée est compté au taux normal, signalé."""
    par_taux: dict[str, Decimal] = {}
    for ligne in rdv.lignes.all():
        par_taux[ligne.taux_tva] = par_taux.get(ligne.taux_tva, ZERO) + ligne.montant_ttc()
    total = sum(par_taux.values(), ZERO)
    c: dict = {}
    if not total:
        _collectee(c, '20', ttc)
        return c, True
    codes, ttc = sorted(par_taux), arrondi(ttc)
    parts = [arrondi(ttc * par_taux[code] / total) for code in codes[:-1]]
    parts.append(ttc - sum(parts, ZERO))  # le dernier taux prend l'arrondi : la somme reste exacte
    for code, part in zip(codes, parts):
        _collectee(c, code, part)
    return c, False


def _taux_bon(bon) -> str:
    p = bon.prestation_offerte
    return p.taux_tva if p is not None and p.taux_tva in TAUX_TVA_VALEURS else '20'


def _fin_du_jour(jour: date):
    return timezone.make_aware(datetime.combine(jour + timedelta(days=1), time.min))


def elements(owner_email: str, profil, jusqua: date) -> dict:
    """Éléments de TVA datés jusqu'à `jusqua` inclus : {clé: {date, libelle, contribution, note}}."""
    out: dict = {}
    limite = _fin_du_jour(jusqua)

    def poser(cle, jour, libelle, contribution, note=''):
        out[cle] = {'date': jour, 'libelle': libelle, 'contribution': contribution, 'note': note}

    # 1. Parts de paiements affectées et encaissées (règle « TVA collectée depuis les paiements »).
    affs = (Affectation.objects.filter(validee=True, paiement__owner_email=owner_email, paiement__statut='encaisse',
                                       paiement__date_encaissement__lt=limite)
            .exclude(paiement__nature__in=NATURES_HORS_AFFECTATION)
            .select_related('paiement', 'rendez_vous__annulation').prefetch_related('rendez_vous__lignes'))
    for a in affs:
        p, rdv = a.paiement, a.rendez_vous
        jour = timezone.localdate(p.date_encaissement)
        libelle = f'{p.get_nature_display()} du {jour:%d/%m/%Y} (RDV {rdv.code_reference or rdv.pk})'
        annulation = getattr(rdv, 'annulation', None)
        if (p.nature in Paiement.NATURES_AVANCE and annulation is not None and annulation.issue_avance == 'conservee'
                and profil.traitement_tva_avance_conservee == 'hors_champ_tva'):
            poser(f'aff:{a.pk}', jour, libelle, {}, 'Avance conservée hors champ de la TVA (réglage du profil).')
            continue
        c, sans_lignes = ventiler(rdv, a.montant_affecte)
        poser(f'aff:{a.pk}', jour, libelle, c, 'RDV sans ligne : compté au taux normal.' if sans_lignes else '')

    # 2. Bons cadeaux (règle « Bon cadeau : TVA et usage »).
    bons = BonCadeau.objects.filter(owner_email=owner_email).exclude(statut='annule').select_related(
        'prestation_offerte', 'paiement_vente')
    for bon in bons:
        if bon.nature_tva == 'usage_unique':
            pv = bon.paiement_vente
            jour = timezone.localdate(pv.date_encaissement) if pv is not None else bon.vendu_le
            if pv is not None and pv.statut != 'encaisse':
                continue
            if jour <= jusqua:
                c: dict = {}
                _collectee(c, _taux_bon(bon), bon.montant_initial)
                poser(f'bon:{bon.pk}', jour, f'Vente du bon {bon.code} (usage unique : TVA à la vente)', c)
        elif bon.statut == 'expire' and profil.traitement_tva_bon_expire == 'soumise_tva':
            jour = bon.valable_jusqu_au + timedelta(days=1)
            solde = bon.solde()
            if jour <= jusqua and solde > ZERO:
                c = {}
                _collectee(c, _taux_bon(bon), solde)
                poser(f'bonexp:{bon.pk}', jour, f'Bon {bon.code} expiré non utilisé (réglage du profil)', c)
    utils = (UtilisationBon.objects.filter(bon__owner_email=owner_email, bon__nature_tva='usages_multiples',
                                           date__lte=jusqua)
             .select_related('bon', 'rendez_vous').prefetch_related('rendez_vous__lignes'))
    for u in utils:
        c, _ = ventiler(u.rendez_vous, u.montant_utilise)
        poser(f'util:{u.pk}', u.date, f'Utilisation du bon {u.bon.code} (usages multiples : TVA à l’utilisation)', c)

    # 3. Frais des prestataires de paiement étrangers : autoliquidés (collectée et déductible).
    frais = Paiement.objects.filter(owner_email=owner_email, statut='encaisse', source__in=SOURCES_ETRANGERES,
                                    date_encaissement__lt=limite).exclude(frais_prestataire=0)
    for p in frais:
        tva = arrondi(p.frais_prestataire * Decimal(TAUX_FRAIS) / 100)
        c = {}
        _ajouter(c, 'al_base', p.frais_prestataire)
        _ajouter(c, 'al', tva)
        _ajouter(c, 'dbs', tva)
        jour = timezone.localdate(p.date_encaissement)
        poser(f'frais:{p.pk}', jour, f'Frais {p.get_source_display()} du {jour:%d/%m/%Y} (autoliquidation)', c)

    # 4. Achats validés : TVA déductible × part récupérable ; fournisseur étranger : autoliquidation.
    achats = (Achat.objects.filter(owner_email=owner_email, statut='valide', date__lte=jusqua)
              .select_related('fournisseur').prefetch_related('lignes'))
    for achat in achats:
        c = {}
        etranger = achat.etranger()
        for ligne in achat.lignes.all():
            tva = ligne.montant_tva()
            if etranger:
                _ajouter(c, 'al_base', ligne.montant_ht())
                _ajouter(c, 'al', tva)
            _ajouter(c, 'dbs', tva * ligne.tva_recuperable_pct / 100)
        nom = achat.fournisseur.nom if achat.fournisseur else 'fournisseur'
        poser(f'achat:{achat.pk}', achat.date, f'Achat du {achat.date:%d/%m/%Y} ({nom})', c,
              'Fournisseur hors de France : autoliquidation.' if etranger else '')
    return out


def _difference(a: dict, b: dict) -> dict:
    return {k: v for k in set(a) | set(b) if (v := a.get(k, ZERO) - b.get(k, ZERO))}


def _lire(contribution: dict) -> dict:
    return {k: Decimal(v) for k, v in contribution.items()}


def _ecrire(contribution: dict) -> dict:
    return {k: str(v) for k, v in contribution.items()}


# ── Calcul d'une période ─────────────────────────────────────────────────────
def cases(formulaire_: str, t: dict) -> list[dict]:
    """Montants à reporter (repères des formulaires ; l'app ne dépose rien). CA3 : numéros des lignes
    du formulaire 3310-CA3 ; CA12 : libellés seulement (voir DECISIONS.md, D18)."""
    def base(code):
        return t.get(f'c:{code}:base', ZERO)

    def taxe(code):
        return t.get(f'c:{code}:tva', ZERO)
    ca3 = formulaire_ == 'CA3'
    lignes = [
        ('A1', 'Ventes, prestations de services (base HT)', sum((base(c) for c in ('20', '10', '5.5')), ZERO)),
        ('A3/B2', 'Achats autoliquidés auprès d’un fournisseur non établi en France (base HT)', t.get('al_base', ZERO)),
        ('E2', 'Autres opérations non imposables (taux 0 %)', base('0')),
        ('08', 'Taux normal 20 % — base HT', base('20') + t.get('al_base', ZERO)),
        ('08', 'Taux normal 20 % — taxe due', taxe('20') + t.get('al', ZERO)),
        ('9B', 'Taux réduit 10 % — base HT', base('10')),
        ('9B', 'Taux réduit 10 % — taxe due', taxe('10')),
        ('09', 'Taux réduit 5,5 % — base HT', base('5.5')),
        ('09', 'Taux réduit 5,5 % — taxe due', taxe('5.5')),
        ('16', 'Total de la TVA brute due', t['brute']),
        ('19', 'TVA déductible sur immobilisations', t.get('dimmo', ZERO)),
        ('20', 'TVA déductible sur autres biens et services', t.get('dbs', ZERO)),
        ('22', 'Report du crédit de la déclaration précédente', t['credit_reporte']),
        ('23', 'Total de la TVA déductible', t['deductible']),
        ('25', 'Crédit de TVA', t['credit']),
        ('28', 'TVA nette due', t['montant_du']),
    ]
    return [{'case': c if ca3 else None, 'libelle': l, 'montant': str(arrondi(m))} for c, l, m in lignes]


def credit_precedent(periode: PeriodeTVA) -> Decimal:
    prec = (PeriodeTVA.objects.filter(owner_email=periode.owner_email, fin__lt=periode.debut)
            .exclude(statut='ouverte').order_by('-fin').first())
    return Decimal((prec.instantane_calcul or {}).get('credit', '0')) if prec else ZERO


def exiger_non_figee(periode: PeriodeTVA) -> None:
    if periode.figee:
        raise Conflit('Cette période est déclarée : elle est figée et ne se recalcule plus. Une correction '
                      's’impute sur la période ouverte suivante.', statut=periode.statut)


@transaction.atomic
def calculer(periode: PeriodeTVA) -> dict:
    """Règles « TVA collectée depuis les paiements », « TVA déductible et autoliquidation », « Avance et
    TVA comptée une fois », « Période déclarée jamais recalculée »."""
    periode = PeriodeTVA.objects.select_for_update().get(pk=periode.pk)
    profil = exiger_module(periode.owner_email)
    exiger_non_figee(periode)
    periodes = list(PeriodeTVA.objects.filter(owner_email=periode.owner_email).order_by('debut'))
    figees = [p for p in periodes if p.figee]

    def contenante(jour):
        return next((p for p in periodes if p.debut <= jour <= p.fin), None)

    def destinataire(jour):
        """Période non figée suivante qui reçoit une correction d'un élément daté dans une période figée."""
        return next((p for p in periodes if not p.figee and p.debut > jour), None)

    deja: dict = {}
    for p in figees:
        for cle, e in (p.instantane_calcul or {}).get('elements', {}).items():
            d = deja.setdefault(cle, {'date': e['date'], 'libelle': e['libelle'], 'contribution': {}})
            d['contribution'] = _somme(d['contribution'], _lire(e['contribution']))

    actuels = elements(periode.owner_email, profil, periode.fin)
    retenus, totaux, corrections = {}, {}, 0
    for cle in set(actuels) | set(deja):
        e = actuels.get(cle)
        jour = e['date'] if e else date.fromisoformat(deja[cle]['date'])
        avant = deja.get(cle, {}).get('contribution', {})
        maintenant = e['contribution'] if e else {}
        if periode.debut <= jour <= periode.fin:
            correction = False
        elif jour < periode.debut:
            p = contenante(jour)
            if p is None or not p.figee or destinataire(jour) is None or destinataire(jour).pk != periode.pk:
                continue
            correction = True
        else:
            continue
        diff = _difference(maintenant, avant)
        if not diff and correction:
            continue
        if correction:
            corrections += 1
        retenus[cle] = {'date': jour.isoformat(), 'libelle': (e or deja[cle])['libelle'],
                        'contribution': _ecrire(diff), 'correction': correction,
                        'note': ('Correction d’une période déclarée. ' if correction else '') + (e['note'] if e else
                                                                                               'Élément retiré depuis.')}
        totaux = _somme(totaux, diff)

    credit_reporte = credit_precedent(periode)
    brute = sum((v for k, v in totaux.items() if k.startswith('c:') and k.endswith(':tva')), ZERO) + totaux.get('al', ZERO)
    deductible = totaux.get('dbs', ZERO) + totaux.get('dimmo', ZERO) + credit_reporte
    net = brute - deductible
    t = {**totaux, 'brute': brute, 'deductible': deductible, 'credit_reporte': credit_reporte,
         'montant_du': max(ZERO, net), 'credit': max(ZERO, -net)}
    par_taux = {code: {'base': str(arrondi(totaux.get(f'c:{code}:base', ZERO))),
                       'tva': str(arrondi(totaux.get(f'c:{code}:tva', ZERO)))}
                for code in TAUX_TVA_VALEURS if totaux.get(f'c:{code}:base') or totaux.get(f'c:{code}:tva')}
    instantane = {
        'calcule_le': timezone.now().isoformat(), 'formulaire': periode.formulaire,
        'elements': dict(sorted(retenus.items(), key=lambda kv: (kv[1]['date'], kv[0]))),
        'cases': cases(periode.formulaire, t), 'credit': str(arrondi(t['credit'])),
        'tva_brute': str(arrondi(brute)), 'tva_deductible_totale': str(arrondi(deductible)),
        'corrections': corrections,
        'mention': (f'{corrections} correction(s) de périodes déjà déclarées imputée(s) sur cette période.'
                    if corrections else ''),
        'avertissement': 'Montants à reporter sur votre déclaration : l’app ne dépose rien auprès de l’administration.',
    }
    periode.tva_collectee_par_taux = par_taux
    periode.tva_deductible_biens_services = arrondi(totaux.get('dbs', ZERO))
    periode.tva_deductible_immobilisations = arrondi(totaux.get('dimmo', ZERO))
    periode.tva_autoliquidee = arrondi(totaux.get('al', ZERO))
    periode.credit_reporte = arrondi(credit_reporte)
    periode.montant_du = arrondi(t['montant_du'])
    periode.instantane_calcul = instantane
    periode.statut = 'calculee'
    periode.save()
    return {'cases': instantane['cases'], 'instantane': instantane, 'montant_du': periode.montant_du}


def _somme(a: dict, b: dict) -> dict:
    return {k: v for k in set(a) | set(b) if (v := a.get(k, ZERO) + b.get(k, ZERO))}


@transaction.atomic
def declarer(periode: PeriodeTVA) -> PeriodeTVA:
    periode = PeriodeTVA.objects.select_for_update().get(pk=periode.pk)
    exiger_module(periode.owner_email)
    if periode.statut != 'calculee':
        raise Conflit('Seule une période calculée se déclare : calculez-la d’abord.' if periode.statut == 'ouverte'
                      else 'Cette période est déjà déclarée.', statut=periode.statut)
    periode.statut, periode.declaree_le = 'declaree', timezone.now()
    periode.save(update_fields=['statut', 'declaree_le'])
    return periode


@transaction.atomic
def payer(periode: PeriodeTVA, payee_le=None) -> PeriodeTVA:
    periode = PeriodeTVA.objects.select_for_update().get(pk=periode.pk)
    exiger_module(periode.owner_email)
    if periode.statut != 'declaree':
        raise Conflit('Seule une période déclarée se marque payée.', statut=periode.statut)
    if payee_le is not None and payee_le < periode.debut:
        raise ValidationError({'payee_le': 'La date de paiement précède le début de la période.'})
    periode.statut, periode.payee_le = 'payee', payee_le or timezone.localdate()
    periode.save(update_fields=['statut', 'payee_le'])
    return periode


# ── Seuil de franchise ───────────────────────────────────────────────────────
def ca_annee(owner_email: str, annee: int) -> Decimal:
    """CA encaissé de l'année : paiements encaissés, hors utilisations de bons et pourboires.

    Un paiement remboursé (statut `rembourse`) reste compté : son remboursement est un paiement de
    signe inverse, lui aussi compté, qui vient en déduction (sinon le remboursement serait déduit
    deux fois et le CA deviendrait négatif)."""
    debut = timezone.make_aware(datetime(annee, 1, 1))
    fin = timezone.make_aware(datetime(annee + 1, 1, 1))
    qs = Paiement.objects.filter(owner_email=owner_email, statut__in=('encaisse', 'rembourse'), date_encaissement__gte=debut,
                                 date_encaissement__lt=fin).exclude(nature__in=NATURES_HORS_CA)
    return arrondi(sum((p.montant_brut for p in qs.only('montant_brut')), ZERO))


def seuil_franchise(owner_email: str, annee=None) -> dict:
    """Règle « Seuils de franchise jamais codés en dur » : seuil lu dans SeuilTVA de l'année."""
    annee = annee or timezone.localdate().year
    profil = profil_de(owner_email)
    nature = profil.nature_activite_tva if profil else 'prestations_services'
    pct_alerte = profil.alerte_seuil_franchise_pct if profil else Decimal('90')
    s = SeuilTVA.objects.filter(annee=annee, nature_activite=nature).first()
    ca = ca_annee(owner_email, annee)
    r = {'annee': annee, 'nature_activite': nature, 'ca_annee': ca, 'alerte_pct': pct_alerte,
         'franchise': (profil.regime_fiscal if profil else 'franchise_tva') == 'franchise_tva'}
    if s is None:
        return {**r, 'absent': True, 'seuil': None, 'seuil_majore': None, 'source': '', 'pourcentage': None,
                'alerte': True, 'depasse': False,
                'message': f'Seuil de franchise de {annee} absent : un administrateur doit le saisir depuis la source '
                           'officielle.'}
    pct = arrondi(ca * 100 / s.seuil_franchise) if s.seuil_franchise else ZERO
    alerte = pct >= pct_alerte
    depasse = ca > s.seuil_franchise
    if s.seuil_majore is not None and ca > s.seuil_majore:
        msg = (f'CA {annee} au-delà du seuil majoré ({s.seuil_majore} €) : la franchise cesse dès le jour du '
               'dépassement. Voyez votre comptable.')
    elif depasse:
        msg = (f'CA {annee} au-delà du seuil de franchise ({s.seuil_franchise} €) : la franchise cessera au '
               '1er janvier prochain. Voyez votre comptable.')
    elif alerte:
        msg = f'CA {annee} à {pct} % du seuil de franchise ({s.seuil_franchise} €).'
    else:
        msg = ''
    return {**r, 'absent': False, 'seuil': s.seuil_franchise, 'seuil_majore': s.seuil_majore, 'source': s.source,
            'pourcentage': pct, 'alerte': alerte, 'depasse': depasse, 'message': msg}


# ── À traiter ────────────────────────────────────────────────────────────────
@a_traiter.fournisseur
def tva_a_traiter(owner_email, profil):
    if profil is None:
        return []
    out = []
    if profil.regime_fiscal == 'franchise_tva':
        s = seuil_franchise(owner_email)
        if s['alerte']:
            out.append({'type': 'seuil_franchise', 'gravite': 'urgent' if s['absent'] or s['depasse'] else 'attention',
                        'texte': s['message'], 'lien': '/tva'})
        return out
    if not module_actif(owner_email, profil):
        return out
    jour = timezone.localdate()
    for p in PeriodeTVA.objects.filter(owner_email=owner_email, fin__lt=jour, statut__in=('ouverte', 'calculee')):
        action = 'à calculer' if p.statut == 'ouverte' else 'à déclarer'
        out.append({'type': 'periode_tva', 'gravite': 'attention',
                    'texte': f'TVA du {p.debut:%d/%m/%Y} au {p.fin:%d/%m/%Y} : période échue {action}.', 'lien': '/tva'})
    return out
