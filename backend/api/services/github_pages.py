"""Publication d'un site sur GitHub Pages (contrat « pro-domicile-pages » I2).

- Jeton GitHub demandé à oauth-hub à chaque publication, avec le jeton Keycloak de la requête ;
  gardé en mémoire le temps de la requête, jamais en base, en journal, en tâche de fond ni dans
  une réponse. Publication synchrone, une à la fois par site (verrou en base).
- On n'écrit que dans un dépôt que l'app a créé : marqueur `.pro-domicile-site.json` portant le
  `site_id`. Un seul commit (Git Data API) ; seuls les fichiers changés sont envoyés (empreinte git
  calculée ici et comparée à l'arbre distant) ; les fichiers retirés du site sont supprimés.
- Budget de 90 s : dépassé avant la mise à jour de la branche ⇒ 504 `github_lent`, rien n'est
  commité. Aucune redirection suivie ; jamais `str(exc)` d'une exception `requests`.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass
from datetime import timedelta

import requests
from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from .. import oauth_hub_client, storage_client
from ..models import MediaSite, Site
from . import nettoyage

logger = logging.getLogger(__name__)

BUDGET_S = 90
_TIMEOUT_S = 15
_VERROU_PERIME = timedelta(minutes=5)
MARQUEUR = '.pro-domicile-site.json'
GARDES = frozenset({'README.md', 'LICENSE', 'CNAME'})   # jamais supprimés du dépôt
_RE_LOGIN = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$')
_RE_BRANCHE = re.compile(r'^[A-Za-z0-9._/-]{1,100}$')
_RE_LANGUE = re.compile(r'^[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8}){0,3}$')

DETAILS = {
    'publication_en_cours': 'Une publication de ce site est déjà en cours. Patientez quelques instants.',
    'github_non_relie': 'Votre compte GitHub n’est pas encore relié : reliez-le, puis publiez à nouveau.',
    'depot_etranger': ('Un dépôt de ce nom existe déjà dans votre compte GitHub et n’a pas été créé '
                       'pour ce site : choisissez un autre nom de dépôt.'),
    'media_inconnu': 'Une page cite un média qui n’existe plus : retirez-le de la page, puis publiez.',
    'brouillon_vide': 'Le site n’a encore aucune page enregistrée : enregistrez le brouillon, puis publiez.',
    'github_erreur': 'GitHub a refusé la publication. Réessayez plus tard.',
    'github_lent': 'GitHub a mis trop de temps à répondre : rien n’a été publié. Réessayez.',
    'oauth_hub_indisponible': 'Le service de connexion aux comptes (oauth-hub) ne répond pas. Réessayez plus tard.',
    'oauth_hub_non_autorise': ('Cette application n’est pas autorisée par le service de connexion aux comptes '
                               '(oauth-hub) : un administrateur du lab doit l’ajouter aux « Apps autorisées ».'),
    'stockage_indisponible': 'Le stockage des médias ne répond pas : rien n’a été publié. Réessayez plus tard.',
}
_STATUTS = {'publication_en_cours': 409, 'github_non_relie': 409, 'depot_etranger': 409, 'media_inconnu': 400,
            'brouillon_vide': 400, 'github_erreur': 502, 'github_lent': 504, 'oauth_hub_indisponible': 502,
            'oauth_hub_non_autorise': 403, 'stockage_indisponible': 502}


class ErreurPublication(Exception):
    """Échec au corps fixe `{"code", "detail", …}` ; `status` : code HTTP de la réponse."""

    def __init__(self, code: str, **extra):
        super().__init__(code)
        self.code = code
        self.status = _STATUTS[code]
        self.extra = extra

    def corps(self) -> dict:
        return {'code': self.code, 'detail': DETAILS[self.code], **self.extra}


def blob_sha(contenu: bytes) -> str:
    """Empreinte d'un fichier telle que git la calcule (objet blob)."""
    return hashlib.sha1(b'blob %d\0' % len(contenu) + contenu).hexdigest()  # noqa: S324 — format git


# ── Contenu publié ──────────────────────────────────────────────────────────────

@dataclass
class Plan:
    pages: dict[str, str]               # chemin → document HTML complet
    medias: list[MediaSite]              # médias référencés (seulement ceux-là)


def document(page, corps_html: str, css: str) -> str:
    langue = page.langue if _RE_LANGUE.match(page.langue or '') else 'fr'
    e = nettoyage.echapper
    return ('<!DOCTYPE html>\n'
            f'<html lang="{e(langue)}">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'<title>{e(page.titre)}</title>\n'
            f'<meta name="description" content="{e(page.description)}">\n'
            f'<style>\n{css}\n</style>\n</head>\n<body>\n{corps_html}\n</body>\n</html>\n')


def planifier(site: Site) -> Plan:
    """Pages en documents complets (nettoyées en mode publication, `media:` réécrits en relatif)."""
    pages = list(site.pages.all())
    if not pages:
        raise ErreurPublication('brouillon_vide')
    medias = {str(m.id): m for m in site.medias.all()}
    table = {i: m.nom_publie for i, m in medias.items()}
    sortie, cites = {}, set()
    try:
        for page in pages:
            h = nettoyage.nettoyer_html(page.html, publication=True, medias=table)
            c = nettoyage.nettoyer_css(page.css, publication=True, medias=table)
            cites |= h.medias | c.medias
            sortie[page.chemin] = document(page, h.texte, c.texte)
    except nettoyage.MediaInconnu:
        raise ErreurPublication('media_inconnu') from None
    return Plan(sortie, [medias[i] for i in sorted(cites)])


def fichiers(site: Site, plan: Plan) -> dict[str, bytes]:
    out = {chemin: texte.encode('utf-8') for chemin, texte in plan.pages.items()}
    for m in plan.medias:
        try:
            out[f'assets/{m.nom_publie}'], _ = storage_client.lire(site.owner_email, m.chemin_storage)
        except storage_client.StorageIndisponible:
            raise ErreurPublication('stockage_indisponible') from None
    out['.nojekyll'] = b''
    out[MARQUEUR] = (json.dumps({'app': 'pro-domicile', 'site_id': str(site.id), 'version': site.version},
                                ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    return out


# ── GitHub ──────────────────────────────────────────────────────────────────────

class _GitHub:
    def __init__(self, jeton: str, echeance: float, site_id):
        self._entetes = {'Authorization': f'Bearer {jeton}', 'Accept': 'application/vnd.github+json',
                         'X-GitHub-Api-Version': '2022-11-28'}
        self.echeance = echeance
        self.site_id = site_id

    def appel(self, methode: str, chemin: str, *, json_=None, attendus=(200,), etape: str = ''):
        restant = self.echeance - time.monotonic()
        if restant <= 0:
            raise ErreurPublication('github_lent')
        try:
            resp = requests.request(methode, f'{settings.GITHUB_API_URL}{chemin}', headers=self._entetes,
                                    json=json_, timeout=min(_TIMEOUT_S, restant), allow_redirects=False)
        except requests.Timeout:
            raise ErreurPublication('github_lent') from None
        except requests.RequestException as exc:
            logger.warning('Publication du site %s : GitHub injoignable (%s, %s).', self.site_id, etape,
                           type(exc).__name__)
            raise ErreurPublication('github_erreur', statut=0) from None
        if resp.status_code not in attendus:
            logger.warning('Publication du site %s : GitHub HTTP %s (%s).', self.site_id, resp.status_code, etape)
            raise ErreurPublication('github_erreur', statut=resp.status_code)
        try:
            corps = resp.json() if resp.content else None
        except ValueError:
            corps = None
        return resp.status_code, corps


def _champ(corps, *cles):
    try:
        for c in cles:
            corps = corps[c]
        return corps
    except (KeyError, IndexError, TypeError):
        raise ErreurPublication('github_erreur', statut=200) from None


def _ref(gh: _GitHub, depot: str, branche: str, cree: bool) -> str:
    """Commit de tête de la branche ; un dépôt tout juste créé peut tarder à l'exposer."""
    for essai in range(6):
        st, corps = gh.appel('GET', f'{depot}/git/ref/heads/{branche}', attendus=(200, 404, 409), etape='ref')
        if st == 200:
            return _champ(corps, 'object', 'sha')
        if not cree:
            raise ErreurPublication('depot_etranger')   # dépôt vide : il n'a pas notre marqueur
        time.sleep(1 + essai)
    raise ErreurPublication('github_erreur', statut=st)


def _verifier_marqueur(gh: _GitHub, depot: str, distants: dict[str, str], site: Site):
    sha = distants.get(MARQUEUR)
    if not sha:
        raise ErreurPublication('depot_etranger')
    _, corps = gh.appel('GET', f'{depot}/git/blobs/{sha}', etape='marqueur')
    try:
        donnees = json.loads(base64.b64decode(_champ(corps, 'content')).decode('utf-8'))
        ok = donnees.get('app') == 'pro-domicile' and donnees.get('site_id') == str(site.id)
    except (ValueError, TypeError, AttributeError, UnicodeDecodeError):
        ok = False
    if not ok:
        raise ErreurPublication('depot_etranger')


@dataclass
class Resultat:
    commit: str
    fichiers: int
    inchanges: int
    compte: str
    pages_etat: str
    lien_activation: str | None
    url_publique: str


def envoyer(site: Site, jeton: str, plan: Plan, echeance: float) -> Resultat:
    gh = _GitHub(jeton, echeance, site.id)
    _, user = gh.appel('GET', '/user', etape='compte')
    login = _champ(user, 'login')
    if not isinstance(login, str) or not _RE_LOGIN.match(login):
        raise ErreurPublication('github_erreur', statut=200)
    depot = f'/repos/{login}/{site.depot}'

    st, repo = gh.appel('GET', depot, attendus=(200, 301, 404), etape='dépôt')
    cree = False
    if st == 301:
        raise ErreurPublication('depot_etranger')   # dépôt renommé : ce nom désigne un autre dépôt
    if st == 404:
        st, repo = gh.appel('POST', '/user/repos', attendus=(201, 422), etape='création', json_={
            'name': site.depot, 'private': False, 'auto_init': True,
            'description': f'Site « {site.nom[:80]} », publié depuis Pro à domicile.'})
        if st == 422:
            raise ErreurPublication('depot_etranger')   # nom déjà pris (dépôt privé invisible…)
        cree = True
        if isinstance(repo, dict) and isinstance(repo.get('id'), int):
            Site.objects.filter(pk=site.pk).update(depot_github_id=repo['id'])
        logger.info('Publication du site %s : dépôt %s/%s créé.', site.id, login, site.depot)
    if _champ(repo, 'private') or str(_champ(repo, 'owner', 'login')).lower() != login.lower():
        raise ErreurPublication('depot_etranger')
    branche = repo.get('default_branch') or 'main'
    if not isinstance(branche, str) or not _RE_BRANCHE.match(branche) or '..' in branche:
        raise ErreurPublication('github_erreur', statut=200)

    tete = _ref(gh, depot, branche, cree)
    _, commit = gh.appel('GET', f'{depot}/git/commits/{tete}', etape='commit')
    arbre = _champ(commit, 'tree', 'sha')
    _, distant = gh.appel('GET', f'{depot}/git/trees/{arbre}?recursive=1', etape='arbre')
    distants = {e['path']: e['sha'] for e in _champ(distant, 'tree')
                if isinstance(e, dict) and e.get('type') == 'blob' and 'path' in e and 'sha' in e}
    if not cree and not (site.depot_github_id and repo.get('id') == site.depot_github_id):
        _verifier_marqueur(gh, depot, distants, site)

    contenu = fichiers(site, plan)
    entrees, inchanges = [], 0
    for chemin in sorted(contenu):
        octets = contenu[chemin]
        if distants.get(chemin) == blob_sha(octets):
            inchanges += 1
            continue
        _, blob = gh.appel('POST', f'{depot}/git/blobs', attendus=(201,), etape='blob', json_={
            'content': base64.b64encode(octets).decode('ascii'), 'encoding': 'base64'})
        entrees.append({'path': chemin, 'mode': '100644', 'type': 'blob', 'sha': _champ(blob, 'sha')})
    for chemin in sorted(distants):
        if chemin not in contenu and chemin not in GARDES:
            entrees.append({'path': chemin, 'mode': '100644', 'type': 'blob', 'sha': None})

    sha_commit = tete
    if entrees:
        _, t = gh.appel('POST', f'{depot}/git/trees', attendus=(201,), etape='arbre neuf',
                        json_={'base_tree': arbre, 'tree': entrees})
        _, c = gh.appel('POST', f'{depot}/git/commits', attendus=(201,), etape='commit neuf', json_={
            'message': f'Publication du site « {site.nom[:80]} » (version {site.version})',
            'tree': _champ(t, 'sha'), 'parents': [tete]})
        sha_commit = _champ(c, 'sha')
        # Dernière étape : tant que la branche n'a pas bougé, rien n'est publié.
        gh.appel('PATCH', f'{depot}/git/refs/heads/{branche}', etape='branche',
                 json_={'sha': sha_commit, 'force': False})
    logger.info('Site %s publié dans %s/%s : commit %s, %d fichier(s) envoyé(s), %d inchangé(s).',
                site.id, login, site.depot, str(sha_commit)[:12], len(entrees), inchanges)

    pages_etat = _activer_pages(gh, depot, branche)
    return Resultat(
        commit=str(sha_commit), fichiers=len(entrees), inchanges=inchanges, compte=login,
        pages_etat=pages_etat,
        lien_activation=(f'https://github.com/{login}/{site.depot}/settings/pages'
                         if pages_etat == 'a_activer' else None),
        url_publique=f'https://{login.lower()}.github.io/{site.depot}/')


def _activer_pages(gh: _GitHub, depot: str, branche: str) -> str:
    """Pages actif, ou à activer à la main (la publication a déjà réussi : jamais d'échec ici)."""
    # Le commit est fait : l'activation dispose d'un délai propre, hors budget.
    gh.echeance = max(gh.echeance, time.monotonic() + 2 * _TIMEOUT_S)
    try:
        st, _ = gh.appel('GET', f'{depot}/pages', attendus=(200, 403, 404, 422), etape='pages')
        if st == 200:
            return 'actif'
        if st != 404:
            return 'a_activer'
        st, _ = gh.appel('POST', f'{depot}/pages', attendus=(201, 409, 403, 404, 422), etape='activation',
                         json_={'source': {'branch': branche, 'path': '/'}})
        return 'actif' if st in (201, 409) else 'a_activer'
    except ErreurPublication:
        return 'a_activer'


# ── Orchestration (appelée par la vue) ──────────────────────────────────────────

def _prendre_verrou(site: Site) -> bool:
    maintenant = timezone.now()
    return Site.objects.filter(pk=site.pk).filter(
        Q(publication_depuis__isnull=True) | Q(publication_depuis__lt=maintenant - _VERROU_PERIME)
    ).update(publication_depuis=maintenant) == 1


def _rendre_verrou(site: Site):
    Site.objects.filter(pk=site.pk).update(publication_depuis=None)


def publier(site: Site, jeton_keycloak: str) -> Resultat:
    if not _prendre_verrou(site):
        raise ErreurPublication('publication_en_cours')
    echeance = time.monotonic() + BUDGET_S
    try:
        try:
            plan = planifier(site)
            try:
                jeton = oauth_hub_client.jeton_amont(jeton_keycloak, settings.OAUTH_HUB_SLUG_GITHUB)
            except oauth_hub_client.PasRelie as exc:
                raise ErreurPublication('github_non_relie', connect_url=exc.connect_url or None) from None
            except oauth_hub_client.OauthHubErreur as exc:
                raise ErreurPublication(exc.code) from None
            if not jeton:
                raise ErreurPublication('oauth_hub_indisponible')
            resultat = envoyer(site, jeton, plan, echeance)
            del jeton
        except ErreurPublication as exc:
            Site.objects.filter(pk=site.pk).update(
                etat='erreur', erreur={'code': exc.code, 'detail': DETAILS[exc.code]}, modifie_le=timezone.now())
            raise
        frais = Site.objects.get(pk=site.pk)
        frais.etat = 'publie' if frais.version == site.version else 'a_republier'
        frais.publie_version = site.version
        frais.publie_le = timezone.now()
        frais.dernier_commit = resultat.commit
        frais.url_publique = resultat.url_publique
        frais.pages_etat = resultat.pages_etat
        frais.lien_activation = resultat.lien_activation
        frais.erreur = None
        frais.save(update_fields=['etat', 'publie_version', 'publie_le', 'dernier_commit', 'url_publique',
                                  'pages_etat', 'lien_activation', 'erreur', 'modifie_le'])
        return resultat
    finally:
        _rendre_verrou(site)
