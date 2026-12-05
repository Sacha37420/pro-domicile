"""Écriture des RDV dans l'agenda quand l'app fait foi (lot 16, DECISIONS.md D22).

- Règle « Écriture vers l'agenda quand l'app fait foi » : si `ProfilPro.agenda_qui_fait_foi = app`,
  création, déplacement et annulation d'un RDV sont écrits dans l'agenda d'écriture
  (`Connexion.agenda_ecriture`, Google ou Outlook) par la tâche `ecrire_agenda`. Si l'agenda externe
  fait foi, l'app n'écrit jamais : rien n'est mis en file. iCal est en lecture seule.
- Le jeton Google/Microsoft n'est délivré par oauth-hub qu'au nom de l'utilisateur connecté et ne se
  garde pas (D3). La requête qui modifie le RDV met donc la tâche en file ; elle est exécutée hors de
  cette requête par `executer_ecritures`, appelée par `POST /api/agenda/ecrire/` (l'interface l'appelle
  juste après) et à chaque synchronisation, avec le jeton de l'utilisateur passé en mémoire.
- Un échec est enregistré : tâche « échouée » au message fixe, connexion « en erreur », « À traiter ».
- Aucune exception `requests` n'est renvoyée ni journalisée (elle porte l'URL).
"""
from __future__ import annotations

import contextvars
import logging
from datetime import timezone as dt_timezone
from urllib.parse import quote

import requests
from django.db import transaction
from django.utils import timezone

from .. import taches
from ..models import Connexion, RendezVous, TacheFond
from . import agenda as ag

logger = logging.getLogger(__name__)
NOM = 'ecrire_agenda'
CONNECTEURS_ECRITURE = ('google_agenda', 'outlook')
_JETON: contextvars.ContextVar[str] = contextvars.ContextVar('jeton_keycloak_ecriture', default='')
MSG_SANS_SESSION = 'Écriture dans l’agenda en attente de votre session : ouvrez l’app pour la terminer.'


# ── Qui écrit, où ────────────────────────────────────────────────────────────
def connexion_ecriture(owner: str) -> Connexion | None:
    """Connexion d'agenda qui écrit (Google ou Outlook, disponible, agenda d'écriture choisi) ; la
    première dans l'ordre des connecteurs. None si l'agenda externe fait foi : l'app n'écrit jamais."""
    if ag.agenda_fait_foi(owner):
        return None
    for c in (Connexion.objects.filter(owner_email=owner, type__slug__in=CONNECTEURS_ECRITURE, type__statut='disponible')
              .exclude(agenda_ecriture='').select_related('type').order_by('type__ordre')):
        if (c.type.capacites or {}).get('ecrit_agenda'):
            return c
    return None


def concerne(rdv: RendezVous, c: Connexion) -> bool:
    """RDV créé dans l'app, ou importé de l'agenda d'écriture lui-même. Un RDV importé d'un autre
    agenda (iCal, Planity…) n'est pas recopié : il y serait en double. Un RDV créé dans l'app est écrit
    dès sa création, même « à qualifier » (statut par défaut d'un RDV saisi)."""
    if rdv.statut == 'ignore':
        return False
    if rdv.source == 'app':
        return True
    return rdv.statut != 'a_qualifier' and rdv.source == ag.SOURCE_RDV.get(c.type.slug) and rdv.agenda_externe == c.agenda_ecriture


def signaler(rdv: RendezVous) -> TacheFond | None:
    """Après création, déplacement, annulation ou conflit résolu côté app : met l'écriture en file.
    Une écriture déjà en attente pour ce RDV écrira son dernier état (rien de plus à lancer)."""
    c = connexion_ecriture(rdv.owner_email)
    if c is None or not concerne(rdv, c):
        return None
    return taches.lancer_si_libre(NOM, rdv.pk, rdv.owner_email)


def signaler_suppression(rdv: RendezVous) -> TacheFond | None:
    """Avant la suppression d'un RDV : l'événement déjà écrit sera retiré de l'agenda."""
    c = connexion_ecriture(rdv.owner_email)
    if c is None or not rdv.identifiant_externe or not concerne(rdv, c) or rdv.agenda_externe != c.agenda_ecriture:
        return None
    parametres = {'supprimer': rdv.identifiant_externe, 'agenda': rdv.agenda_externe}
    attente = TacheFond.objects.filter(nom=NOM, objet_id=rdv.pk, statut='en_attente').first()
    if attente is not None:
        attente.parametres = parametres
        attente.save(update_fields=['parametres'])
        return attente
    return taches.lancer_si_libre(NOM, rdv.pk, rdv.owner_email, **parametres)


# ── Contenu de l'événement ───────────────────────────────────────────────────
def contenu(rdv: RendezVous) -> dict:
    """Titre « Nom Prénom — Prestation » (la convention que la lecture sait relire), adresse, code."""
    prestations = ', '.join(dict.fromkeys(l.prestation.nom for l in rdv.lignes.select_related('prestation')))
    client = f'{rdv.client.nom} {rdv.client.prenom}'.strip()
    lignes = [f'Code de référence : {rdv.code_reference}']
    if rdv.client.telephone:
        lignes.append(f'Téléphone : {rdv.client.telephone}')
    return {'titre': f'{client} — {prestations}' if prestations else client,
            'lieu': rdv.adresse.adresse if rdv.adresse_id else '', 'description': '\n'.join(lignes),
            'debut': rdv.debut.astimezone(dt_timezone.utc), 'fin': rdv.fin.astimezone(dt_timezone.utc)}


# ── Appels aux agendas ───────────────────────────────────────────────────────
def _appel(fournisseur: str, methode: str, url: str, jeton_amont: str, corps: dict | None = None) -> dict | None:
    """Rend la réponse JSON, ou None si l'événement n'existe plus (404/410)."""
    try:
        resp = requests.request(methode, url, json=corps, timeout=ag._TIMEOUT,
                                headers={'Authorization': f'Bearer {jeton_amont}'})
    except requests.RequestException:
        raise ag.ErreurAgenda(f'{fournisseur}_indisponible') from None
    if resp.status_code in (404, 410):
        return None
    if resp.status_code == 401:
        raise ag.ErreurAgenda(f'{fournisseur}_refuse')
    if resp.status_code == 403:
        raise ag.ErreurAgenda('ecriture_refusee')
    if resp.status_code not in (200, 201, 204):
        logger.warning('Écriture d’agenda (%s) : réponse HTTP %s.', fournisseur, resp.status_code)
        raise ag.ErreurAgenda(f'{fournisseur}_indisponible')
    if resp.status_code == 204 or not resp.content:
        return {}
    return resp.json()


def _corps_google(x: dict) -> dict:
    return {'summary': x['titre'], 'location': x['lieu'], 'description': x['description'],
            'start': {'dateTime': x['debut'].isoformat()}, 'end': {'dateTime': x['fin'].isoformat()}}


def _corps_graph(x: dict) -> dict:
    fmt = '%Y-%m-%dT%H:%M:%S'
    return {'subject': x['titre'], 'location': {'displayName': x['lieu']},
            'body': {'contentType': 'text', 'content': x['description']},
            'start': {'dateTime': x['debut'].strftime(fmt), 'timeZone': 'UTC'},
            'end': {'dateTime': x['fin'].strftime(fmt), 'timeZone': 'UTC'}}


def _urls(c: Connexion, agenda: str, ident: str = '') -> tuple[str, str]:
    """(fournisseur, URL de la collection ou de l'événement)."""
    if ag.FOURNISSEUR[c.type.slug] == 'microsoft':
        if ident:
            return 'microsoft', f'{ag.GRAPH}/me/events/{quote(ident, safe="")}'
        return 'microsoft', f'{ag.GRAPH}/me/calendars/{quote(agenda, safe="")}/events'
    base = f'{ag.GOOGLE}/calendars/{quote(agenda, safe="")}/events'
    return 'google', f'{base}/{quote(ident, safe="")}' if ident else base


def supprimer(c: Connexion, jeton_amont: str, agenda: str, ident: str) -> None:
    fournisseur, url = _urls(c, agenda, ident)
    _appel(fournisseur, 'DELETE', url, jeton_amont)  # déjà supprimé (404/410) : rien à faire


def ecrire(rdv: RendezVous, c: Connexion, jeton_amont: str) -> str:
    """Crée, déplace ou retire l'événement du RDV ; garde son identifiant et son etag. Rend ce qui a été fait."""
    agenda = c.agenda_ecriture
    deja = rdv.identifiant_externe if rdv.identifiant_externe and rdv.agenda_externe == agenda else ''
    if rdv.statut == 'annule':
        if deja:
            supprimer(c, jeton_amont, agenda, deja)
        RendezVous.objects.filter(pk=rdv.pk).update(synchronise_le=timezone.now())
        return 'supprime' if deja else 'rien'
    x = contenu(rdv)
    fournisseur, _ = _urls(c, agenda)
    corps = _corps_graph(x) if fournisseur == 'microsoft' else _corps_google(x)
    if rdv.source != 'app':  # événement venu de l'agenda : seules les heures sont réécrites, jamais son texte
        corps = {k: v for k, v in corps.items() if k in ('start', 'end')}
    rep = None
    if deja:
        _, url = _urls(c, agenda, deja)
        rep = _appel(fournisseur, 'PATCH', url, jeton_amont, corps)
    if rep is None and rdv.source != 'app':
        return 'rien'  # événement de l'agenda supprimé entre-temps : la prochaine lecture le reprendra
    fait = 'deplace' if rep is not None else 'cree'
    if rep is None:  # pas encore écrit, ou supprimé de l'agenda entre-temps : on le (re)crée
        _, url = _urls(c, agenda)
        rep = _appel(fournisseur, 'POST', url, jeton_amont, corps) or {}
    ident = (rep.get('id') or deja)[:255]
    etag = (rep.get('etag') or rep.get('@odata.etag') or '')[:255]
    champs = {'etag_externe': etag, 'synchronise_le': timezone.now()}
    if rdv.source == 'app':
        champs.update(identifiant_externe=ident, agenda_externe=agenda[:255])
    RendezVous.objects.filter(pk=rdv.pk).update(**champs)
    return fait


# ── La tâche ─────────────────────────────────────────────────────────────────
@taches.tache(NOM, one_per='RendezVous', session=True)
def ecrire_agenda(t):
    """Écrit le RDV dans l'agenda d'écriture (Google ou Outlook) et garde etag_externe. Jamais lancée si
    l'agenda externe fait foi ni pour iCal. Exige le jeton de l'utilisateur (D3) : jamais prise par le worker."""
    jeton = _JETON.get()
    if not jeton:
        raise taches.ErreurLisible(MSG_SANS_SESSION)
    c = connexion_ecriture(t.owner_email)
    if c is None:
        t.message = 'Rien à écrire : l’agenda externe fait foi, ou aucun agenda d’écriture n’est choisi.'
        t.save(update_fields=['message'])
        return
    try:
        amont = ag.jeton_google(jeton, ag.FOURNISSEUR[c.type.slug])
        if (t.parametres or {}).get('supprimer'):
            supprimer(c, amont, t.parametres.get('agenda') or c.agenda_ecriture, t.parametres['supprimer'])
            fait = 'supprime'
        else:
            rdv = RendezVous.objects.select_related('client', 'adresse').filter(pk=t.objet_id).first()
            if rdv is None or not concerne(rdv, c):
                t.message = 'Rien à écrire pour ce rendez-vous.'
                t.save(update_fields=['message'])
                return
            fait = ecrire(rdv, c, amont)
    except ag.ErreurAgenda as exc:
        c.etat = 'a_reconnecter' if exc.cle in ag.A_RECONNECTER else 'erreur'
        c.dernier_message_erreur = exc.message[:255]
        c.save(update_fields=['etat', 'dernier_message_erreur'])
        raise taches.ErreurLisible(exc.message) from None
    t.message = {'cree': 'Événement créé dans l’agenda.', 'deplace': 'Événement mis à jour dans l’agenda.',
                 'supprime': 'Événement retiré de l’agenda.', 'rien': 'Rien à écrire : l’événement n’est plus dans l’agenda.'}[fait]
    t.save(update_fields=['message'])
    if c.etat != 'connectee' or c.dernier_message_erreur:
        c.etat, c.dernier_message_erreur = 'connectee', ''
        c.save(update_fields=['etat', 'dernier_message_erreur'])


def _prendre(owner: str) -> TacheFond | None:
    with transaction.atomic():
        t = (TacheFond.objects.select_for_update(skip_locked=True)
             .filter(nom=NOM, owner_email=owner, statut='en_attente').order_by('cree_le', 'id').first())
        if t is not None:
            t.statut = 'en_cours'
            t.save(update_fields=['statut'])
        return t


def executer_ecritures(owner: str, jeton_keycloak: str, reessayer: bool = True) -> dict:
    """Exécute les écritures en attente du professionnel avec son jeton (gardé en mémoire le temps de
    l'appel, jamais écrit). `reessayer` remet d'abord en attente les écritures échouées dont le RDV
    n'a pas d'écriture plus récente."""
    if reessayer:
        for t in TacheFond.objects.filter(nom=NOM, owner_email=owner, statut='echouee'):
            if not TacheFond.objects.filter(nom=NOM, objet_id=t.objet_id, pk__gt=t.pk).exists() and \
                    not TacheFond.objects.filter(nom=NOM, objet_id=t.objet_id, statut__in=['en_attente', 'en_cours']).exists():
                TacheFond.objects.filter(pk=t.pk).update(statut='en_attente', message='')
    jeton = _JETON.set(jeton_keycloak)
    compte = {'reussies': 0, 'echouees': 0}
    try:
        while True:
            t = _prendre(owner)
            if t is None:
                break
            taches.executer(t)
            t.refresh_from_db(fields=['statut'])
            compte['reussies' if t.statut == 'reussie' else 'echouees'] += 1
    finally:
        _JETON.reset(jeton)
    return compte


# ── À traiter ────────────────────────────────────────────────────────────────
from . import a_traiter  # noqa: E402


@a_traiter.fournisseur
def ecritures_agenda_echouees(owner_email, profil):
    out = []
    for t in TacheFond.objects.filter(nom=NOM, owner_email=owner_email, statut='echouee').order_by('-id'):
        if TacheFond.objects.filter(nom=NOM, objet_id=t.objet_id, pk__gt=t.pk).exists():
            continue  # une écriture plus récente a pris le relais
        out.append({'type': 'ecriture_agenda_echouee', 'gravite': 'attention',
                    'texte': f'Rendez-vous non écrit dans l’agenda : {t.message}', 'lien': f'/rdv/{t.objet_id}'})
    return out
