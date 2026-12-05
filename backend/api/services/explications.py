"""Règle « Chaque chiffre est explicable » : décomposition de tout chiffre calculé affiché —
formule, termes (libellé, valeur, source), total. GET /api/explications/{calcul}/{id}/.

Chaque explicateur reçoit (accès, id) et lit l'objet dans les données du professionnel lu ; un
objet d'un autre professionnel est introuvable (404). Les calculs de risque sont réservés au
professionnel (le comptable reçoit 404, comme pour les risques eux-mêmes)."""
from datetime import date, timedelta
from decimal import Decimal

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import NotFound

from ..models import Article, BonCadeau, PeriodeTVA, Prestation, RendezVous, Trajet
from . import rentabilite as rt

ZERO = Decimal('0')
EXPLICATIONS: dict = {}
RESERVES_AU_PROFESSIONNEL = {'cout_risque_trajet', 'risque_mensuel'}


def explicateur(nom: str):
    def deco(fn):
        EXPLICATIONS[nom] = fn
        return fn
    return deco


def terme(libelle, valeur, source='', formule=''):
    v = rt.arrondi(valeur) if isinstance(valeur, (Decimal, int, float)) and not isinstance(valeur, bool) else valeur
    return {'libelle': libelle, 'valeur': v, 'source': source, **({'formule': formule} if formule else {})}


def expliquer(acces, calcul: str, ident: str) -> dict:
    fn = EXPLICATIONS.get(calcul)
    if fn is None or (calcul in RESERVES_AU_PROFESSIONNEL and not acces.est_proprietaire):
        raise NotFound(f'Calcul inconnu. Calculs expliqués : {", ".join(sorted(EXPLICATIONS))}.')
    r = fn(acces, ident)
    return {'calcul': calcul, 'id': ident, **r}


def _pk(ident) -> int:
    try:
        return int(ident)
    except (TypeError, ValueError):
        raise NotFound('Identifiant attendu : un nombre.')


def _rdv(acces, ident):
    return get_object_or_404(RendezVous.objects.select_related('client', 'canal', 'adresse').prefetch_related('lignes'),
                             pk=_pk(ident), owner_email=acces.owner_email)


def _ctx(acces):
    return rt.Contexte(acces.owner_email, avec_risque=acces.est_proprietaire)


# ── RDV ──────────────────────────────────────────────────────────────────────
def _termes_rdv(b, ctx, unite):
    t = [
        terme('Matières (sorties de stock au CUMP + TVA d’achat non récupérable)', b['matiere'], 'Mouvements de stock du RDV'),
        terme(f'Commission du canal ({unite})', b['commission'], 'Canal de vente du RDV'),
        terme('Frais de paiement affectés', b['frais'], 'Affectations validées (frais Stripe, SumUp…)'),
        terme(f'Trajets : coût au km ({b["km"]} km, part du retour comprise)', b['trajet'],
              'Trajets de la tournée × barème ou coût réel du véhicule ; le temps de route n’est pas compté ici'),
    ]
    if ctx.avec_risque:
        t.append(terme('Coût de risque attendu des trajets', b['risque'], 'Risques actifs (rentabilité réelle seulement)'))
    t += [
        terme('Part des charges fixes du mois', b['charges_fixes'], 'Charges fixes',
              f'{rt.arrondi(b["charges_du_mois"])} € × {rt.arrondi(b["minutes"])} min ÷ {rt.arrondi(b["minutes_du_mois"])} min '
              'travaillées dans le mois (RDV + trajets)'),
        terme('Cotisations proportionnelles au CA', b['cotisations'], 'Charges fixes à taux du CA'),
    ]
    return t


@explicateur('cout_de_revient_rdv')
def cout_de_revient_rdv(acces, ident):
    rdv, ctx = _rdv(acces, ident), _ctx(acces)
    b = rt.bilan_rdv(rdv, ctx)
    unite = 'TTC' if ctx.franchise else 'HT'
    return {'total': rt.arrondi(b['cout']), 'formule': 'Matières + commission + frais + trajets'
            + (' + risque' if ctx.avec_risque else '') + ' + part des charges fixes + cotisations à taux',
            'termes': _termes_rdv(b, ctx, unite), 'unite': unite}


@explicateur('marge_rdv')
def marge_rdv(acces, ident):
    rdv, ctx = _rdv(acces, ident), _ctx(acces)
    b = rt.bilan_rdv(rdv, ctx)
    unite = 'TTC' if ctx.franchise else 'HT'
    t = [terme(f'CA {unite} — {l.prestation.nom} × {l.quantite}', ca, 'Lignes du RDV (prix et TVA figés)')
         for l, ca in b['lignes']]
    t += [{**x, 'valeur': -x['valeur']} for x in _termes_rdv(b, ctx, unite)]
    return {'total': rt.arrondi(b['marge']), 'formule': f'CA {unite} − coût de revient du RDV', 'termes': t, 'unite': unite}


@explicateur('reste_a_payer')
def reste_a_payer(acces, ident):
    from .rdv import avance_payee, montant_attendu, paye_hors_avance, reste_a_payer as rap
    rdv = _rdv(acces, ident)
    return {'total': rap(rdv), 'formule': 'max(0, montant attendu TTC − avance payée − autres paiements)',
            'termes': [terme('Montant attendu TTC', montant_attendu(rdv), 'Lignes du RDV'),
                       terme('Avance payée', -avance_payee(rdv), 'Paiements d’avance affectés'),
                       terme('Autres paiements (solde, bons…)', -paye_hors_avance(rdv), 'Affectations et bons utilisés')]}


# ── Trajets ──────────────────────────────────────────────────────────────────
def _trajet(acces, ident):
    return get_object_or_404(Trajet.objects.select_related('vehicule'), pk=_pk(ident), owner_email=acces.owner_email)


@explicateur('cout_trajet')
def cout_trajet(acces, ident):
    from .deplacements import cout_par_km, cout_temps
    t = _trajet(acces, ident)
    profil = rt.profil_de(acces.owner_email)
    par_km = cout_par_km(t.vehicule, t.date.year) if t.vehicule else None
    temps = cout_temps(t.duree_minutes, profil)
    source_km = ('Barème kilométrique fiscal en vigueur' if t.vehicule and t.vehicule.methode_cout == 'bareme_fiscal'
                 else 'Coût réel du véhicule') if t.vehicule else 'Aucun véhicule : seul le temps est compté'
    return {'total': t.cout_certain, 'formule': 'km × coût par km + minutes × coût horaire ÷ 60',
            'termes': [terme(f'{t.km} km × {rt.arrondi(par_km or ZERO)} €/km', t.km * (par_km or ZERO), source_km),
                       terme(f'{t.duree_minutes} min × {profil.cout_horaire_temps if profil and profil.cout_horaire_temps else 0} €/h',
                             temps, 'Valeur de votre heure (Réglages)')]}


@explicateur('cout_risque_trajet')
def cout_risque_trajet(acces, ident):
    from ..models import Risque
    from . import risques as svc
    t = _trajet(acces, ident)
    profil = rt.profil_de(acces.owner_email)
    annuels = svc.trajets_annuels(acces.owner_email)
    termes = []
    for r in Risque.objects.filter(owner_email=acces.owner_email, actif=True):
        if not svc.applicable(r, t):
            continue
        e = svc.exposition(r, t)
        c = svc.cout_incident(r, profil, annuels)
        termes.append(terme(f'{r.libelle} : {r.probabilite} × exposition {e} × coût d’un incident {rt.arrondi(c)} €',
                            r.probabilite * e * c, 'Risque actif (probabilité, montant, immobilisation, assurance)'))
    return {'total': t.cout_risque_attendu, 'formule': 'Σ probabilité × exposition × (montant + jours × CA journalier '
            '+ hausse d’assurance ÷ trajets annuels)', 'termes': termes}


@explicateur('risque_mensuel')
def risque_mensuel(acces, ident):
    from . import risques as svc
    m = rt.lire_mois(ident)
    r = svc.mensuel(acces.owner_email, f'{m:%Y-%m}')
    return {'total': r['total'], 'formule': '1 − Π(1 − p × exposition) sur les trajets du mois',
            'termes': [terme(x['libelle'], x['probabilite'], 'Risque actif') for x in r['par_risque']]}


# ── TVA ──────────────────────────────────────────────────────────────────────
@explicateur('tva_periode')
def tva_periode(acces, ident):
    p = get_object_or_404(PeriodeTVA, pk=_pk(ident), owner_email=acces.owner_email)
    inst = p.instantane_calcul or {}
    termes = []
    for e in (inst.get('elements') or {}).values():
        c = {k: Decimal(v) for k, v in e['contribution'].items()}
        due = sum((v for k, v in c.items() if k.endswith(':tva')), ZERO) + c.get('al', ZERO)
        termes.append(terme(e['libelle'], due - c.get('dbs', ZERO) - c.get('dimmo', ZERO),
                            ('Correction · ' if e.get('correction') else '') + (e.get('note') or 'Calcul de la période')))
    if p.credit_reporte:
        termes.append(terme('Crédit reporté de la période précédente', -p.credit_reporte, 'Période précédente'))
    return {'total': p.montant_du, 'formule': 'max(0, TVA collectée + autoliquidée − déductible − crédit reporté)',
            'termes': termes, 'statut': p.statut}


@explicateur('ca_annuel_vs_seuil')
def ca_annuel_vs_seuil(acces, ident):
    from . import tva
    s = tva.seuil_franchise(acces.owner_email, _pk(ident))
    return {'total': s['pourcentage'], 'formule': 'CA encaissé de l’année ÷ seuil de franchise × 100',
            'termes': [terme('CA encaissé de l’année', s['ca_annee'], 'Paiements encaissés (hors bons utilisés, pourboires)'),
                       terme('Seuil de franchise', s['seuil'] or ZERO, s['source'] or 'Seuil de l’année absent')]}


# ── Prestations et stock ─────────────────────────────────────────────────────
def _prestation(acces, ident):
    return get_object_or_404(Prestation, pk=_pk(ident), owner_email=acces.owner_email)


@explicateur('cout_matiere_prestation')
def cout_matiere_prestation(acces, ident):
    from .stock import cout_de_revient
    d = cout_de_revient(_prestation(acces, ident))['detail']
    return {'total': d['cout_matieres'], 'formule': 'Σ quantité de recette × CUMP HT + TVA d’achat qui reste un coût',
            'termes': [terme(f'{m["nom"]} : {m["quantite"]} {m["unite_usage"]} × {m["cump_ht"]} €', m['cout'],
                             'Recette et CUMP de l’article') for m in d['matieres']]}


@explicateur('cout_de_revient')
def cout_de_revient_prestation(acces, ident):
    from .stock import cout_de_revient
    r = cout_de_revient(_prestation(acces, ident))
    d = r['detail']
    return {'total': r['total'], 'formule': 'Coût matière + part des charges fixes du temps de la prestation',
            'termes': [terme('Coût matière', d['cout_matieres'], 'Recette'),
                       terme(f'Temps : {d["temps"]["minutes"]} min', d['temps']['cout'] or ZERO,
                             'Charges fixes des 12 derniers mois ÷ minutes travaillées')]}


@explicateur('cump_ht')
def cump_ht(acces, ident):
    from .stock import etat_article
    a = get_object_or_404(Article, pk=_pk(ident), owner_email=acces.owner_email)
    q, cump = etat_article(a)
    entrees = a.mouvements.filter(quantite__gt=0).order_by('-date')[:10]
    return {'total': cump, 'formule': 'À chaque entrée : (stock × CUMP + quantité × coût) ÷ (stock + quantité)',
            'termes': [terme(f'{m.get_type_display()} du {timezone.localtime(m.date):%d/%m/%Y} : {m.quantite} × {m.cout_unitaire_ht}',
                             m.cout_unitaire_ht, 'Journal du stock') for m in entrees]}


@explicateur('quantite_en_stock')
def quantite_en_stock(acces, ident):
    a = get_object_or_404(Article, pk=_pk(ident), owner_email=acces.owner_email)
    par_type: dict = {}
    for m in a.mouvements.all():
        par_type[m.get_type_display()] = par_type.get(m.get_type_display(), ZERO) + m.quantite
    return {'total': sum(par_type.values(), ZERO), 'formule': 'Σ des mouvements (signés)',
            'termes': [terme(k, v, 'Journal du stock') for k, v in par_type.items()]}


@explicateur('solde_restant_bon')
def solde_restant_bon(acces, ident):
    b = get_object_or_404(BonCadeau, pk=_pk(ident), owner_email=acces.owner_email)
    return {'total': b.solde(), 'formule': 'Montant initial − utilisations',
            'termes': [terme('Montant initial', b.montant_initial, 'Bon cadeau')]
            + [terme(f'Utilisation du {u.date:%d/%m/%Y}', -u.montant_utilise, 'RDV') for u in b.utilisations.all()]}


# ── Période (id = mois AAAAMM) ───────────────────────────────────────────────
@explicateur('charges_fixes_mensuelles')
def charges_fixes_mensuelles(acces, ident):
    m = rt.lire_mois(ident)
    ctx = _ctx(acces)
    ch = ctx.mois(m)['charges']
    return {'total': ch['total'], 'formule': 'Σ charges actives ramenées au mois (périodicité, amortissement, taux du CA)',
            'termes': [terme(l['libelle'], l['montant'], 'Charge fixe', l['formule']) for l in ch['lignes']]}


def _totaux_mois(acces, ident):
    m = rt.lire_mois(ident)
    au = rt.mois_suivant(m) - timedelta(days=1)
    return rt.rentabilite(acces.owner_email, 'mois', m, au, avec_risque=acces.est_proprietaire)['totaux']


@explicateur('taux_horaire_reel')
def taux_horaire_reel(acces, ident):
    t = _totaux_mois(acces, ident)
    return {'total': t['taux_horaire_reel'], 'formule': 'Marge nette ÷ heures travaillées (RDV + trajets)',
            'termes': [terme('CA', t['ca'], 'RDV clôturés'), terme('Coûts variables', -t['couts_variables'], 'RDV clôturés'),
                       terme('Charges fixes', -t['charges_fixes'], 'Charges fixes du mois'),
                       terme('Cotisations à taux', -t['cotisations'], 'Charges à taux du CA'),
                       terme('Heures (RDV + trajets)', t['heures'], 'Durées des RDV et des trajets')]}


@explicateur('seuil_de_rentabilite')
def seuil_de_rentabilite(acces, ident):
    t = _totaux_mois(acces, ident)
    return {'total': t['seuil_de_rentabilite_mensuel'],
            'formule': 'Charges fixes mensuelles ÷ (taux de marge sur coûts variables − taux des cotisations)',
            'termes': [terme('Charges fixes mensuelles', t['charges_fixes_mensuelles'], 'Charges fixes'),
                       terme('Taux de marge sur coûts variables (%)', t['taux_marge_sur_couts_variables_pct'] or ZERO,
                             '(CA − coûts variables) ÷ CA − cotisations à taux'),
                       terme('Soit, en RDV par mois', t['seuil_en_rdv_par_mois'] or 0, 'Charges ÷ marge moyenne par RDV')]}
