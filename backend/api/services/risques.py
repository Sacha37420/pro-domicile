"""Risques des déplacements : coût de risque attendu d'un trajet, risque mensuel, simulateur,
recalibrage après incident, risques modèles, lendemain de soirée. Le module « risques » désactivé :
aucun coût de risque. Ne sert qu'à la rentabilité réelle (jamais TVA ni charges déductibles). D17."""
import calendar
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from ..models import Incident, ProfilPro, Risque, SoireeDeclaree, Trajet
from . import crochets

ZERO = Decimal('0')
UN = Decimal('1')
CENT = Decimal('0.01')
P6 = Decimal('0.000001')
JOURS_MIN_HISTORIQUE = 30


def arrondi(v, pas=CENT) -> Decimal:
    return Decimal(v).quantize(pas, rounding=ROUND_HALF_UP)


def module_actif(owner_email: str, profil=None) -> bool:
    profil = profil if profil is not None else ProfilPro.objects.filter(owner_email=owner_email).first()
    return profil is None or profil.module_actif('risques')


# ── Lendemain de soirée ──────────────────────────────────────────────────────
def midi_suivant(quand):
    """Premier midi strictement après `quand` (heure locale)."""
    local = timezone.localtime(quand)
    jour = local.date() if local.hour < 12 else local.date() + timedelta(days=1)
    return timezone.make_aware(datetime.combine(jour, time(12)), timezone.get_current_timezone())


def lendemain_de_soiree(trajet: Trajet) -> bool:
    """Règle « Trajet de nuit et lendemain de soirée » : le trajet part après la fin d'une soirée
    déclarée et avant le midi qui la suit."""
    veille = trajet.depart_le - timedelta(hours=36)
    for s in SoireeDeclaree.objects.filter(owner_email=trajet.owner_email, fin_le__lte=trajet.depart_le,
                                           fin_le__gte=veille):
        if trajet.depart_le < midi_suivant(s.fin_le):
            return True
    return False


crochets.LENDEMAIN_DE_SOIREE.append(lendemain_de_soiree)


def jours_touches(soiree: SoireeDeclaree) -> set:
    debut = timezone.localdate(soiree.fin_le)
    return {debut, timezone.localdate(midi_suivant(soiree.fin_le))}


def apres_soiree(soiree: SoireeDeclaree) -> int:
    """Pipeline « soirée » : retour de nuit et lendemain marqués, coûts des trajets recalculés."""
    from .deplacements import rechiffrer
    return rechiffrer(soiree.owner_email, jours=jours_touches(soiree))


# ── Conditions et exposition ─────────────────────────────────────────────────
JOURS_SEMAINE = range(7)  # 0 = lundi


def valider_conditions(c) -> dict:
    """{"jours": [0..6], "heures": [début, fin], "zones": ["urbaine"|"periurbaine"|"rurale"]}, tout facultatif."""
    if c in (None, ''):
        return {}
    if not isinstance(c, dict) or set(c) - {'jours', 'heures', 'zones'}:
        raise ValidationError({'conditions': 'Attendu : {"jours": [0-6], "heures": [début, fin], "zones": [...]}.'})
    if 'jours' in c and (not isinstance(c['jours'], list) or not all(isinstance(j, int) and j in JOURS_SEMAINE for j in c['jours'])):
        raise ValidationError({'conditions': 'jours : liste de 0 (lundi) à 6 (dimanche).'})
    if 'heures' in c and (not isinstance(c['heures'], list) or len(c['heures']) != 2
                          or not all(isinstance(h, int) and 0 <= h <= 24 for h in c['heures'])):
        raise ValidationError({'conditions': 'heures : [heure de début, heure de fin], de 0 à 24.'})
    if 'zones' in c and (not isinstance(c['zones'], list) or not all(z in ('urbaine', 'periurbaine', 'rurale') for z in c['zones'])):
        raise ValidationError({'conditions': 'zones : urbaine, periurbaine ou rurale.'})
    return c


def zone(trajet: Trajet) -> str:
    rdv = trajet.rdv_arrivee
    return (rdv.adresse.zone if rdv is not None and rdv.adresse is not None else '') or ''


def applicable(r, trajet: Trajet) -> bool:
    c = r.conditions or {}
    local = timezone.localtime(trajet.depart_le)
    if c.get('jours') and local.weekday() not in c['jours']:
        return False
    if c.get('heures'):
        debut, fin = c['heures']
        if not ((debut <= local.hour < fin) if debut <= fin else (local.hour >= debut or local.hour < fin)):
            return False
    if c.get('zones') and zone(trajet) not in c['zones']:
        return False
    return True


def exposition(r, trajet: Trajet) -> Decimal:
    u = r.unite_exposition
    if u == 'par_trajet':
        return UN
    if u == 'par_100_km':
        return Decimal(trajet.km) / 100
    if u == 'par_1000_km':
        return Decimal(trajet.km) / 1000
    if u == 'par_rdv_en_zone_urbaine':
        return UN if zone(trajet) == 'urbaine' else ZERO
    if u == 'par_trajet_de_nuit':
        return UN if trajet.de_nuit else ZERO
    if u == 'par_trajet_lendemain_de_soiree':
        return UN if trajet.lendemain_de_soiree else ZERO
    return ZERO


def trajets_annuels(owner_email: str, jusqua=None) -> Decimal:
    """Nombre de trajets par an, extrapolé de l'historique (12 derniers mois, 30 jours au moins)."""
    jusqua = jusqua or timezone.localdate()
    qs = Trajet.objects.filter(owner_email=owner_email, date__lte=jusqua, date__gt=jusqua - timedelta(days=365))
    n = qs.count()
    if not n:
        return ZERO
    premier = qs.order_by('date').values_list('date', flat=True).first()
    duree = max((jusqua - premier).days + 1, JOURS_MIN_HISTORIQUE)
    return Decimal(n) * 365 / duree


def cout_incident(r, profil, annuels: Decimal) -> Decimal:
    """Montant moyen + jours d'immobilisation × CA journalier moyen + hausse d'assurance ÷ trajets annuels."""
    ca = (profil.ca_journalier_moyen if profil and profil.ca_journalier_moyen else ZERO)
    assurance = (r.hausse_assurance_annuelle / annuels) if annuels else ZERO
    return r.montant_moyen + r.jours_immobilisation * ca + assurance


def cout_attendu(trajet: Trajet, risques=None, profil=None, annuels=None) -> Decimal:
    """Règle « Coût de risque attendu » : Σ risques actifs applicables de p × exposition × coût d'un incident."""
    owner = trajet.owner_email
    profil = profil if profil is not None else ProfilPro.objects.filter(owner_email=owner).first()
    if not module_actif(owner, profil):
        return ZERO
    risques = risques if risques is not None else list(Risque.objects.filter(owner_email=owner, actif=True))
    if not risques:
        return ZERO
    annuels = annuels if annuels is not None else trajets_annuels(owner)
    return sum((r.probabilite * exposition(r, trajet) * cout_incident(r, profil, annuels)
                for r in risques if applicable(r, trajet)), ZERO)


crochets.COUT_RISQUE.append(cout_attendu)


# ── Risque mensuel et simulateur ─────────────────────────────────────────────
def lire_mois(mois) -> tuple[date, date]:
    try:
        a, m = (int(x) for x in str(mois).split('-'))
        debut = date(a, m, 1)
    except (TypeError, ValueError):
        raise ValidationError({'mois': 'Mois attendu au format AAAA-MM.'})
    return debut, date(a, m, calendar.monthrange(a, m)[1])


def trajets_du_mois(owner_email: str, mois):
    debut, fin = lire_mois(mois)
    return list(Trajet.objects.filter(owner_email=owner_email, date__gte=debut, date__lte=fin)
                .select_related('rdv_arrivee__adresse'))


def bilan(owner_email: str, mois, risques) -> dict:
    """Règle « Risque mensuel » : par risque, P(au moins un incident) = 1 − Π(1 − p × exposition) sur
    les trajets prévus du mois ; au total, 1 − Π(1 − P_risque). Coût attendu du mois en plus."""
    profil = ProfilPro.objects.filter(owner_email=owner_email).first()
    trajets = trajets_du_mois(owner_email, mois)
    annuels = trajets_annuels(owner_email)
    par_risque, reste_total, cout_total = [], UN, ZERO
    for r in risques:
        reste, cout = UN, ZERO
        for t in trajets:
            if not applicable(r, t):
                continue
            p = min(UN, r.probabilite * exposition(r, t))
            reste *= (UN - p)
            cout += p * cout_incident(r, profil, annuels)
        proba = UN - reste
        reste_total *= reste
        cout_total += cout
        par_risque.append({'risque': getattr(r, 'pk', None), 'libelle': r.libelle, 'probabilite': arrondi(proba, P6),
                           'cout_attendu': arrondi(cout)})
    return {'mois': str(mois), 'trajets': len(trajets), 'total': arrondi(UN - reste_total, P6),
            'cout_mensuel': arrondi(cout_total), 'par_risque': par_risque}


def mensuel(owner_email: str, mois) -> dict:
    return bilan(owner_email, mois, list(Risque.objects.filter(owner_email=owner_email, actif=True)))


CHAMPS_SIMULABLES = ('probabilite', 'montant_moyen', 'jours_immobilisation', 'hausse_assurance_annuelle',
                     'unite_exposition', 'conditions', 'libelle')


def simuler(owner_email: str, mois, items) -> dict:
    """Simulateur : mêmes calculs avec des paramètres modifiés, sans rien écrire. `risques` : liste de
    {id?, probabilite, montant_moyen, …} ; un élément avec `id` modifie ce risque (actif ou non), sans
    `id` il décrit un risque hypothétique. Absent : les risques actifs tels quels."""
    lire_mois(mois)
    if items in (None, ''):
        risques = list(Risque.objects.filter(owner_email=owner_email, actif=True))
    else:
        if not isinstance(items, list):
            raise ValidationError({'risques': 'Attendu : une liste de risques ({id?, probabilite, montant_moyen…}).'})
        risques = []
        for item in items:
            if not isinstance(item, dict):
                raise ValidationError({'risques': 'Chaque risque simulé est un objet.'})
            base = (Risque.objects.filter(owner_email=owner_email, pk=item['id']).first() if item.get('id') else
                    Risque(owner_email=owner_email, libelle='Risque simulé', categorie='autre',
                           unite_exposition='par_trajet', probabilite=ZERO))
            if base is None:
                raise ValidationError({'risques': 'Risque introuvable.'})
            for champ in CHAMPS_SIMULABLES:
                if champ in item:
                    setattr(base, champ, item[champ])
            try:
                for champ in ('probabilite', 'montant_moyen', 'jours_immobilisation', 'hausse_assurance_annuelle'):
                    setattr(base, champ, Decimal(str(getattr(base, champ))))
            except Exception:
                raise ValidationError({'risques': 'Valeur numérique invalide.'})
            if not ZERO <= base.probabilite <= UN:
                raise ValidationError({'risques': 'La probabilité est comprise entre 0 et 1.'})
            if base.unite_exposition not in dict(Risque.UNITES):
                raise ValidationError({'risques': 'Unité d’exposition inconnue.'})
            base.conditions = valider_conditions(base.conditions)
            risques.append(base)
    res = bilan(owner_email, mois, risques)
    return {'cout_mensuel': res['cout_mensuel'], 'probabilite_mensuelle': res['total'],
            'par_risque': res['par_risque'], 'trajets': res['trajets']}


# ── Recalibrage ──────────────────────────────────────────────────────────────
def proposition(r: Risque, jusqua=None) -> dict:
    """Règle « Recalibrage d'un risque » : p' = (incidents + a) ÷ (expositions + b), b = expositions
    d'une année (extrapolées de la période observée), a = p déclarée × b. Rien n'est appliqué ici."""
    jusqua = jusqua or timezone.now()
    debut = max(r_debut(r), jusqua - timedelta(days=365))
    trajets = list(Trajet.objects.filter(owner_email=r.owner_email, depart_le__gte=debut, depart_le__lte=jusqua)
                   .select_related('rdv_arrivee__adresse'))
    expositions = sum((exposition(r, t) for t in trajets if applicable(r, t)), ZERO)
    incidents = Incident.objects.filter(risque=r, date__gte=debut, date__lte=jusqua).count()
    jours = max((jusqua - debut).days, JOURS_MIN_HISTORIQUE)
    b = expositions * 365 / jours
    if expositions + b == 0:
        return {'probabilite_actuelle': r.probabilite, 'probabilite_proposee': r.probabilite,
                'expositions': ZERO, 'incidents': incidents}
    a = r.probabilite * b
    p = min(UN, max(ZERO, (Decimal(incidents) + a) / (expositions + b)))
    return {'probabilite_actuelle': r.probabilite, 'probabilite_proposee': arrondi(p, P6),
            'expositions': arrondi(expositions, Decimal('0.001')), 'incidents': incidents}


def r_debut(r: Risque):
    """Début de l'observation : le premier trajet du professionnel (au plus un an avant)."""
    premier = Trajet.objects.filter(owner_email=r.owner_email).order_by('depart_le').values_list('depart_le', flat=True).first()
    return premier or timezone.now()


@transaction.atomic
def recalibrer(r: Risque, probabilite) -> Risque:
    """Applique la probabilité acceptée par l'utilisateur, puis recalcule les coûts des trajets à venir."""
    try:
        p = Decimal(str(probabilite))
    except Exception:
        raise ValidationError({'probabilite': 'Probabilité attendue (entre 0 et 1).'})
    if not ZERO <= p <= UN:
        raise ValidationError({'probabilite': 'La probabilité est comprise entre 0 et 1.'})
    r.probabilite = arrondi(p, P6)
    r.save(update_fields=['probabilite'])
    apres_changement(r.owner_email)
    return r


def apres_changement(owner_email: str) -> None:
    from .deplacements import rechiffrer
    transaction.on_commit(lambda: rechiffrer(owner_email, depuis=timezone.localdate()))


# ── Risques modèles (création du profil) ─────────────────────────────────────
MODELES = [
    {'libelle': 'PV de stationnement', 'categorie': 'stationnement', 'unite_exposition': 'par_rdv_en_zone_urbaine'},
    {'libelle': 'Excès de vitesse', 'categorie': 'vitesse', 'unite_exposition': 'par_100_km'},
    {'libelle': 'Fourrière', 'categorie': 'fourriere', 'unite_exposition': 'par_rdv_en_zone_urbaine'},
    {'libelle': 'Sinistre avec franchise', 'categorie': 'sinistre', 'unite_exposition': 'par_1000_km'},
    {'libelle': 'Conduite après une soirée (amende, suspension de permis, hausse d’assurance)',
     'categorie': 'comportement', 'unite_exposition': 'par_trajet_lendemain_de_soiree'},
]


def creer_modeles(profil) -> None:
    """Règle « Risques modèles désactivés » : créés désactivés, probabilité et montants à 0, à faire
    confirmer par le professionnel avant activation (aucun chiffre inventé). Idempotent."""
    for m in MODELES:
        Risque.objects.get_or_create(owner_email=profil.owner_email, libelle=m['libelle'],
                                     defaults={**m, 'probabilite': ZERO, 'actif': False})


crochets.APRES_CREATION_PROFIL.append(creer_modeles)
