"""Module déplacements : géocodage (BAN) et itinéraire (Géoplateforme IGN), coût certain d'un trajet
(barème fiscal OU coût réel), tournée du jour et attribution des trajets, répartition du retour.
Aucune valeur de barème ici : tout vient de BaremeKm (DECISIONS.md, D16)."""
import logging
import threading
import time
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

import requests
from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone

from ..models import BaremeKm, ProfilPro, RendezVous, Trajet, Vehicule
from . import a_traiter, crochets

logger = logging.getLogger(__name__)

ZERO = Decimal('0')
CENT = Decimal('0.01')
URL_GEOCODAGE = 'https://data.geopf.fr/geocodage/search'
URL_ITINERAIRE = 'https://data.geopf.fr/navigation/itineraire'
DELAI = 10
INTERVALLE_MIN = 0.12  # débit limité : au plus ~8 appels par seconde et par processus
SCORE_MIN = 0.5
STATUTS_EXCLUS = ('annule', 'ignore', 'a_qualifier')
MSG_GEO_INDISPONIBLE = 'Le service de géocodage de l’IGN ne répond pas. Réessayez plus tard, ou saisissez la position.'
MSG_GEO_INTROUVABLE = 'Adresse introuvable par le géocodage : vérifiez-la, ou saisissez sa position.'
MSG_ITI_INDISPONIBLE = 'Le calcul d’itinéraire de l’IGN ne répond pas : les trajets seront recalculés plus tard.'
MSG_DEPART = ('Adresse de départ inconnue ou non localisée : renseignez-la dans Réglages pour calculer les '
              'tournées.')


class ErreurGeo(Exception):
    """Échec lisible du géocodage ou de l'itinéraire (message fixe, sans URL ni donnée)."""


def arrondi(v, pas=CENT) -> Decimal:
    return Decimal(v).quantize(pas, rounding=ROUND_HALF_UP)


# ── Client IGN (débit limité) ────────────────────────────────────────────────
_verrou = threading.Lock()
_dernier_appel = [0.0]


def _appel(url: str, params: dict) -> dict:
    with _verrou:
        attente = INTERVALLE_MIN - (time.monotonic() - _dernier_appel[0])
        if attente > 0:
            time.sleep(attente)
        _dernier_appel[0] = time.monotonic()
    try:
        r = requests.get(url, params=params, timeout=DELAI)
        r.raise_for_status()
        return r.json()
    except (requests.RequestException, ValueError) as exc:
        # Jamais str(exc) : il porte l'URL demandée (donc l'adresse du client).
        logger.warning('Appel IGN échoué (%s).', type(exc).__name__)
        raise ErreurGeo(MSG_GEO_INDISPONIBLE if url == URL_GEOCODAGE else MSG_ITI_INDISPONIBLE)


def geocoder(texte: str) -> tuple[Decimal, Decimal]:
    """(latitude, longitude) d'une adresse, par la Base Adresse Nationale (Géoplateforme)."""
    if not (texte or '').strip():
        raise ErreurGeo(MSG_GEO_INTROUVABLE)
    data = _appel(URL_GEOCODAGE, {'q': texte.strip()[:200], 'limit': 1, 'index': 'address'})
    features = data.get('features') or []
    if not features or (features[0].get('properties') or {}).get('score', 0) < SCORE_MIN:
        raise ErreurGeo(MSG_GEO_INTROUVABLE)
    lon, lat = features[0]['geometry']['coordinates'][:2]
    return arrondi(lat, Decimal('0.000001')), arrondi(lon, Decimal('0.000001'))


def itineraire(origine: tuple, destination: tuple) -> tuple[Decimal, int]:
    """(km, minutes) en voiture, par l'itinéraire de la Géoplateforme IGN."""
    if (Decimal(origine[0]), Decimal(origine[1])) == (Decimal(destination[0]), Decimal(destination[1])):
        return ZERO, 0
    data = _appel(URL_ITINERAIRE, {
        'resource': 'bdtopo-osrm', 'profile': 'car', 'optimization': 'fastest',
        'start': f'{origine[1]},{origine[0]}', 'end': f'{destination[1]},{destination[0]}',
        'distanceUnit': 'kilometer', 'timeUnit': 'minute', 'geometryFormat': 'geojson', 'getSteps': 'false',
    })
    try:
        return arrondi(Decimal(str(data['distance']))), int(round(float(data['duration'])))
    except (KeyError, TypeError, ValueError):
        raise ErreurGeo(MSG_ITI_INDISPONIBLE)


# ── Module ───────────────────────────────────────────────────────────────────
def module_actif(owner_email: str, profil=None) -> bool:
    profil = profil if profil is not None else ProfilPro.objects.filter(owner_email=owner_email).first()
    return profil is None or profil.module_actif('deplacements')


def vehicule_par_defaut(owner_email: str):
    return (Vehicule.objects.filter(owner_email=owner_email, par_defaut=True).first()
            or Vehicule.objects.filter(owner_email=owner_email).order_by('id').first())


@transaction.atomic
def definir_par_defaut(v: Vehicule) -> None:
    """Règle « Un seul véhicule par défaut »."""
    Vehicule.objects.filter(owner_email=v.owner_email).exclude(pk=v.pk).update(par_defaut=False)
    if not v.par_defaut:
        Vehicule.objects.filter(pk=v.pk).update(par_defaut=True)
        v.par_defaut = True


# ── Coût certain ─────────────────────────────────────────────────────────────
GENRE_BAREME = {'voiture_particuliere': 'voiture', 'utilitaire': 'voiture', 'deux_roues': 'deux_roues_moto'}


def ligne_bareme(v: Vehicule, annee: int):
    """Ligne du barème applicable : le barème en vigueur pour l'année (le plus récent dont l'année est
    ≤ celle du trajet, D16), du genre, de la puissance et de la tranche de km annuels du véhicule."""
    genre = GENRE_BAREME[v.genre]
    qs = BaremeKm.objects.filter(genre=genre, annee__lte=annee)
    en_vigueur = qs.aggregate(m=Max('annee'))['m']
    if en_vigueur is None:
        return None
    d, p = v.km_annuels_estimes, v.puissance_fiscale
    return (qs.filter(annee=en_vigueur, puissance_min__lte=p, km_min__lte=d)
            .filter(Q(puissance_max__isnull=True) | Q(puissance_max__gte=p))
            .filter(Q(km_max__isnull=True) | Q(km_max__gte=d))
            .order_by('-puissance_min', '-km_min').first())


def cout_par_km(v: Vehicule, annee: int) -> Decimal | None:
    """Règle « Coût certain : barème OU coût réel », par km. None : barème introuvable."""
    d = Decimal(v.km_annuels_estimes)
    if v.methode_cout == 'bareme_fiscal':
        ligne = ligne_bareme(v, annee)
        if ligne is None:
            return None
        par_km = (ligne.coefficient_a * d + ligne.constante_b) / d
        if v.energie == 'electrique':
            par_km *= 1 + ligne.majoration_electrique_pct / 100
        return par_km
    variable = ((v.consommation_100km or ZERO) * (v.prix_energie or ZERO) / 100
                + (v.entretien_par_km or ZERO) + (v.pneus_par_km or ZERO))
    fixe = ((v.assurance_annuelle or ZERO) + (v.amortissement_annuel or ZERO)) / d
    return variable + fixe


def cout_temps(minutes: int, profil) -> Decimal:
    """Le temps de trajet est valorisé au coût horaire du profil (0 s'il n'est pas renseigné)."""
    if profil is None or not profil.cout_horaire_temps:
        return ZERO
    return profil.cout_horaire_temps * Decimal(minutes) / 60


def cout_certain(km, minutes: int, v, profil, annee: int) -> tuple[Decimal, bool]:
    """(coût certain, barème manquant). Sans véhicule ou sans barème : seul le temps est compté."""
    par_km = cout_par_km(v, annee) if v is not None else None
    manquant = v is not None and par_km is None
    return arrondi(Decimal(km) * (par_km or ZERO) + cout_temps(minutes, profil)), manquant


def risque_attendu(trajet: Trajet) -> Decimal:
    """Coût de risque attendu : le lot risques s'inscrit à COUT_RISQUE."""
    return arrondi(sum((Decimal(str(fn(trajet))) for fn in crochets.COUT_RISQUE), ZERO))


def de_nuit(quand, profil) -> bool:
    if profil is None:
        return False
    h = timezone.localtime(quand).hour
    debut, fin = profil.heure_debut_nuit, profil.heure_fin_nuit
    return (h >= debut or h < fin) if debut > fin else (debut <= h < fin)


def chiffrer(t: Trajet, v, profil) -> bool:
    """Coûts du trajet (certain, risque) ; rend True si le barème manque."""
    t.cout_certain, manquant = cout_certain(t.km, t.duree_minutes, v, profil, t.date.year)
    t.de_nuit = de_nuit(t.depart_le, profil)
    t.lendemain_de_soiree = any(fn(t) for fn in crochets.LENDEMAIN_DE_SOIREE)
    t.cout_risque_attendu = risque_attendu(t)
    return manquant


# ── Tournée du jour ──────────────────────────────────────────────────────────
def rdvs_de_la_tournee(owner_email: str, jour):
    from .rdv import bornes_du_jour
    debut, fin = bornes_du_jour(jour)
    return list(RendezVous.objects.filter(owner_email=owner_email, debut__gte=debut, debut__lt=fin)
                .exclude(statut__in=STATUTS_EXCLUS).select_related('adresse').order_by('debut', 'id'))


def position(rdv):
    a = rdv.adresse
    return (a.latitude, a.longitude) if a is not None and a.latitude is not None and a.longitude is not None else None


@transaction.atomic
def calculer_journee(owner_email: str, jour) -> dict:
    """Règle « Tournée et attribution des trajets » : domicile → RDV1 → … → domicile (RDV non annulés,
    par heure de début) ; chaque segment est attribué au RDV d'arrivée. Les trajets d'un RDV clôturé
    ne sont pas touchés ; un km saisi à la main est gardé tant que le segment ne change pas."""
    profil = ProfilPro.objects.filter(owner_email=owner_email).first()
    if not module_actif(owner_email, profil):
        return {'statut': 'module_inactif'}
    if profil is None or profil.latitude_depart is None or profil.longitude_depart is None:
        raise ErreurGeo(MSG_DEPART)
    domicile = (profil.latitude_depart, profil.longitude_depart)
    rdvs = rdvs_de_la_tournee(owner_email, jour)
    points = [(r, position(r)) for r in rdvs if position(r) is not None]
    v = vehicule_par_defaut(owner_email)
    existants = list(Trajet.objects.select_for_update().filter(owner_email=owner_email, date=jour))
    par_cle = {(t.retour, t.rdv_arrivee_id): t for t in existants}
    gardes, manquant = set(), False
    segments = []
    precedent = domicile
    for r, pos in points:
        segments.append((False, r, precedent, pos))
        precedent = pos
    if points:
        segments.append((True, points[-1][0], precedent, domicile))
    for retour, r, origine, destination in segments:
        cle = (retour, None if retour else r.pk)
        ex = par_cle.get(cle)
        if ex is not None and r.statut == 'cloture':
            gardes.add(ex.pk)  # RDV clôturé : trajet figé
            continue
        meme_segment = ex is not None and (Decimal(ex.origine_latitude), Decimal(ex.origine_longitude),
                                           Decimal(ex.destination_latitude), Decimal(ex.destination_longitude)) == \
            tuple(Decimal(x) for x in (*origine, *destination))
        if meme_segment and ex.methode == 'saisie':
            km, minutes, methode = ex.km, ex.duree_minutes, 'saisie'
        else:
            km, minutes = itineraire(origine, destination)
            methode = 'itineraire_api'
        depart = r.fin if retour else r.debut - timedelta(minutes=minutes)
        t = ex or Trajet(owner_email=owner_email, date=jour, retour=retour, rdv_arrivee=None if retour else r)
        t.depart_le, t.km, t.duree_minutes, t.methode, t.vehicule = depart, km, minutes, methode, v
        t.origine_latitude, t.origine_longitude = origine
        t.destination_latitude, t.destination_longitude = destination
        manquant = chiffrer(t, v, profil) or manquant
        t.save()
        gardes.add(t.pk)
    Trajet.objects.filter(pk__in=[t.pk for t in existants if t.pk not in gardes]).delete()
    return {'statut': 'calcule', 'trajets': len(gardes), 'bareme_manquant': manquant,
            'rdv_sans_position': [r.pk for r in rdvs if position(r) is None]}


def rechiffrer(owner_email: str, jours=None, depuis=None) -> int:
    """Recalcule les coûts (certain, risque, nuit, lendemain de soirée) des trajets déjà tracés, sans
    nouvel itinéraire : après une soirée déclarée ou un risque modifié. Trajets des RDV clôturés exclus."""
    profil = ProfilPro.objects.filter(owner_email=owner_email).first()
    qs = Trajet.objects.filter(owner_email=owner_email).select_related('vehicule', 'rdv_arrivee__adresse')
    if jours is not None:
        qs = qs.filter(date__in=list(jours))
    if depuis is not None:
        qs = qs.filter(date__gte=depuis)
    n = 0
    for t in qs:
        if t.rdv_arrivee_id and t.rdv_arrivee.statut == 'cloture':
            continue
        chiffrer(t, t.vehicule, profil)
        t.save(update_fields=['cout_certain', 'de_nuit', 'lendemain_de_soiree', 'cout_risque_attendu'])
        n += 1
    return n


def recalculer_trajet(t: Trajet) -> Trajet:
    """Après une correction à la main (km) : méthode « saisie », coûts recalculés."""
    profil = ProfilPro.objects.filter(owner_email=t.owner_email).first()
    t.methode = 'saisie'
    if t.vehicule_id is None:
        t.vehicule = vehicule_par_defaut(t.owner_email)
    chiffrer(t, t.vehicule, profil)
    t.save()
    return t


# ── Coût de déplacement d'un RDV (retour réparti) ────────────────────────────
def deplacement_du_rdv(rdv: RendezVous) -> dict:
    """Trajets arrivant au RDV + sa part du retour au domicile, selon methode_repartition_retour
    (au dernier RDV, ou au prorata des km aller)."""
    trajets = list(Trajet.objects.filter(owner_email=rdv.owner_email, date=timezone.localdate(rdv.debut)))
    aller = [t for t in trajets if not t.retour]
    retour = [t for t in trajets if t.retour]
    km = sum((t.km for t in aller if t.rdv_arrivee_id == rdv.pk), ZERO)
    certain = sum((t.cout_certain for t in aller if t.rdv_arrivee_id == rdv.pk), ZERO)
    risque = sum((t.cout_risque_attendu for t in aller if t.rdv_arrivee_id == rdv.pk), ZERO)
    minutes = Decimal(sum((t.duree_minutes for t in aller if t.rdv_arrivee_id == rdv.pk), 0))
    if retour and any(t.rdv_arrivee_id == rdv.pk for t in aller):
        profil = ProfilPro.objects.filter(owner_email=rdv.owner_email).first()
        methode = profil.methode_repartition_retour if profil else 'prorata'
        total_aller = sum((t.km for t in aller), ZERO)
        if methode == 'dernier_rdv':
            dernier = max(aller, key=lambda t: t.depart_le)
            part = Decimal(1) if dernier.rdv_arrivee_id == rdv.pk else ZERO
        else:
            part = (km / total_aller) if total_aller else Decimal(1) / len(aller)
        for t in retour:
            km += t.km * part
            certain += t.cout_certain * part
            risque += t.cout_risque_attendu * part
            minutes += t.duree_minutes * part
    return {'km': arrondi(km), 'cout_certain': arrondi(certain), 'cout_risque_attendu': arrondi(risque),
            'minutes': arrondi(minutes)}


# ── Points d'extension ───────────────────────────────────────────────────────
def tournee(owner_email: str, jour, rdvs) -> dict:
    """Accueil « Aujourd'hui » : km et minutes de route du jour, trajet d'arrivée de chaque RDV."""
    if not module_actif(owner_email):
        return {}
    trajets = list(Trajet.objects.filter(owner_email=owner_email, date=jour))
    return {'km': sum((t.km for t in trajets), ZERO), 'minutes_route': sum(t.duree_minutes for t in trajets),
            'cout_certain': sum((t.cout_certain for t in trajets), ZERO),
            'cout_risque': sum((t.cout_risque_attendu for t in trajets), ZERO),
            'trajets': {t.rdv_arrivee_id: {'km': t.km, 'duree_minutes': t.duree_minutes, 'cout_certain': t.cout_certain,
                                           'cout_risque_attendu': t.cout_risque_attendu}
                        for t in trajets if not t.retour and t.rdv_arrivee_id}}


crochets.TOURNEE.append(tournee)


# ── À traiter ────────────────────────────────────────────────────────────────
@a_traiter.fournisseur
def deplacements_a_traiter(owner_email, profil):
    """Barème introuvable pour le véhicule (règle « Barème jamais codé en dur »), adresse de départ
    non localisée, RDV à venir dont l'adresse n'est pas localisée."""
    if profil is None or not profil.module_actif('deplacements'):
        return []
    out = []
    v = vehicule_par_defaut(owner_email)
    annee = timezone.localdate().year
    if v is not None and v.methode_cout == 'bareme_fiscal' and ligne_bareme(v, annee) is None:
        out.append({'type': 'bareme_km_manquant', 'gravite': 'attention', 'lien': '/deplacements/vehicules',
                    'texte': f'Aucun barème kilométrique pour {annee} ne couvre « {v.nom} » '
                             f'({v.puissance_fiscale} CV, {v.km_annuels_estimes} km/an) : le coût au barème '
                             'n’est pas calculé.'})
    a_venir = RendezVous.objects.filter(owner_email=owner_email, debut__gte=timezone.now(),
                                        debut__lt=timezone.now() + timedelta(days=7)).exclude(statut__in=STATUTS_EXCLUS)
    if a_venir.exists() and (profil.latitude_depart is None or profil.longitude_depart is None):
        out.append({'type': 'depart_non_localise', 'gravite': 'attention', 'lien': '/reglages', 'texte': MSG_DEPART})
    for r in a_venir.filter(Q(adresse__isnull=True) | Q(adresse__latitude__isnull=True)).select_related('client'):
        out.append({'type': 'adresse_non_localisee', 'gravite': 'info', 'lien': f'/rdv/{r.pk}',
                    'texte': f'Rendez-vous du {timezone.localtime(r.debut):%d/%m à %H:%M} ({r.client}) : adresse '
                             'non localisée, le trajet ne peut pas être calculé.'})
    return out


# ── Géocodage des adresses (tâche geocoder_adresse) ──────────────────────────
def geocoder_adresse(adresse) -> None:
    """Renseigne latitude et longitude ; en cas d'échec, message lisible (saisie manuelle possible)."""
    try:
        adresse.latitude, adresse.longitude = geocoder(adresse.texte_complet())
        adresse.geocodage_message = ''
    except ErreurGeo as exc:
        adresse.geocodage_message = str(exc)[:255]
        adresse.save(update_fields=['geocodage_message'])
        raise
    adresse.save(update_fields=['latitude', 'longitude', 'geocodage_message'])
    for r in RendezVous.objects.filter(adresse=adresse, debut__gte=timezone.now() - timedelta(days=1)) \
            .exclude(statut__in=STATUTS_EXCLUS + ('cloture',)):
        demander_calcul(r, {timezone.localdate(r.debut)})


def geocoder_depart(profil) -> None:
    profil.latitude_depart, profil.longitude_depart = geocoder(profil.adresse_depart)
    profil.save(update_fields=['latitude_depart', 'longitude_depart'])


def apres_profil(profil, avant: dict) -> None:
    if profil.adresse_depart and profil.adresse_depart != avant.get('adresse_depart') and not avant.get('latitude_saisie'):
        from .. import taches
        transaction.on_commit(lambda: taches.lancer('geocoder_adresse', None, profil.owner_email, profil=True))


crochets.PROFIL_ENREGISTRE.append(apres_profil)


# ── Recalcul après création, déplacement ou annulation d'un RDV ──────────────
CHAMPS_SUIVIS = ('debut', 'fin', 'adresse_id', 'statut')


def demander_calcul(rdv, jours: set) -> None:
    from .. import taches
    owner, pk, dates = rdv.owner_email, rdv.pk, sorted(j.isoformat() for j in jours)
    transaction.on_commit(lambda: taches.lancer_si_libre('calculer_trajets', pk, owner, dates=dates))


def rdv_initialise(sender, instance, **kwargs):
    # __dict__ seulement : lire un champ différé rechargerait l'objet (et relancerait post_init).
    instance._suivi_deplacements = {c: instance.__dict__.get(c) for c in CHAMPS_SUIVIS}


def rdv_enregistre(sender, instance, created, raw=False, **kwargs):
    if raw:
        return
    avant = getattr(instance, '_suivi_deplacements', {})
    if not created and all(avant.get(c) == instance.__dict__.get(c) for c in CHAMPS_SUIVIS):
        return
    if instance.statut == 'cloture' and avant.get('statut') != 'cloture' and not created:
        rdv_initialise(sender, instance)
        return  # la clôture ne change pas la tournée
    if not module_actif(instance.owner_email):
        return
    jours = {timezone.localdate(instance.debut)}
    if avant.get('debut') is not None:
        jours.add(timezone.localdate(avant['debut']))
    demander_calcul(instance, jours)
    rdv_initialise(sender, instance)


def brancher_signaux():
    from django.db.models.signals import post_init, post_save
    post_init.connect(rdv_initialise, sender=RendezVous, dispatch_uid='deplacements_rdv_init')
    post_save.connect(rdv_enregistre, sender=RendezVous, dispatch_uid='deplacements_rdv_save')


brancher_signaux()
