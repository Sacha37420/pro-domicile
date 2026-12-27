"""Agendas : lecture (Google par oauth-hub, iCal par URL secrète), import des événements en RDV,
règles d'import, traces, conflits.

- Google : le jeton amont est demandé à oauth-hub au nom de l'utilisateur, dans sa requête, et
  jamais gardé (DECISIONS.md, D3).
- iCal : lu par le serveur à une adresse fournie par l'utilisateur ; l'adresse ne peut viser
  qu'un hôte public en HTTPS (pas de réseau interne), sans suivre de redirection vers ailleurs.
- Aucune exception `requests` n'est renvoyée ni journalisée (elle porte l'URL, qui est un secret).
"""
from __future__ import annotations

import ipaddress
import json
import logging
import re
import socket
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .. import oauth_hub_client
from ..erreurs import Conflit
from ..models import (AdresseClient, Client, ConflitAgenda, Connexion, ExecutionSynchro, ProfilPro, RegleImport,
                      RendezVous, TraceAgenda)
from . import crochets
from .imports import normaliser, telephone_normalise

logger = logging.getLogger(__name__)
_TIMEOUT = 20
TAILLE_MAX_ICAL = 5 * 1024 * 1024
GOOGLE = 'https://www.googleapis.com/calendar/v3'
GRAPH = 'https://graph.microsoft.com/v1.0'

# Messages fixes et lisibles (jamais une exception brute) — règle « Secrets de connexion jamais rendus ».
MSG = {
    'ok': 'Connexion vérifiée.',
    'ical_absente': 'Renseignez l’adresse secrète iCal de votre agenda.',
    'ical_invalide': 'Adresse iCal refusée : elle doit commencer par https:// (ou webcal://) et viser un service public.',
    'ical_injoignable': 'L’agenda iCal ne répond pas. Vérifiez l’adresse secrète, puis réessayez.',
    'ical_illisible': 'Le contenu reçu n’est pas un agenda iCal lisible.',
    'ical_trop_gros': 'L’agenda iCal est trop volumineux (5 Mo au plus).',
    'google_non_relie': 'Reliez votre compte Google (bouton « Relier Google ») puis réessayez.',
    'google_refuse': 'Google a refusé l’accès à l’agenda : reliez à nouveau votre compte Google.',
    'google_indisponible': 'Google Agenda ne répond pas. Réessayez plus tard.',
    'microsoft_non_relie': 'Reliez votre compte Microsoft (bouton « Relier Microsoft ») puis réessayez.',
    'microsoft_refuse': 'Microsoft a refusé l’accès à l’agenda Outlook : reliez à nouveau votre compte Microsoft.',
    'microsoft_indisponible': 'Outlook ne répond pas. Réessayez plus tard.',
    'agendas_vides': 'Choisissez au moins un agenda à lire.',
    'ecriture_sans_agenda': 'Choisissez l’agenda où l’app écrit vos rendez-vous (réglage « Agenda d’écriture »).',
    'ecriture_refusee': 'L’agenda a refusé l’écriture du rendez-vous : vérifiez que le compte relié peut modifier '
                        'l’agenda d’écriture, puis réessayez.',
    'sans_lecture': 'Ce connecteur ne lit pas d’agenda.',
    'interne': 'La synchronisation a échoué (erreur interne). Elle sera relancée au prochain passage.',
}
SOURCE_RDV = {'google_agenda': 'google', 'zen_agenda': 'google', 'outlook': 'outlook', 'ical': 'ical',
              'planity': 'ical', 'treatwell': 'ical'}
CONNECTEURS_OAUTH = ('google_agenda', 'zen_agenda', 'outlook')
FOURNISSEUR = {'google_agenda': 'google', 'zen_agenda': 'google', 'outlook': 'microsoft'}
A_RECONNECTER = ('google_non_relie', 'google_refuse', 'microsoft_non_relie', 'microsoft_refuse')


class ErreurAgenda(Exception):
    def __init__(self, cle: str, connect_url: str = ''):
        super().__init__(MSG[cle])
        self.cle, self.message, self.connect_url = cle, MSG[cle], connect_url


@dataclass
class Evenement:
    id: str
    agenda: str
    titre: str = ''
    debut: datetime | None = None
    fin: datetime | None = None
    lieu: str = ''
    description: str = ''
    annule: bool = False
    etag: str = ''
    extra: dict = field(default_factory=dict)

    def version(self) -> dict:
        return {'titre': self.titre, 'debut': timezone.localtime(self.debut).isoformat() if self.debut else None,
                'fin': timezone.localtime(self.fin).isoformat() if self.fin else None, 'lieu': self.lieu, 'annule': self.annule,
                'etag': self.etag}


# ── iCal ─────────────────────────────────────────────────────────────────────
def verifier_url_publique(url: str) -> str:
    """HTTPS vers un hôte qui ne résout que vers des adresses publiques (pas de réseau interne)."""
    url = url.strip()
    if url.lower().startswith('webcal://'):
        url = 'https://' + url[9:]
    p = urlsplit(url)
    if p.scheme != 'https' or not p.hostname or p.username or p.password:
        raise ErreurAgenda('ical_invalide')
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or 443, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError):
        raise ErreurAgenda('ical_injoignable') from None
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split('%')[0])
        if not ip.is_global:
            raise ErreurAgenda('ical_invalide')
    return url


def telecharger_ical(url: str) -> str:
    for _ in range(3):  # redirections suivies à la main, chacune revérifiée
        url = verifier_url_publique(url)
        try:
            resp = requests.get(url, timeout=_TIMEOUT, allow_redirects=False, stream=True,
                                headers={'Accept': 'text/calendar'})
        except requests.RequestException:
            raise ErreurAgenda('ical_injoignable') from None
        if resp.status_code in (301, 302, 303, 307, 308) and resp.headers.get('Location'):
            url = requests.compat.urljoin(url, resp.headers['Location'])
            continue
        if resp.status_code != 200:
            raise ErreurAgenda('ical_injoignable')
        contenu = b''
        for morceau in resp.iter_content(65536):
            contenu += morceau
            if len(contenu) > TAILLE_MAX_ICAL:
                raise ErreurAgenda('ical_trop_gros')
        texte = contenu.decode('utf-8', errors='replace')
        if 'BEGIN:VCALENDAR' not in texte[:2000].upper():
            raise ErreurAgenda('ical_illisible')
        return texte
    raise ErreurAgenda('ical_injoignable')


def _date_ical(valeur: str, params: str) -> datetime | None:
    v = valeur.strip()
    if re.fullmatch(r'\d{8}', v):
        return None  # journée entière : pas un rendez-vous
    m = re.fullmatch(r'(\d{8})T(\d{6})(Z?)', v)
    if not m:
        return None
    naif = datetime.strptime(m.group(1) + m.group(2), '%Y%m%d%H%M%S')
    if m.group(3):
        return naif.replace(tzinfo=ZoneInfo('UTC'))
    tz = re.search(r'TZID=([^;:]+)', params)
    try:
        zone = ZoneInfo(tz.group(1).strip('"')) if tz else timezone.get_current_timezone()
    except (ZoneInfoNotFoundError, ValueError):
        zone = timezone.get_current_timezone()
    return naif.replace(tzinfo=zone)


def _texte_ical(v: str) -> str:
    return v.replace('\\n', '\n').replace('\\N', '\n').replace('\\,', ',').replace('\\;', ';').replace('\\\\', '\\').strip()


def lire_ical(texte: str, agenda: str = 'ical') -> list[Evenement]:
    """VEVENT → événements. Les récurrences ne sont pas développées : seule la première occurrence
    est lue (DECISIONS.md, D13)."""
    texte = re.sub(r'\r?\n[ \t]', '', texte)
    evts, courant = [], None
    for ligne in texte.splitlines():
        cle, _, valeur = ligne.partition(':')
        nom, _, params = cle.partition(';')
        nom = nom.upper()
        if nom == 'BEGIN' and valeur.strip().upper() == 'VEVENT':
            courant = Evenement(id='', agenda=agenda)
        elif nom == 'END' and valeur.strip().upper() == 'VEVENT' and courant is not None:
            if courant.id and courant.debut:
                if courant.fin is None:
                    courant.fin = courant.debut + timedelta(minutes=60)
                evts.append(courant)
            courant = None
        elif courant is None:
            continue
        elif nom == 'UID':
            courant.id = valeur.strip()[:255]
        elif nom == 'SUMMARY':
            courant.titre = _texte_ical(valeur)[:255]
        elif nom == 'DTSTART':
            courant.debut = _date_ical(valeur, params)
        elif nom == 'DTEND':
            courant.fin = _date_ical(valeur, params)
        elif nom == 'LOCATION':
            courant.lieu = _texte_ical(valeur)[:255]
        elif nom == 'DESCRIPTION':
            courant.description = _texte_ical(valeur)[:2000]
        elif nom == 'STATUS':
            courant.annule = valeur.strip().upper() == 'CANCELLED'
        elif nom in ('LAST-MODIFIED', 'SEQUENCE'):
            courant.etag = (courant.etag + '|' + valeur.strip())[-255:]
    return evts


# ── Google ───────────────────────────────────────────────────────────────────
def _google(jeton_amont: str, chemin: str, params: dict | None = None) -> dict:
    try:
        resp = requests.get(f'{GOOGLE}{chemin}', params=params or {}, timeout=_TIMEOUT,
                            headers={'Authorization': f'Bearer {jeton_amont}'})
    except requests.RequestException:
        raise ErreurAgenda('google_indisponible') from None
    if resp.status_code == 410:
        raise ErreurAgenda('google_indisponible', connect_url='__resync__')
    if resp.status_code in (401, 403):
        raise ErreurAgenda('google_refuse')
    if resp.status_code != 200:
        logger.warning('Google Agenda : réponse HTTP %s.', resp.status_code)
        raise ErreurAgenda('google_indisponible')
    return resp.json()


def jeton_google(jeton_keycloak: str, fournisseur: str = 'google') -> str:
    """Jeton amont (Google ou Microsoft) demandé à oauth-hub au nom de l'utilisateur ; jamais gardé."""
    from django.conf import settings
    slug = settings.OAUTH_HUB_SLUG_MICROSOFT if fournisseur == 'microsoft' else None
    try:
        return oauth_hub_client.jeton_amont(jeton_keycloak, slug) if slug else oauth_hub_client.jeton_amont(jeton_keycloak)
    except oauth_hub_client.PasRelie as exc:
        raise ErreurAgenda(f'{fournisseur}_non_relie', connect_url=exc.connect_url) from None
    except oauth_hub_client.OauthHubErreur as exc:
        err = ErreurAgenda(f'{fournisseur}_indisponible')
        err.message = str(exc)
        raise err from None


def agendas(connexion: Connexion, jeton_keycloak: str) -> list[dict]:
    """Agendas visibles par le compte relié (Google ou Outlook)."""
    if FOURNISSEUR.get(connexion.type.slug) == 'microsoft':
        return agendas_outlook(jeton_keycloak)
    return agendas_google(jeton_keycloak)


def agendas_google(jeton_keycloak: str) -> list[dict]:
    data = _google(jeton_google(jeton_keycloak), '/users/me/calendarList', {'minAccessRole': 'reader'})
    return [{'id': c['id'], 'nom': c.get('summaryOverride') or c.get('summary', c['id']), 'principal': c.get('primary', False)}
            for c in data.get('items', [])]


def _date_google(d: dict | None) -> datetime | None:
    if not d or 'dateTime' not in d:
        return None  # journée entière
    return datetime.fromisoformat(d['dateTime'].replace('Z', '+00:00'))


def lire_google(connexion: Connexion, jeton_keycloak: str, depuis: datetime | None) -> list[Evenement]:
    """Synchro incrémentale (syncToken par agenda) ; complète depuis `depuis` à la première fois."""
    amont = jeton_google(jeton_keycloak)
    jetons = json.loads(connexion.jeton_synchro or '{}')
    evts = []
    for agenda in connexion.agendas_selectionnes:
        params = {'singleEvents': 'true', 'showDeleted': 'true', 'maxResults': 250}
        if jetons.get(agenda) and depuis is None:
            params['syncToken'] = jetons[agenda]
        else:
            params['timeMin'] = (depuis or timezone.now() - timedelta(days=30)).isoformat()
        page = None
        while True:
            if page:
                params['pageToken'] = page
            try:
                data = _google(amont, f'/calendars/{quote(agenda, safe="")}/events', params)
            except ErreurAgenda as exc:
                if exc.connect_url == '__resync__' and 'syncToken' in params:  # syncToken périmé : relecture complète
                    params.pop('syncToken', None)
                    params.pop('pageToken', None)
                    page = None
                    params['timeMin'] = (timezone.now() - timedelta(days=30)).isoformat()
                    continue
                raise
            for e in data.get('items', []):
                debut, fin = _date_google(e.get('start')), _date_google(e.get('end'))
                if e.get('status') != 'cancelled' and debut is None:
                    continue
                evts.append(Evenement(id=e['id'][:255], agenda=agenda, titre=(e.get('summary') or '')[:255],
                                      debut=debut, fin=fin, lieu=(e.get('location') or '')[:255],
                                      description=(e.get('description') or '')[:2000],
                                      annule=e.get('status') == 'cancelled', etag=(e.get('etag') or '')[:255]))
            page = data.get('nextPageToken')
            if not page:
                if data.get('nextSyncToken'):
                    jetons[agenda] = data['nextSyncToken']
                break
    connexion.jeton_synchro = json.dumps(jetons)
    connexion.save(update_fields=['jeton_synchro'])
    return evts


# ── Outlook (Microsoft Graph) ────────────────────────────────────────────────
def _graph(jeton_amont: str, url: str, params: dict | None = None) -> dict:
    """GET Graph ; `url` est un chemin (/me/…) ou un lien de page rendu par Graph lui-même."""
    if url.startswith('/'):
        url = f'{GRAPH}{url}'
    if not url.startswith(GRAPH + '/'):  # le jeton ne part jamais ailleurs que chez Graph
        raise ErreurAgenda('microsoft_indisponible')
    try:
        resp = requests.get(url, params=params or None, timeout=_TIMEOUT,
                            headers={'Authorization': f'Bearer {jeton_amont}', 'Prefer': 'outlook.timezone="UTC"'})
    except requests.RequestException:
        raise ErreurAgenda('microsoft_indisponible') from None
    if resp.status_code == 410:
        raise ErreurAgenda('microsoft_indisponible', connect_url='__resync__')
    if resp.status_code in (401, 403):
        raise ErreurAgenda('microsoft_refuse')
    if resp.status_code != 200:
        logger.warning('Outlook : réponse HTTP %s.', resp.status_code)
        raise ErreurAgenda('microsoft_indisponible')
    return resp.json()


def agendas_outlook(jeton_keycloak: str) -> list[dict]:
    data = _graph(jeton_google(jeton_keycloak, 'microsoft'), '/me/calendars')
    return [{'id': c['id'], 'nom': c.get('name') or c['id'], 'principal': bool(c.get('isDefaultCalendar'))}
            for c in data.get('value', [])]


def _date_graph(d: dict | None) -> datetime | None:
    """Graph rend `2026-12-05T09:00:00.0000000` en UTC (en-tête Prefer) : 7 décimales ramenées à 6."""
    if not d or not d.get('dateTime'):
        return None
    texte = d['dateTime']
    if '.' in texte:
        base, frac = texte.split('.', 1)
        texte = f'{base}.{frac[:6]}'
    valeur = datetime.fromisoformat(texte)
    if valeur.tzinfo is None:
        try:
            zone = ZoneInfo('UTC' if d.get('timeZone', 'UTC') in ('UTC', 'tzone://Microsoft/Utc') else d['timeZone'])
        except (ZoneInfoNotFoundError, ValueError):
            zone = ZoneInfo('UTC')
        valeur = valeur.replace(tzinfo=zone)
    return valeur


def lire_outlook(connexion: Connexion, jeton_keycloak: str, depuis: datetime | None) -> list[Evenement]:
    """Synchro incrémentale par `calendarView/delta` (deltaLink gardé par agenda) ; suppressions reprises."""
    amont = jeton_google(jeton_keycloak, 'microsoft')
    liens = json.loads(connexion.jeton_synchro or '{}')
    evts = []
    for agenda in connexion.agendas_selectionnes:
        def complet():
            debut = depuis or timezone.now() - timedelta(days=30)
            return (f'/me/calendars/{quote(agenda, safe="")}/calendarView/delta',
                    {'startDateTime': debut.isoformat(), 'endDateTime': (timezone.now() + timedelta(days=730)).isoformat()})
        url, params = (liens[agenda], None) if liens.get(agenda) and depuis is None else complet()
        while True:
            try:
                data = _graph(amont, url, params)
            except ErreurAgenda as exc:
                if exc.connect_url == '__resync__' and liens.get(agenda):  # deltaLink périmé : relecture complète
                    liens.pop(agenda)
                    url, params = complet()
                    continue
                raise
            params = None
            for e in data.get('value', []):
                if '@removed' in e:
                    evts.append(Evenement(id=e['id'][:255], agenda=agenda, annule=True))
                    continue
                if e.get('isAllDay'):
                    continue
                debut, fin = _date_graph(e.get('start')), _date_graph(e.get('end'))
                if debut is None:
                    continue
                evts.append(Evenement(id=e['id'][:255], agenda=agenda, titre=(e.get('subject') or '')[:255],
                                      debut=debut, fin=fin, lieu=((e.get('location') or {}).get('displayName') or '')[:255],
                                      description=(e.get('bodyPreview') or '')[:2000], annule=bool(e.get('isCancelled')),
                                      etag=(e.get('@odata.etag') or e.get('changeKey') or '')[:255]))
            if data.get('@odata.nextLink'):
                url = data['@odata.nextLink']
                continue
            if data.get('@odata.deltaLink'):
                liens[agenda] = data['@odata.deltaLink']
            break
    connexion.jeton_synchro = json.dumps(liens)
    connexion.save(update_fields=['jeton_synchro'])
    return evts


# ── Import des événements ────────────────────────────────────────────────────
def separer_titre(titre: str) -> tuple[str, str]:
    """« Nom Prénom — Prestation » (convention des guides) → (client, prestation)."""
    morceaux = re.split(r'\s+[—–-]\s+', titre.strip(), maxsplit=1)
    return (morceaux[0].strip(), morceaux[1].strip()) if len(morceaux) == 2 else (titre.strip(), '')


def trouver_client(owner: str, e: Evenement) -> Client:
    nom_client, _ = separer_titre(e.titre)
    cle = normaliser(nom_client)
    texte = f'{e.description} {e.titre}'
    emails = {m.lower() for m in re.findall(r'[\w.+-]+@[\w-]+\.[\w.-]+', texte)}
    tels = {telephone_normalise(m) for m in re.findall(r'\+?\d[\d .-]{8,}\d', texte)}
    for c in Client.objects.filter(owner_email=owner):
        if (cle and cle in (normaliser(f'{c.nom} {c.prenom}'), normaliser(f'{c.prenom} {c.nom}'))) \
                or (c.email and c.email.lower() in emails) \
                or (c.telephone and telephone_normalise(c.telephone) in tels):
            return c
    mots = nom_client.split()
    nom, prenom = (mots[0], ' '.join(mots[1:])) if len(mots) > 1 else (nom_client or 'Client à identifier', '')
    return Client.objects.create(owner_email=owner, nom=nom[:120], prenom=prenom[:120], source='agenda',
                                 email=next(iter(emails), '')[:254],
                                 telephone=next(iter(re.findall(r'\+?\d[\d .-]{8,}\d', texte)), '')[:30])


def trouver_adresse(client: Client, lieu: str):
    if not lieu:
        return None
    for a in client.adresses.all():
        if normaliser(a.adresse) and normaliser(a.adresse) in normaliser(lieu):
            return a
    return AdresseClient.objects.create(client=client, adresse=lieu[:255], par_defaut=not client.adresses.exists())


def regle_pour(owner: str, agenda: str, titre: str):
    t = normaliser(titre)
    for r in RegleImport.objects.filter(owner_email=owner, active=True).select_related('prestation_defaut'):
        if r.agenda_source in (agenda, '*') and normaliser(r.motif_titre) and normaliser(r.motif_titre) in t:
            return r
    return None


def _version_app(rdv: RendezVous) -> dict:
    return {'debut': timezone.localtime(rdv.debut).isoformat(), 'fin': timezone.localtime(rdv.fin).isoformat(), 'statut': rdv.statut,
            'client': str(rdv.client), 'adresse': rdv.adresse.adresse if rdv.adresse_id else ''}


def agenda_fait_foi(owner: str) -> bool:
    p = ProfilPro.objects.filter(owner_email=owner).first()
    return bool(p and p.agenda_qui_fait_foi == 'agenda_externe')


def _conflit(rdv: RendezVous, e: Evenement) -> ConflitAgenda:
    existant = rdv.conflits_agenda.filter(resolu_le__isnull=True).first()
    if existant is not None:
        existant.version_app, existant.version_agenda = _version_app(rdv), e.version()
        existant.save(update_fields=['version_app', 'version_agenda'])
        return existant
    return ConflitAgenda.objects.create(rendez_vous=rdv, detecte_le=timezone.now(), version_app=_version_app(rdv),
                                        version_agenda=e.version())


def refleter(rdv: RendezVous, version: dict, acces=None) -> None:
    """Applique la version de l'agenda (déplacement ou suppression) avec une trace."""
    from .rdv import transition
    avant = _version_app(rdv)
    if version.get('annule'):
        if rdv.statut == 'a_qualifier':
            rdv.statut = 'ignore'
            rdv.save(update_fields=['statut'])
        elif rdv.statut in ('prevu', 'confirme'):
            transition(rdv, 'annuler_par_agenda', None, {})
            rdv.refresh_from_db()
        type_ = 'supprime'
    else:
        rdv.debut, rdv.fin = datetime.fromisoformat(version['debut']), datetime.fromisoformat(version['fin'])
        if version.get('titre'):
            rdv.titre_externe = version['titre']
        rdv.save(update_fields=['debut', 'fin', 'titre_externe'])
        type_ = 'deplace'
    rdv.etag_externe, rdv.synchronise_le = version.get('etag', ''), timezone.now()
    rdv.save(update_fields=['etag_externe', 'synchronise_le'])
    TraceAgenda.objects.create(rendez_vous=rdv, type=type_, avant=avant, apres=_version_app(rdv), date=timezone.now())


def importer_evenement(connexion: Connexion, e: Evenement) -> str:
    """Rend ce qui a été fait : cree, ignore, regle, deplace, supprime, conflit, inchange."""
    owner, source = connexion.owner_email, SOURCE_RDV.get(connexion.type.slug, 'autre')
    if e.debut is not None and (e.fin is None or e.fin <= e.debut):
        # Rappel sans durée (fin = début) ou fin absente : une heure, comme à la lecture iCal. Sinon la
        # contrainte « fin après début » ferait échouer toute la synchronisation.
        e.fin = e.debut + timedelta(hours=1)
    # Un événement écrit par l'app (lot 16) garde la source « app » : il est reconnu par son agenda.
    rdv = (RendezVous.objects.filter(owner_email=owner, identifiant_externe=e.id)
           .filter(Q(source=source) | Q(source='app', agenda_externe=e.agenda[:255])).first())
    if rdv is None:
        if e.annule or e.debut is None:
            return 'inchange'
        regle = regle_pour(owner, e.agenda, e.titre)
        client = trouver_client(owner, e)
        statut = 'a_qualifier'
        if regle is not None and regle.action == 'qualifier_avec_prestation' and regle.prestation_defaut_id \
                and (regle.prestation_defaut.archivee or not regle.prestation_defaut.active):
            regle = None  # prestation archivée depuis : le RDV reste à qualifier, la synchro continue
        if regle is not None:
            statut = 'ignore' if regle.action == 'ignorer' else 'prevu'
        rdv = RendezVous.objects.create(
            owner_email=owner, client=client, adresse=trouver_adresse(client, e.lieu), debut=e.debut,
            fin=e.fin or e.debut + timedelta(hours=1), statut=statut, source=source, identifiant_externe=e.id,
            agenda_externe=e.agenda[:255], titre_externe=e.titre, etag_externe=e.etag, synchronise_le=timezone.now(),
            commentaire=e.description[:2000])
        if regle is not None and regle.action == 'qualifier_avec_prestation' and regle.prestation_defaut_id:
            from .rdv import ajouter_ligne
            ajouter_ligne(rdv, prestation=regle.prestation_defaut)
        TraceAgenda.objects.create(rendez_vous=rdv, type='cree', apres=_version_app(rdv), date=timezone.now())
        return 'regle' if regle is not None else 'cree'
    # Événement déjà importé.
    if e.etag and e.etag == rdv.etag_externe:
        return 'inchange'
    version = e.version()
    change = e.annule != (rdv.statut in ('annule', 'ignore')) or (
        e.debut and (e.debut != rdv.debut or (e.fin and e.fin != rdv.fin)))
    if not change:
        rdv.etag_externe, rdv.synchronise_le = e.etag, timezone.now()
        if e.titre and e.titre != rdv.titre_externe:
            rdv.titre_externe = e.titre
        rdv.save(update_fields=['etag_externe', 'synchronise_le', 'titre_externe'])
        return 'inchange'
    if rdv.statut == 'cloture':
        _conflit(rdv, e)  # un RDV clôturé ne se modifie jamais : la différence attend un choix
        return 'conflit'
    modifie_dans_app = rdv.modifie_dans_app_le and (rdv.synchronise_le is None or rdv.modifie_dans_app_le > rdv.synchronise_le)
    if modifie_dans_app and not (rdv.statut == 'a_qualifier' or agenda_fait_foi(owner)):
        _conflit(rdv, e)  # modifié des deux côtés : jamais résolu en silence
        return 'conflit'
    refleter(rdv, version)
    return 'supprime' if e.annule else 'deplace'


@transaction.atomic
def appliquer_evenements(connexion: Connexion, evenements: list[Evenement]) -> dict:
    compte: dict[str, int] = {}
    for e in evenements:
        r = importer_evenement(connexion, e)
        compte[r] = compte.get(r, 0) + 1
    return compte


# ── Exécution suivie ─────────────────────────────────────────────────────────
def executer(connexion: Connexion, type_: str, lire) -> ExecutionSynchro:
    """Lance `lire()` → événements, les importe, suit l'exécution ; met l'état de la connexion à jour."""
    ex = ExecutionSynchro.objects.create(connexion=connexion, type=type_, debut=timezone.now())
    try:
        evts = lire()
        ex.progress = 50
        ex.save(update_fields=['progress'])
        compte = appliquer_evenements(connexion, evts)
    except ErreurAgenda as exc:
        ex.status, ex.message, ex.fin = 'echouee', exc.message[:255], timezone.now()
        ex.save(update_fields=['status', 'message', 'fin'])
        connexion.etat = 'a_reconnecter' if exc.cle in A_RECONNECTER else 'erreur'
        connexion.dernier_message_erreur = exc.message[:255]
        connexion.save(update_fields=['etat', 'dernier_message_erreur'])
        raise
    except Exception:
        ex.status, ex.message, ex.fin = 'echouee', MSG['interne'], timezone.now()
        ex.save(update_fields=['status', 'message', 'fin'])
        connexion.etat, connexion.dernier_message_erreur = 'erreur', MSG['interne']
        connexion.save(update_fields=['etat', 'dernier_message_erreur'])
        raise
    ex.status, ex.progress, ex.fin = 'reussie', 100, timezone.now()
    ex.nombre_importes = compte.get('cree', 0) + compte.get('regle', 0)
    ex.message = (f"{ex.nombre_importes} nouveau(x), {compte.get('deplace', 0)} déplacé(s), "
                  f"{compte.get('supprime', 0)} supprimé(s), {compte.get('conflit', 0)} conflit(s).")[:255]
    ex.save()
    connexion.etat, connexion.dernier_message_erreur, connexion.derniere_synchro = 'connectee', '', timezone.now()
    champs = ['etat', 'dernier_message_erreur', 'derniere_synchro']
    if type_ == 'reprise_historique':
        connexion.historique_importe_le = timezone.now()
        champs.append('historique_importe_le')
    connexion.save(update_fields=champs)
    return ex


def lit_agenda(connexion: Connexion) -> bool:
    return bool((connexion.type.capacites or {}).get('lit_agenda'))


def lecteur(connexion: Connexion, jeton_keycloak: str = '', reprise: bool = False):
    """Fonction de lecture selon le connecteur (Google par oauth-hub, sinon iCal)."""
    depuis = timezone.now() - timedelta(days=365) if reprise else None
    if connexion.type.slug in CONNECTEURS_OAUTH:
        if not connexion.agendas_selectionnes:
            raise ErreurAgenda('agendas_vides')
        if FOURNISSEUR[connexion.type.slug] == 'microsoft':
            return lambda: lire_outlook(connexion, jeton_keycloak, depuis)
        return lambda: lire_google(connexion, jeton_keycloak, depuis)

    def lire():
        url = connexion.secret('url_ical')
        if not url:
            raise ErreurAgenda('ical_absente')
        evts = lire_ical(telecharger_ical(url), agenda=connexion.type.slug)
        if reprise:
            return [e for e in evts if e.debut and e.debut >= depuis]
        return [e for e in evts if e.debut and e.debut >= timezone.now() - timedelta(days=30)]
    return lire


def evenements_pour_import(owner: str, depuis: datetime) -> list[tuple[str, int, datetime]]:
    """Point d'extension EVENEMENTS_AGENDA (source d'import « historique d'agenda ») : titres des
    RDV venus des agendas depuis `depuis` (les agendas sont lus par la synchronisation). None quand
    aucun agenda n'est relié."""
    if not Connexion.objects.filter(owner_email=owner, type__categorie='agenda').exists():
        return None
    out = []
    for r in RendezVous.objects.filter(owner_email=owner, debut__gte=depuis).exclude(source='app').exclude(titre_externe=''):
        _, prestation = separer_titre(r.titre_externe)
        out.append((prestation or r.titre_externe, int((r.fin - r.debut).total_seconds() // 60), r.debut))
    return out


crochets.EVENEMENTS_AGENDA.append(evenements_pour_import)


# ── Résolution d'un conflit ──────────────────────────────────────────────────
@transaction.atomic
def resoudre(conflit: ConflitAgenda, choix: str) -> ConflitAgenda:
    conflit = ConflitAgenda.objects.select_for_update().select_related('rendez_vous').get(pk=conflit.pk)
    if conflit.resolu_le:
        raise Conflit('Ce conflit est déjà résolu.')
    rdv = conflit.rendez_vous
    if choix not in dict(ConflitAgenda.CHOIX):
        from rest_framework.exceptions import ValidationError
        raise ValidationError({'choix': 'Choix attendu : garder_app ou garder_agenda.'})
    avant = _version_app(rdv)
    if choix == 'garder_agenda':
        if rdv.statut == 'cloture':
            raise Conflit('Rendez-vous clôturé : il ne se modifie plus. Rouvrez-le d’abord, ou gardez la version de l’app.')
        refleter(rdv, conflit.version_agenda)
    else:
        # Garder l'app : on note la version de l'agenda comme vue ; si l'app fait foi et écrit dans cet
        # agenda, la version de l'app y est réécrite (tâche ecrire_agenda, lot 16).
        rdv.etag_externe = conflit.version_agenda.get('etag', '') or rdv.etag_externe
        rdv.synchronise_le = timezone.now()
        rdv.save(update_fields=['etag_externe', 'synchronise_le'])
        from .ecriture_agenda import signaler
        signaler(rdv)
    conflit.choix, conflit.resolu_le = choix, timezone.now()
    conflit.save(update_fields=['choix', 'resolu_le'])
    TraceAgenda.objects.create(rendez_vous=rdv, type='conflit_resolu', avant=avant,
                               apres={**_version_app(rdv), 'choix': choix}, date=timezone.now())
    return conflit


# ── À traiter ────────────────────────────────────────────────────────────────
from . import a_traiter  # noqa: E402


@a_traiter.fournisseur
def conflits_agenda(owner_email, profil):
    qs = ConflitAgenda.objects.filter(rendez_vous__owner_email=owner_email, resolu_le__isnull=True).select_related(
        'rendez_vous__client')
    return [{'type': 'conflit_agenda', 'gravite': 'urgent',
             'texte': f'Conflit d’agenda sur le RDV du {timezone.localtime(c.rendez_vous.debut):%d/%m à %H:%M} '
                      f'({c.rendez_vous.client}) : modifié dans l’app et dans l’agenda.', 'lien': f'/rdv/{c.rendez_vous_id}'}
            for c in qs]


@a_traiter.fournisseur
def connexions_en_erreur(owner_email, profil):
    return [{'type': 'connexion_en_erreur', 'gravite': 'attention',
             'texte': f'{c.type.nom} : {c.dernier_message_erreur or "à reconnecter"}', 'lien': '/reglages/connexions'}
            for c in Connexion.objects.filter(owner_email=owner_email, etat__in=['erreur', 'a_reconnecter']).select_related('type')]


