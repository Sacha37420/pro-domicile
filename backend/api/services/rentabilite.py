"""Charges fixes, rentabilité par axe, taux horaire réel, seuil de rentabilité, simulateur de prix.

Montants « HT » au réel (la TVA récupérable n'est pas un coût) ; en franchise, TTC (le professionnel
garde tout, et toute TVA payée est un coût). La marge est de l'argent : le temps n'y entre pas (il
sert au taux horaire réel). Les coûts de risque comptent dans la rentabilité réelle du professionnel,
jamais dans la TVA ni dans les charges (règle « Risques hors TVA et hors charges ») ; le comptable
ne les voit pas."""
import re
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from ..models import Affectation, ChargeFixe, MouvementStock, Prestation, ProfilPro, RendezVous
from . import crochets

ZERO = Decimal('0')
CENT = Decimal('0.01')
AXES = ('prestation', 'client', 'zone', 'jour_semaine', 'mois')
JOURS = ['Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche']
ZONES = {'urbaine': 'Urbaine', 'periurbaine': 'Périurbaine', 'rurale': 'Rurale', '': 'Zone inconnue'}
MOTS_INTERDITS = re.compile(r'\b(amendes?|pv|proc[eè]s[- ]verbal|contraventions?|fourri[eè]re|franchise de sinistre)\b',
                            re.IGNORECASE)
MSG_RISQUE_PAS_CHARGE = ('Une amende, une fourrière ou un sinistre n’est jamais une charge fixe : déclarez-le comme '
                         'incident dans « Risques » (il compte dans votre rentabilité réelle, jamais dans la TVA ni '
                         'dans les charges déductibles).')
DIVISEURS = {'mensuelle': 1, 'trimestrielle': 3, 'annuelle': 12}


def arrondi(v) -> Decimal:
    return Decimal(v).quantize(CENT, rounding=ROUND_HALF_UP)


def profil_de(owner_email):
    return ProfilPro.objects.filter(owner_email=owner_email).first()


def franchise(profil) -> bool:
    return (profil.regime_fiscal if profil else 'franchise_tva') == 'franchise_tva'


def hors_taxe(ttc, taux, en_franchise: bool) -> Decimal:
    return Decimal(ttc) if en_franchise else Decimal(ttc) / (1 + Decimal(taux) / 100)


# ── Mois ─────────────────────────────────────────────────────────────────────
def mois_de(jour: date) -> date:
    return date(jour.year, jour.month, 1)


def mois_suivant(m: date) -> date:
    return date(m.year + (m.month == 12), m.month % 12 + 1, 1)


def mois_entre(du: date, au: date) -> list[date]:
    out, m = [], mois_de(du)
    while m <= au and len(out) < 240:
        out.append(m)
        m = mois_suivant(m)
    return out


def lire_mois(cle) -> date:
    """« 202611 » ou « 2026-11 » → 1er du mois."""
    s = str(cle).replace('-', '')
    try:
        return date(int(s[:4]), int(s[4:6]), 1)
    except (ValueError, IndexError):
        raise ValidationError({'mois': 'Mois attendu : AAAAMM ou AAAA-MM.'})


def bornes_aware(du: date, au: date):
    tz = timezone.get_current_timezone()
    return (timezone.make_aware(datetime.combine(du, datetime.min.time()), tz),
            timezone.make_aware(datetime.combine(au + timedelta(days=1), datetime.min.time()), tz))


# ── Charges fixes ramenées au mois ───────────────────────────────────────────
def valider_charge(attrs: dict, instance=None) -> dict:
    """Règles de saisie d'une charge fixe (messages lisibles)."""
    def v(champ):
        return attrs.get(champ, getattr(instance, champ, None))
    if MOTS_INTERDITS.search(v('libelle') or ''):
        raise ValidationError({'libelle': MSG_RISQUE_PAS_CHARGE})
    if v('montant') is None and v('taux_ca_pct') is None:
        raise ValidationError({'montant': 'Indiquez un montant (ou, pour des cotisations, un taux du CA).'})
    if v('taux_ca_pct') is not None and v('categorie') != 'cotisations':
        raise ValidationError({'taux_ca_pct': 'Un taux du CA ne vaut que pour des cotisations.'})
    if v('categorie') == 'materiel_amorti' and not v('duree_amortissement_annees'):
        raise ValidationError({'duree_amortissement_annees': 'Indiquez la durée d’amortissement (1 an au moins).'})
    if v('periodicite') == 'ponctuelle' and not v('date_debut') and v('categorie') != 'materiel_amorti':
        raise ValidationError({'date_debut': 'Une charge ponctuelle a besoin de sa date.'})
    return attrs


def montant_mensuel(c: ChargeFixe, mois: date, ca_mois: Decimal, en_franchise: bool) -> tuple[Decimal, str]:
    """Règle « Charges fixes ramenées au mois » : (montant du mois, formule appliquée)."""
    fin = mois_suivant(mois) - timedelta(days=1)
    if not c.active:
        return ZERO, 'inactive'
    if c.date_debut and c.date_debut > fin:
        return ZERO, 'pas encore commencée'
    if c.taux_ca_pct is not None:
        return ca_mois * c.taux_ca_pct / 100, f'{c.taux_ca_pct} % × CA du mois ({arrondi(ca_mois)} €)'
    base = hors_taxe(c.montant or ZERO, c.taux_tva, en_franchise)
    unite = 'TTC' if en_franchise else 'HT'
    if c.categorie == 'materiel_amorti':
        mois_total = 12 * c.duree_amortissement_annees
        if c.date_debut:
            debut = mois_de(c.date_debut)
            ecoules = (mois.year - debut.year) * 12 + mois.month - debut.month
            if ecoules >= mois_total:
                return ZERO, 'amortissement terminé'
        return base / mois_total, f'{arrondi(base)} € {unite} ÷ ({c.duree_amortissement_annees} an(s) × 12)'
    if c.periodicite == 'ponctuelle':
        dans_le_mois = c.date_debut is not None and mois_de(c.date_debut) == mois
        return (base if dans_le_mois else ZERO), (f'{arrondi(base)} € {unite}, ponctuelle' if dans_le_mois else 'autre mois')
    n = DIVISEURS[c.periodicite]
    return base / n, f'{arrondi(base)} € {unite} ÷ {n}' if n > 1 else f'{arrondi(base)} € {unite} par mois'


def charges_du_mois(owner_email: str, mois: date, ca_mois: Decimal, profil=None) -> dict:
    profil = profil if profil is not None else profil_de(owner_email)
    f = franchise(profil)
    lignes, fixes, variables = [], ZERO, ZERO
    for c in ChargeFixe.objects.filter(owner_email=owner_email):
        m, formule = montant_mensuel(c, mois, ca_mois, f)
        if c.taux_ca_pct is not None:
            variables += m
        else:
            fixes += m
        lignes.append({'id': c.pk, 'libelle': c.libelle, 'montant': arrondi(m), 'formule': formule,
                       'proportionnelle_au_ca': c.taux_ca_pct is not None})
    taux_ca = sum((c.taux_ca_pct for c in ChargeFixe.objects.filter(owner_email=owner_email, active=True,
                                                                     taux_ca_pct__isnull=False)), ZERO)
    return {'mois': mois.isoformat()[:7], 'total': arrondi(fixes + variables), 'fixes': arrondi(fixes),
            'proportionnelles': arrondi(variables), 'taux_ca_pct': taux_ca, 'lignes': lignes}


# ── Bilan d'un RDV ───────────────────────────────────────────────────────────
class Contexte:
    """Ce que le calcul d'une période partage : profil, charges et temps de chaque mois."""

    def __init__(self, owner_email: str, avec_risque=True):
        self.owner_email = owner_email
        self.profil = profil_de(owner_email)
        self.franchise = franchise(self.profil)
        self.avec_risque = avec_risque
        self._mois: dict = {}

    def mois(self, m: date) -> dict:
        """CA, minutes (RDV + trajets) et charges du mois, sur ses RDV clôturés."""
        if m not in self._mois:
            rdvs = rdvs_clotures(self.owner_email, m, mois_suivant(m) - timedelta(days=1))
            bruts = [variables_rdv(r, self) for r in rdvs]
            ca = sum((b['ca'] for b in bruts), ZERO)
            minutes = sum((b['minutes'] for b in bruts), ZERO)
            self._mois[m] = {'ca': ca, 'minutes': minutes, 'rdv': len(rdvs),
                             'charges': charges_du_mois(self.owner_email, m, ca, self.profil)}
        return self._mois[m]


def rdvs_clotures(owner_email: str, du: date, au: date):
    debut, fin = bornes_aware(du, au)
    return list(RendezVous.objects.filter(owner_email=owner_email, statut='cloture', debut__gte=debut, debut__lt=fin)
                .select_related('client', 'canal', 'adresse').prefetch_related('lignes__prestation')
                .order_by('debut', 'id'))


def ca_par_ligne(rdv, ctx, prix=None) -> list[tuple]:
    """[(ligne, CA HT de la ligne)] ; `prix` : {prestation_id: nouveau prix TTC} pour le simulateur."""
    out = []
    for ligne in rdv.lignes.all():
        if prix and ligne.prestation_id in prix:
            ttc = max(ZERO, Decimal(prix[ligne.prestation_id]) * ligne.quantite - ligne.remise)
        else:
            ttc = ligne.montant_ttc()
        out.append((ligne, hors_taxe(ttc, ligne.taux_tva, ctx.franchise)))
    return out


def variables_rdv(rdv, ctx, prix=None) -> dict:
    """CA et coûts variables d'un RDV, avec leurs termes (sans les charges fixes)."""
    from .deplacements import cout_temps, deplacement_du_rdv
    from .stock import part_tva_cout
    lignes = ca_par_ligne(rdv, ctx, prix)
    ca = sum((x for _, x in lignes), ZERO)
    # Matières : sorties de stock du RDV au CUMP, plus la TVA d'achat qui reste un coût.
    matiere = ZERO
    for m in MouvementStock.objects.filter(rendez_vous=rdv).select_related('article'):
        if m.type in ('sortie_rdv', 'retour'):
            ht = -m.quantite * m.cout_unitaire_ht
            matiere += ht * (1 + part_tva_cout(m.article, ctx.franchise))
    # Commission du canal (sur le TTC encaissé ; HT au réel).
    commission = ZERO
    if rdv.canal is not None:
        ttc = sum((l.montant_ttc() if not (prix and l.prestation_id in prix) else
                   max(ZERO, Decimal(prix[l.prestation_id]) * l.quantite - l.remise) for l, _ in lignes), ZERO)
        brute = (ttc * rdv.canal.commission_pourcentage / 100 + rdv.canal.commission_fixe) if ttc else ZERO
        commission = hors_taxe(brute, rdv.canal.taux_tva_commission, ctx.franchise)
    affectations = Affectation.objects.filter(rendez_vous=rdv, validee=True)
    if rdv.canal is not None:
        # Les frais d'un versement de plateforme SONT la commission du canal, déjà comptée ci-dessus.
        affectations = affectations.exclude(paiement__nature='versement_plateforme')
    frais = affectations.aggregate(s=Sum('frais_affectes'))['s'] or ZERO
    d = deplacement_du_rdv(rdv)
    trajet = max(ZERO, d['cout_certain'] - cout_temps(int(d['minutes']), ctx.profil))  # le temps n'est pas de l'argent
    risque = d['cout_risque_attendu'] if ctx.avec_risque else ZERO
    duree = Decimal((rdv.fin - rdv.debut).total_seconds()) / 60
    return {'ca': ca, 'lignes': lignes, 'matiere': matiere, 'commission': commission, 'frais': frais,
            'trajet': trajet, 'risque': risque, 'km': d['km'], 'minutes_rdv': duree, 'minutes_trajet': d['minutes'],
            'minutes': duree + d['minutes']}


def bilan_rdv(rdv, ctx, prix=None) -> dict:
    """CA, coût de revient (variables + part des charges fixes au prorata du temps), marge, taux horaire."""
    v = variables_rdv(rdv, ctx, prix)
    m = ctx.mois(mois_de(timezone.localdate(rdv.debut)))
    ch = m['charges']
    part = (v['minutes'] / m['minutes']) if m['minutes'] else ZERO
    charges_fixes = ch['fixes'] * part
    # Cotisations à taux : taux × CA du RDV (exact, même quand le prix est simulé).
    cotisations = v['ca'] * ch['taux_ca_pct'] / 100
    variables = v['matiere'] + v['commission'] + v['frais'] + v['trajet'] + v['risque']
    cout = variables + charges_fixes + cotisations
    marge = v['ca'] - cout
    heures = v['minutes'] / 60
    return {**v, 'variables': variables, 'charges_fixes': charges_fixes, 'cotisations': cotisations,
            'part_charges': part, 'charges_du_mois': ch['fixes'], 'minutes_du_mois': m['minutes'],
            'cout': cout, 'marge': marge, 'taux_horaire': (marge / heures) if heures else None}


# ── Rentabilité par axe ──────────────────────────────────────────────────────
def cle_axe(axe: str, rdv, ligne=None) -> tuple[str, str]:
    if axe == 'prestation':
        return str(ligne.prestation_id), ligne.prestation.nom
    if axe == 'client':
        return str(rdv.client_id), str(rdv.client)
    if axe == 'zone':
        z = (rdv.adresse.zone if rdv.adresse is not None else '') or ''
        return z or 'inconnue', ZONES.get(z, z)
    local = timezone.localtime(rdv.debut)
    if axe == 'jour_semaine':
        return str(local.weekday()), JOURS[local.weekday()]
    return f'{local:%Y-%m}', f'{local:%m/%Y}'


def rentabilite(owner_email: str, axe: str, du: date, au: date, avec_risque=True) -> dict:
    if axe not in AXES:
        raise ValidationError({'axe': f'Axe attendu : {", ".join(AXES)}.'})
    if au < du:
        raise ValidationError({'au': 'La fin précède le début.'})
    ctx = Contexte(owner_email, avec_risque)
    groupes: dict = {}

    def ajouter(cle, libelle, rdv, b, poids):
        g = groupes.setdefault(cle, {'cle': cle, 'libelle': libelle, 'rdv': 0, 'ca': ZERO, 'cout': ZERO, 'minutes': ZERO,
                                     'rdvs': []})
        g['rdv'] += 1
        g['ca'] += b['ca'] * poids if axe != 'prestation' else poids['ca']
        g['cout'] += b['cout'] * (poids if axe != 'prestation' else poids['part'])
        g['minutes'] += b['minutes'] * (poids if axe != 'prestation' else poids['part'])
        if len(g['rdvs']) < 50:
            g['rdvs'].append({'id': rdv.pk, 'code_reference': rdv.code_reference, 'debut': rdv.debut,
                              'ca': arrondi(b['ca']), 'marge': arrondi(b['marge'])})

    bilans = []
    for rdv in rdvs_clotures(owner_email, du, au):
        b = bilan_rdv(rdv, ctx)
        bilans.append(b)
        if axe == 'prestation':
            total = b['ca']
            for ligne, ca_ligne in b['lignes']:
                part = (ca_ligne / total) if total else Decimal(1) / max(1, len(b['lignes']))
                cle, lib = cle_axe(axe, rdv, ligne)
                ajouter(cle, lib, rdv, b, {'ca': ca_ligne, 'part': part})
        else:
            cle, lib = cle_axe(axe, rdv)
            ajouter(cle, lib, rdv, b, Decimal(1))
    lignes = []
    for g in groupes.values():
        marge = g['ca'] - g['cout']
        heures = g['minutes'] / 60
        lignes.append({'cle': g['cle'], 'libelle': g['libelle'], 'rdv': g['rdv'], 'ca': arrondi(g['ca']),
                       'cout': arrondi(g['cout']), 'marge': arrondi(marge),
                       'marge_pct': arrondi(marge * 100 / g['ca']) if g['ca'] else None,
                       'minutes': arrondi(g['minutes']),
                       'taux_horaire_reel': arrondi(marge / heures) if heures else None, 'rdvs': g['rdvs']})
    lignes.sort(key=lambda l: l['cle'] if axe in ('mois', 'jour_semaine') else -l['marge'])
    return {'axe': axe, 'du': du, 'au': au, 'regime': 'franchise_tva' if ctx.franchise else 'reel',
            'montants': 'TTC' if ctx.franchise else 'HT', 'avec_risque': avec_risque,
            'lignes': lignes, 'totaux': totaux(ctx, bilans, du, au)}


def totaux(ctx, bilans, du, au) -> dict:
    """Totaux, taux horaire réel et seuil de rentabilité de la période."""
    mois = mois_entre(du, au)
    ca = sum((b['ca'] for b in bilans), ZERO)
    variables = sum((b['variables'] for b in bilans), ZERO)
    absorbees = sum((b['charges_fixes'] + b['cotisations'] for b in bilans), ZERO)
    charges = sum((ctx.mois(m)['charges']['fixes'] for m in mois), ZERO)
    taux_ca = ctx.mois(mois[-1])['charges']['taux_ca_pct'] if mois else ZERO
    cotisations = ca * taux_ca / 100
    minutes = sum((b['minutes'] for b in bilans), ZERO)
    marge_nette = ca - variables - charges - cotisations
    heures = minutes / 60
    taux_mcv = ((ca - variables) / ca - taux_ca / 100) if ca else None
    cf_mensuelles = charges / len(mois) if mois else ZERO
    seuil = (cf_mensuelles / taux_mcv) if taux_mcv and taux_mcv > 0 else None
    mcv_par_rdv = ((ca - variables - cotisations) / len(bilans)) if bilans else None
    return {
        'rdv': len(bilans), 'ca': arrondi(ca), 'couts_variables': arrondi(variables),
        'charges_fixes': arrondi(charges), 'charges_absorbees': arrondi(absorbees), 'cotisations': arrondi(cotisations),
        'marge_nette': arrondi(marge_nette), 'heures': arrondi(heures),
        'taux_horaire_reel': arrondi(marge_nette / heures) if heures else None,
        'charges_fixes_mensuelles': arrondi(cf_mensuelles),
        'taux_marge_sur_couts_variables_pct': arrondi(taux_mcv * 100) if taux_mcv is not None else None,
        'seuil_de_rentabilite_mensuel': arrondi(seuil) if seuil is not None else None,
        'seuil_en_rdv_par_mois': (int((cf_mensuelles / mcv_par_rdv).to_integral_value(rounding='ROUND_CEILING'))
                                  if mcv_par_rdv and mcv_par_rdv > 0 else None),
    }


# ── Simulateur de prix ───────────────────────────────────────────────────────
def simulation_prix(owner_email: str, prestation: Prestation, nouveau_prix, du: date, au: date,
                    avec_risque=True) -> dict:
    """Marge des RDV clôturés de la période qui contiennent la prestation, au prix actuel et au
    nouveau prix TTC (commission et cotisations à taux suivent le prix). N'écrit rien."""
    nouveau_prix = Decimal(str(nouveau_prix))
    if nouveau_prix < 0:
        raise ValidationError({'nouveau_prix': 'Le prix ne peut être négatif.'})
    ctx = Contexte(owner_email, avec_risque)
    rdvs = [r for r in rdvs_clotures(owner_email, du, au) if any(l.prestation_id == prestation.pk for l in r.lignes.all())]
    actuelle = sum((bilan_rdv(r, ctx)['marge'] for r in rdvs), ZERO)
    simules = [bilan_rdv(r, ctx, {prestation.pk: nouveau_prix}) for r in rdvs]
    simulee = sum((b['marge'] for b in simules), ZERO)
    ca_act = sum((variables_rdv(r, ctx)['ca'] for r in rdvs), ZERO)
    return {'prestation': prestation.pk, 'prix_actuel': prestation.prix_ttc, 'nouveau_prix': nouveau_prix,
            'rdv': len(rdvs), 'du': du, 'au': au, 'ca_actuel': arrondi(ca_act),
            'ca_simule': arrondi(sum((b['ca'] for b in simules), ZERO)),
            'marge_actuelle': arrondi(actuelle), 'marge_simulee': arrondi(simulee),
            'ecart': arrondi(simulee - actuelle),
            'note': 'Sur l’historique de la période, sans rien écrire ; le temps et les charges fixes ne changent pas.'}


# ── COUT_TEMPS (coût de revient d'une prestation, lot stock) ─────────────────
def cout_temps_prestation(prestation, minutes):
    """Part des charges fixes d'une minute de travail (12 derniers mois clôturés) × minutes."""
    au = timezone.localdate()
    du = mois_de(au - timedelta(days=365))
    ctx = Contexte(prestation.owner_email, avec_risque=False)
    mois = mois_entre(du, au)
    charges = sum((ctx.mois(m)['charges']['fixes'] for m in mois), ZERO)
    total_minutes = sum((ctx.mois(m)['minutes'] for m in mois), ZERO)
    if not charges:
        return None
    if not total_minutes:
        return None
    return charges / total_minutes * Decimal(minutes)


crochets.COUT_TEMPS.append(cout_temps_prestation)
