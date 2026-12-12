"""Sites web publiés sur GitHub Pages (lot 19, contrat « pro-domicile-pages » I1).

Tout appartient au professionnel (`owner_email`). Le comptable invité n'a **aucun** accès (404),
un administrateur ne voit que ses propres sites. Toute erreur : `{"code", "detail"}` à phrase fixe.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import PurePosixPath

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from .. import lab_ai, oauth_hub_client, storage_client
from ..acces import acces_de
from ..models import MediaSite, PageSite, Site
from ..services import github_pages, nettoyage, pages_assistant

Mo = 1024 * 1024
QUOTA_MEDIAS = 60 * Mo
MAX_PROJET = 5 * Mo
MAX_PAGES = 30
MAX_HTML = 1 * Mo
MAX_CSS = 300 * 1024
RE_DEPOT = re.compile(r'^[a-z0-9][a-z0-9-]{0,62}$')
RE_CHEMIN = re.compile(r'^(index|[a-z0-9][a-z0-9-]{0,62})\.html$')
RE_LANGUE = re.compile(r'^[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8}){0,3}$')

# Types permis : (signature reconnue) → limite, extension publiée.
TYPES = {
    'image/png': (5 * Mo, 'png'), 'image/jpeg': (5 * Mo, 'jpg'), 'image/webp': (5 * Mo, 'webp'),
    'image/gif': (5 * Mo, 'gif'), 'video/mp4': (25 * Mo, 'mp4'), 'video/webm': (25 * Mo, 'webm'),
    'audio/mpeg': (10 * Mo, 'mp3'), 'audio/ogg': (10 * Mo, 'ogg'), 'application/pdf': (10 * Mo, 'pdf'),
}
MAX_FICHIER = max(limite for limite, _ in TYPES.values())
ALIAS = {'image/jpg': 'image/jpeg', 'image/pjpeg': 'image/jpeg', 'audio/mp3': 'audio/mpeg',
         'audio/x-mpeg': 'audio/mpeg', 'application/x-pdf': 'application/pdf', 'video/x-m4v': 'video/mp4',
         'audio/webm': 'video/webm', 'application/ogg': 'audio/ogg', 'video/ogg': 'audio/ogg'}

DETAILS = {
    'nom_invalide': 'Le nom du site doit faire entre 1 et 80 caractères.',
    'depot_invalide': ('Le nom du dépôt ne peut contenir que des minuscules, des chiffres et des tirets '
                       '(63 caractères au plus, sans tiret au début).'),
    'depot_pris': 'Vous avez déjà un site avec ce nom de dépôt.',
    'depot_fige': 'Le nom du dépôt ne peut plus changer : le site a déjà été publié.',
    'version': 'Le brouillon a été modifié ailleurs (autre onglet ou appareil) : rechargez-le avant d’enregistrer.',
    'page_invalide': 'Une page est mal formée (chemin, titre, description ou langue).',
    'trop_gros': 'Trop volumineux pour être enregistré.',
    'sans_index': 'Le site doit avoir une page d’accueil « index.html ».',
    'media_inconnu': 'Une page cite un média qui n’existe pas (ou plus) dans ce site.',
    'type_refuse': ('Type de fichier refusé. Permis : images PNG, JPEG, WebP, GIF ; vidéos MP4, WebM ; '
                    'audio MP3, Ogg ; documents PDF.'),
    'fichier_trop_gros': ('Fichier trop volumineux : 5 Mo pour une image, 25 Mo pour une vidéo, '
                          '10 Mo pour un son ou un PDF.'),
    'quota': 'L’espace des médias de ce site (60 Mo) est plein : supprimez des médias inutilisés.',
    'media_utilise': 'Ce média est encore utilisé dans le brouillon : retirez-le des pages avant de le supprimer.',
    'stockage_indisponible': 'Le stockage des médias ne répond pas. Réessayez plus tard.',
    'requete_invalide': 'Requête invalide.',
}


def erreur(code: str, statut: int, detail: str | None = None, **extra) -> Response:
    return Response({'code': code, 'detail': detail or DETAILS[code], **extra}, status=statut)


def _iso(d):
    return d.isoformat() if d else None


def site_json(site: Site, taille: int | None = None) -> dict:
    if taille is None:
        taille = site.medias.aggregate(t=Sum('taille'))['t'] or 0
    return {
        'id': str(site.id), 'nom': site.nom, 'depot': site.depot, 'etat': site.etat,
        'pages_etat': site.pages_etat, 'url_publique': site.url_publique,
        'lien_activation': site.lien_activation, 'version': site.version,
        'publie_version': site.publie_version, 'publie_le': _iso(site.publie_le),
        'dernier_commit': site.dernier_commit, 'erreur': site.erreur,
        'taille_medias': int(taille), 'quota_medias': QUOTA_MEDIAS,
        'cree_le': _iso(site.cree_le), 'modifie_le': _iso(site.modifie_le),
    }


def media_json(m: MediaSite) -> dict:
    return {'id': str(m.id), 'nom': m.nom, 'nom_publie': f'assets/{m.nom_publie}', 'mime': m.mime,
            'taille': m.taille, 'ref': f'media:{m.id}', 'cree_le': _iso(m.cree_le)}


def page_meta(p) -> dict:
    return {'chemin': p.chemin, 'titre': p.titre, 'description': p.description, 'langue': p.langue}


class SiteMixin:
    """Réservé au professionnel lui-même : le comptable invité n'a aucun accès (404)."""

    def proprietaire(self, request) -> str:
        acces = acces_de(request)
        if not acces.est_proprietaire:
            raise NotFound('Introuvable.')
        return acces.owner_email

    def site(self, request, pk) -> Site:
        return get_object_or_404(Site, pk=pk, owner_email=self.proprietaire(request))


# ── Sites ───────────────────────────────────────────────────────────────────────

class SitesView(SiteMixin, APIView):
    def get(self, request):
        owner = self.proprietaire(request)
        sites = Site.objects.filter(owner_email=owner).annotate(t=Sum('medias__taille'))
        return Response([site_json(s, s.t or 0) for s in sites])

    def post(self, request):
        owner = self.proprietaire(request)
        data = request.data if isinstance(request.data, dict) else {}
        nom, depot = data.get('nom'), data.get('depot')
        if not isinstance(nom, str) or not 1 <= len(nom.strip()) <= 80:
            return erreur('nom_invalide', 400)
        if not isinstance(depot, str) or not RE_DEPOT.match(depot):
            return erreur('depot_invalide', 400)
        if Site.objects.filter(owner_email=owner, depot=depot).exists():
            return erreur('depot_pris', 409)
        try:
            with transaction.atomic():
                site = Site.objects.create(owner_email=owner, nom=nom.strip(), depot=depot)
        except IntegrityError:
            return erreur('depot_pris', 409)
        return Response(site_json(site, 0), status=201)


class SiteView(SiteMixin, APIView):
    def get(self, request, pk):
        site = self.site(request, pk)
        pages = [page_meta(p) for p in site.pages.all()] or [
            {'chemin': 'index.html', 'titre': site.nom, 'description': '', 'langue': 'fr'}]
        return Response({'site': site_json(site), 'projet': site.projet, 'pages': pages})

    def patch(self, request, pk):
        site = self.site(request, pk)
        data = request.data if isinstance(request.data, dict) else {}
        champs = []
        if 'nom' in data:
            nom = data['nom']
            if not isinstance(nom, str) or not 1 <= len(nom.strip()) <= 80:
                return erreur('nom_invalide', 400)
            site.nom = nom.strip()
            champs.append('nom')
        if 'depot' in data and data['depot'] != site.depot:
            if site.publie_version is not None:
                return erreur('depot_fige', 400)
            depot = data['depot']
            if not isinstance(depot, str) or not RE_DEPOT.match(depot):
                return erreur('depot_invalide', 400)
            if Site.objects.filter(owner_email=site.owner_email, depot=depot).exclude(pk=site.pk).exists():
                return erreur('depot_pris', 409)
            site.depot = depot
            site.depot_github_id = None
            champs += ['depot', 'depot_github_id']
        if champs:
            try:
                with transaction.atomic():
                    site.save(update_fields=[*champs, 'modifie_le'])
            except IntegrityError:
                return erreur('depot_pris', 409)
        return Response(site_json(site))

    def delete(self, request, pk):
        site = self.site(request, pk)
        for m in site.medias.all():
            try:
                storage_client.supprimer(site.owner_email, m.chemin_storage)
            except storage_client.StorageIndisponible:
                return erreur('stockage_indisponible', 502)
        site.delete()
        return Response(status=204)


def _pages_valides(pages):
    """(pages normalisées, None) ou (None, Response d'erreur)."""
    if not isinstance(pages, list):
        return None, erreur('page_invalide', 400)
    if len(pages) > MAX_PAGES:
        return None, erreur('trop_gros', 400, f'Un site compte {MAX_PAGES} pages au plus.')
    vues, sortie = set(), []
    for p in pages:
        chemin = p.get('chemin') if isinstance(p, dict) else None
        if not isinstance(chemin, str) or not RE_CHEMIN.match(chemin) or chemin in vues:
            return None, erreur('page_invalide', 400, chemin=chemin if isinstance(chemin, str) else None)
        vues.add(chemin)
        titre, desc = p.get('titre', ''), p.get('description', '')
        langue = p.get('langue') or 'fr'
        html, css = p.get('html', ''), p.get('css', '')
        if not (isinstance(titre, str) and len(titre) <= 120 and isinstance(desc, str) and len(desc) <= 300
                and isinstance(langue, str) and len(langue) <= 10 and RE_LANGUE.match(langue)
                and isinstance(html, str) and isinstance(css, str)):
            return None, erreur('page_invalide', 400, chemin=chemin)
        if len(html.encode('utf-8')) > MAX_HTML:
            return None, erreur('trop_gros', 400, 'Une page fait plus de 1 Mo de HTML.', chemin=chemin)
        if len(css.encode('utf-8')) > MAX_CSS:
            return None, erreur('trop_gros', 400, 'Une page fait plus de 300 ko de CSS.', chemin=chemin)
        sortie.append({'chemin': chemin, 'titre': titre, 'description': desc, 'langue': langue,
                       'html': html, 'css': css})
    if 'index.html' not in vues:
        return None, erreur('sans_index', 400)
    return sortie, None


class BrouillonView(SiteMixin, APIView):
    def put(self, request, pk):
        site = self.site(request, pk)
        data = request.data if isinstance(request.data, dict) else {}
        base = data.get('base_version')
        if not isinstance(base, int) or isinstance(base, bool):
            return erreur('page_invalide', 400, '« base_version » (entier) est requis.')
        projet = data.get('projet')
        if not isinstance(projet, dict):
            return erreur('page_invalide', 400, '« projet » doit être un objet JSON.')
        if len(json.dumps(projet, ensure_ascii=False).encode('utf-8')) > MAX_PROJET:
            return erreur('trop_gros', 400, 'Le projet de l’éditeur dépasse 5 Mo.')
        pages, refus = _pages_valides(data.get('pages'))
        if refus:
            return refus
        medias = {str(i) for i in site.medias.values_list('id', flat=True)}
        nettoye = []
        for p in pages:
            h, c = nettoyage.nettoyer_html(p['html']), nettoyage.nettoyer_css(p['css'])
            if not (h.medias | c.medias) <= medias:
                return erreur('media_inconnu', 400, chemin=p['chemin'])
            p['html'], p['css'] = h.texte, c.texte
            if h.retire or c.retire:
                nettoye.append({'chemin': p['chemin'], 'retire': h.retire + c.retire})
        with transaction.atomic():
            verrouille = Site.objects.select_for_update().get(pk=site.pk)
            if verrouille.version != base:
                return erreur('version', 409, version=verrouille.version)
            verrouille.pages.exclude(chemin__in=[p['chemin'] for p in pages]).delete()
            for ordre, p in enumerate(pages):
                PageSite.objects.update_or_create(site=verrouille, chemin=p['chemin'], defaults={
                    'titre': p['titre'], 'description': p['description'], 'langue': p['langue'],
                    'html': p['html'], 'css': p['css'], 'ordre': ordre})
            verrouille.projet = projet
            verrouille.version += 1
            if verrouille.etat == 'publie':
                verrouille.etat = 'a_republier'
            verrouille.save(update_fields=['projet', 'version', 'etat', 'modifie_le'])
        return Response({'site': site_json(verrouille), 'nettoye': nettoye})


# ── Médias ──────────────────────────────────────────────────────────────────────

def type_reel(debut: bytes) -> str | None:
    """Type reconnu sur les premiers octets (signature), jamais sur l'en-tête seul. SVG : jamais."""
    if debut.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if debut.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if debut[:4] == b'RIFF' and debut[8:12] == b'WEBP':
        return 'image/webp'
    if debut[:6] in (b'GIF87a', b'GIF89a'):
        return 'image/gif'
    if debut[4:8] == b'ftyp':
        return 'video/mp4'
    if debut.startswith(b'\x1a\x45\xdf\xa3'):
        return 'video/webm'
    if debut.startswith(b'ID3') or (len(debut) > 1 and debut[0] == 0xFF and debut[1] & 0xE0 == 0xE0):
        return 'audio/mpeg'
    if debut.startswith(b'OggS'):
        return 'audio/ogg'
    if debut.startswith(b'%PDF-'):
        return 'application/pdf'
    return None


def nom_normalise(nom: str, extension: str, pris: set[str]) -> str:
    """`photo d'été.JPG` → `photo-d-ete.jpg` ; collision ⇒ `-2`, `-3`…"""
    tige = PurePosixPath(nom.replace('\\', '/')).name
    tige = tige.rsplit('.', 1)[0] if '.' in tige else tige
    tige = unicodedata.normalize('NFKD', tige).encode('ascii', 'ignore').decode('ascii').lower()
    tige = re.sub(r'[^a-z0-9]+', '-', tige).strip('-')[:60].strip('-') or 'media'
    candidat, n = f'{tige}.{extension}', 2
    while candidat in pris:
        candidat, n = f'{tige}-{n}.{extension}', n + 1
    return candidat


class MediasView(SiteMixin, APIView):
    parser_classes = [MultiPartParser, FormParser]

    def get(self, request, pk):
        site = self.site(request, pk)
        return Response([media_json(m) for m in site.medias.all()])

    def post(self, request, pk):
        site = self.site(request, pk)
        fichier = request.FILES.get('fichier')
        if fichier is None:
            return erreur('type_refuse', 400, 'Envoyez un fichier (champ « fichier »).')
        if fichier.size > MAX_FICHIER:
            return erreur('trop_gros', 413, DETAILS['fichier_trop_gros'])
        contenu = fichier.read()
        mime = type_reel(contenu[:16])
        declare = (fichier.content_type or '').split(';')[0].strip().lower()
        declare = ALIAS.get(declare, declare)
        if mime is None or mime not in TYPES or (declare in TYPES and declare != mime):
            return erreur('type_refuse', 400)
        limite, extension = TYPES[mime]
        if len(contenu) > limite:
            return erreur('trop_gros', 400, DETAILS['fichier_trop_gros'])
        with transaction.atomic():
            Site.objects.select_for_update().get(pk=site.pk)
            taille = site.medias.aggregate(t=Sum('taille'))['t'] or 0
            if taille + len(contenu) > QUOTA_MEDIAS:
                return erreur('quota', 409, taille_medias=int(taille), quota_medias=QUOTA_MEDIAS)
            pris = set(site.medias.values_list('nom_publie', flat=True))
            media = MediaSite(site=site, nom=PurePosixPath((fichier.name or 'media').replace('\\', '/')).name[:255],
                              nom_publie=nom_normalise(fichier.name or '', extension, pris), mime=mime,
                              taille=len(contenu))
            try:
                storage_client.deposer(site.owner_email, media.chemin_storage, contenu, mime)
            except storage_client.StorageIndisponible:
                return erreur('stockage_indisponible', 502)
            media.save()
        return Response(media_json(media), status=201)


class MediaView(SiteMixin, APIView):
    def delete(self, request, pk, mid):
        site = self.site(request, pk)
        media = get_object_or_404(MediaSite, pk=mid, site=site)
        ref = f'media:{media.id}'
        chemins = [p.chemin for p in site.pages.all() if ref in p.html.lower() or ref in p.css.lower()]
        if chemins:
            return erreur('media_utilise', 409, chemins=chemins)
        try:
            storage_client.supprimer(site.owner_email, media.chemin_storage)
        except storage_client.StorageIndisponible:
            return erreur('stockage_indisponible', 502)
        media.delete()
        return Response(status=204)


class MediaContenuView(SiteMixin, APIView):
    def get(self, request, pk, mid):
        site = self.site(request, pk)
        media = get_object_or_404(MediaSite, pk=mid, site=site)
        try:
            octets, _ = storage_client.lire(site.owner_email, media.chemin_storage)
        except storage_client.StorageIndisponible:
            raise NotFound('Introuvable.') from None
        reponse = HttpResponse(octets, content_type=media.mime)
        reponse['Cache-Control'] = 'private, no-store'
        reponse['Content-Disposition'] = 'inline'
        reponse['X-Content-Type-Options'] = 'nosniff'
        return reponse


# ── GitHub et publication ───────────────────────────────────────────────────────

class GithubEtatView(SiteMixin, APIView):
    def get(self, request):
        self.proprietaire(request)
        try:
            etat = oauth_hub_client.statut(oauth_hub_client.jeton_keycloak(request),
                                           settings.OAUTH_HUB_SLUG_GITHUB)
        except oauth_hub_client.PasRelie as exc:
            return Response({'relie': False, 'compte': None, 'connect_url': exc.connect_url or None})
        except oauth_hub_client.OauthHubErreur as exc:
            return erreur(exc.code, 403 if exc.code == 'oauth_hub_non_autorise' else 502,
                          github_pages.DETAILS[exc.code])
        relie = bool(etat.get('connected'))
        compte = etat.get('account_label') if relie else None
        connect = etat.get('connect_url')
        return Response({'relie': relie, 'compte': compte if isinstance(compte, str) and compte else None,
                         'connect_url': connect if isinstance(connect, str) and connect else None})


class PublierView(SiteMixin, APIView):
    def post(self, request, pk):
        site = self.site(request, pk)
        try:
            r = github_pages.publier(site, oauth_hub_client.jeton_keycloak(request))
        except github_pages.ErreurPublication as exc:
            return Response(exc.corps(), status=exc.status)
        site.refresh_from_db()
        return Response({'site': site_json(site), 'commit': r.commit, 'fichiers': r.fichiers,
                         'inchanges': r.inchanges})


class AssistantView(SiteMixin, APIView):
    def post(self, request, pk):
        site = self.site(request, pk)
        medias = {str(i) for i in site.medias.values_list('id', flat=True)}
        try:
            return Response(pages_assistant.repondre(request.data, user_token=request.auth, medias_du_site=medias))
        except pages_assistant.RequeteInvalide as exc:
            return erreur('requete_invalide', 400, exc.detail)
        except lab_ai.LabAIError as exc:
            return Response(exc.as_dict(), status=exc.status)
