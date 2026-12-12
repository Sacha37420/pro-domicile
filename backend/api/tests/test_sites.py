"""Sites web publiés sur GitHub Pages (lot 19) : routes I1, accès, brouillon, médias.
Storage, oauth-hub et GitHub sont simulés : aucun appel réseau."""
import json
import uuid
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile

from api import oauth_hub_client, storage_client
from api.models import MediaSite, PageSite, Site

from .outils import ADMIN, PRO, ApiTestCase

PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 32
JPEG = b'\xff\xd8\xff\xe0' + b'\x00' * 32
PDF = b'%PDF-1.7\n' + b'\x00' * 32
MP4 = b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 32
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
CHAMPS_SITE = {'id', 'nom', 'depot', 'etat', 'pages_etat', 'url_publique', 'lien_activation', 'version',
               'publie_version', 'publie_le', 'dernier_commit', 'erreur', 'taille_medias', 'quota_medias',
               'cree_le', 'modifie_le'}


class FauxStorage:
    """Storage en mémoire : (propriétaire, chemin) → (octets, type)."""

    def __init__(self):
        self.fichiers = {}

    def deposer(self, owner, chemin, contenu, ct):
        self.fichiers[(owner, chemin)] = (contenu, ct)
        return chemin

    def lire(self, owner, chemin):
        if (owner, chemin) not in self.fichiers:
            raise storage_client.StorageIndisponible(storage_client.MSG_INTROUVABLE)
        return self.fichiers[(owner, chemin)]

    def supprimer(self, owner, chemin):
        self.fichiers.pop((owner, chemin), None)


class SitesTestCase(ApiTestCase):
    def setUp(self):
        self.storage = FauxStorage()
        for nom in ('deposer', 'lire', 'supprimer'):
            p = mock.patch.object(storage_client, nom, side_effect=getattr(self.storage, nom))
            p.start()
            self.addCleanup(p.stop)

    def creer_site(self, owner=PRO, nom='Mon site', depot='mon-site', **kw):
        return Site.objects.create(owner_email=owner, nom=nom, depot=depot, **kw)

    def media(self, site, contenu=PNG, nom='photo.png', mime='image/png'):
        m = MediaSite.objects.create(site=site, nom=nom, nom_publie=nom, mime=mime, taille=len(contenu))
        self.storage.deposer(site.owner_email, m.chemin_storage, contenu, mime)
        return m

    def envoyer(self, site, contenu=PNG, nom='photo.png', ct='image/png', client=None):
        f = SimpleUploadedFile(nom, contenu, content_type=ct)
        return (client or self.pro()).post(f'/api/sites/{site.id}/medias/', {'fichier': f}, format='multipart')

    def brouillon(self, site, pages=None, base=None, projet=None):
        pages = pages if pages is not None else [
            {'chemin': 'index.html', 'titre': 'Accueil', 'description': 'd', 'langue': 'fr',
             'html': '<h1 id="t">Bonjour</h1>', 'css': '#t{color:red}'}]
        return self.pro().put(f'/api/sites/{site.id}/brouillon/', {
            'base_version': site.version if base is None else base, 'projet': projet or {'pages': []},
            'pages': pages}, format='json')


class SitesRoutesTests(SitesTestCase):
    """Chaque route : refus sans jeton, jeton d'un autre client, compte hors groupe ; réponse du membre."""

    def test_toutes_les_routes_sont_derriere_les_deux_verrous(self):
        site = self.creer_site()
        m = self.media(site)
        routes = [
            ('GET', '/api/sites/', None, 200), ('POST', '/api/sites/', {'nom': 'B', 'depot': 'b'}, 201),
            ('GET', f'/api/sites/{site.id}/', None, 200), ('PATCH', f'/api/sites/{site.id}/', {'nom': 'X'}, 200),
            ('POST', f'/api/sites/{site.id}/assistant/', {}, 400),
            ('POST', f'/api/sites/{site.id}/publier/', {}, 400),
            ('PUT', f'/api/sites/{site.id}/brouillon/', {'base_version': 0, 'projet': {}, 'pages': [
                {'chemin': 'index.html', 'titre': '', 'description': '', 'langue': 'fr', 'html': '', 'css': ''}]}, 200),
            ('GET', f'/api/sites/{site.id}/medias/', None, 200),
            ('GET', f'/api/sites/{site.id}/medias/{m.id}/contenu/', None, 200),
            ('DELETE', f'/api/sites/{site.id}/medias/{m.id}/', None, 204),
            ('DELETE', f'/api/sites/{site.id}/', None, 204),
        ]
        for methode, url, data, attendu in routes:
            with self.subTest(f'{methode} {url}'):
                self.verifier_route(methode, url, data, attendu)
        with mock.patch.object(oauth_hub_client, 'statut', return_value={'connected': False, 'connect_url': 'u'}):
            self.verifier_route('GET', '/api/github/etat/')
        for methode, url in (('GET', '/api/ai-status/'),):
            r = self.anonyme().get(url)
            self.assertIn(r.status_code, (401, 403))
            self.assertEqual(self.hors_groupe().get(url).status_code, 403)
            self.assertEqual(self.autre_client().get(url).status_code, 403)

    def test_comptable_et_autre_professionnel_n_ont_aucun_acces(self):
        site = self.creer_site()
        m = self.media(site)
        urls = [f'/api/sites/{site.id}/', f'/api/sites/{site.id}/medias/',
                f'/api/sites/{site.id}/medias/{m.id}/contenu/']
        for url in urls:
            with self.subTest(url):
                self.assertEqual(self.comptable().get(url).status_code, 404)
                self.assertEqual(self.autre().get(url).status_code, 404)
                self.assertEqual(self.admin().get(url).status_code, 404)
        self.assertEqual(self.comptable().get('/api/sites/').status_code, 404)
        self.assertEqual(self.comptable().get('/api/github/etat/').status_code, 404)
        self.assertEqual(self.autre().get('/api/sites/').data, [])
        for methode, url in (('patch', f'/api/sites/{site.id}/'), ('delete', f'/api/sites/{site.id}/'),
                             ('put', f'/api/sites/{site.id}/brouillon/'), ('post', f'/api/sites/{site.id}/publier/'),
                             ('post', f'/api/sites/{site.id}/assistant/'),
                             ('delete', f'/api/sites/{site.id}/medias/{m.id}/')):
            with self.subTest(f'{methode} {url}'):
                self.assertEqual(getattr(self.comptable(), methode)(url, {}, format='json').status_code, 404)
                self.assertEqual(getattr(self.autre(), methode)(url, {}, format='json').status_code, 404)
        self.assertEqual(self.comptable().post('/api/sites/', {'nom': 'x', 'depot': 'x'}, format='json').status_code, 404)
        self.assertTrue(Site.objects.filter(pk=site.pk).exists())
        self.assertTrue(MediaSite.objects.filter(pk=m.pk).exists())

    def test_identifiant_inconnu_ou_mal_forme(self):
        self.assertEqual(self.pro().get(f'/api/sites/{uuid.uuid4()}/').status_code, 404)
        self.assertEqual(self.pro().get('/api/sites/123/').status_code, 404)


class SitesCrudTests(SitesTestCase):
    def test_liste_vide(self):
        self.assertEqual(self.pro().get('/api/sites/').data, [])

    def test_creation_et_forme_de_site(self):
        r = self.pro().post('/api/sites/', {'nom': ' Mon salon ', 'depot': 'mon-salon'}, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(set(r.data), CHAMPS_SITE)
        self.assertEqual((r.data['nom'], r.data['etat'], r.data['pages_etat'], r.data['version']),
                         ('Mon salon', 'brouillon', 'inconnu', 0))
        self.assertEqual((r.data['taille_medias'], r.data['quota_medias']), (0, 60 * 1024 * 1024))
        self.assertIsNone(r.data['url_publique'])
        self.assertEqual(Site.objects.get().owner_email, PRO)
        self.assertEqual([s['id'] for s in self.pro().get('/api/sites/').data], [r.data['id']])

    def test_creation_refusee(self):
        for data, code in (({'nom': '', 'depot': 'a'}, 'nom_invalide'), ({'nom': 'x' * 81, 'depot': 'a'}, 'nom_invalide'),
                           ({'nom': 'A', 'depot': 'Mon-Site'}, 'depot_invalide'),
                           ({'nom': 'A', 'depot': '-a'}, 'depot_invalide'),
                           ({'nom': 'A', 'depot': 'a.github.io'}, 'depot_invalide'),
                           ({'nom': 'A', 'depot': 'a' * 64}, 'depot_invalide'), ({'nom': 'A'}, 'depot_invalide')):
            with self.subTest(data):
                r = self.pro().post('/api/sites/', data, format='json')
                self.assertEqual((r.status_code, r.data['code']), (400, code))
                self.assertTrue(r.data['detail'])

    def test_depot_pris_par_professionnel(self):
        self.creer_site()
        r = self.pro().post('/api/sites/', {'nom': 'B', 'depot': 'mon-site'}, format='json')
        self.assertEqual((r.status_code, r.data['code']), (409, 'depot_pris'))
        # Un autre professionnel peut avoir le même nom de dépôt (dans son compte GitHub).
        self.assertEqual(self.autre().post('/api/sites/', {'nom': 'B', 'depot': 'mon-site'}, format='json').status_code, 201)

    def test_lecture_d_un_site_neuf(self):
        site = self.creer_site()
        r = self.pro().get(f'/api/sites/{site.id}/')
        self.assertEqual(r.data['projet'], None)
        self.assertEqual(r.data['pages'], [{'chemin': 'index.html', 'titre': 'Mon site', 'description': '',
                                            'langue': 'fr'}])
        self.assertEqual(set(r.data['site']), CHAMPS_SITE)

    def test_patch_nom_et_depot(self):
        site = self.creer_site()
        r = self.pro().patch(f'/api/sites/{site.id}/', {'nom': 'Nouveau', 'depot': 'nouveau'}, format='json')
        self.assertEqual((r.status_code, r.data['nom'], r.data['depot']), (200, 'Nouveau', 'nouveau'))
        self.assertEqual(self.pro().patch(f'/api/sites/{site.id}/', {'nom': ''}, format='json').data['code'],
                         'nom_invalide')
        self.creer_site(depot='autre')
        self.assertEqual(self.pro().patch(f'/api/sites/{site.id}/', {'depot': 'autre'}, format='json').data['code'],
                         'depot_pris')

    def test_depot_fige_une_fois_publie(self):
        site = self.creer_site(publie_version=1, etat='publie')
        r = self.pro().patch(f'/api/sites/{site.id}/', {'depot': 'autre'}, format='json')
        self.assertEqual((r.status_code, r.data['code']), (400, 'depot_fige'))
        # Le même nom est accepté (rien ne change).
        self.assertEqual(self.pro().patch(f'/api/sites/{site.id}/', {'depot': 'mon-site', 'nom': 'Z'},
                                          format='json').status_code, 200)

    def test_suppression_retire_brouillon_et_medias(self):
        site = self.creer_site()
        m = self.media(site)
        PageSite.objects.create(site=site, chemin='index.html', html='<p>x</p>')
        self.assertEqual(self.pro().delete(f'/api/sites/{site.id}/').status_code, 204)
        self.assertFalse(Site.objects.exists())
        self.assertFalse(PageSite.objects.exists())
        self.assertNotIn((PRO, m.chemin_storage), self.storage.fichiers)


class BrouillonTests(SitesTestCase):
    def test_enregistrement(self):
        site = self.creer_site()
        r = self.brouillon(site, projet={'pages': [{'id': 'p1'}]})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['site']['version'], 1)
        self.assertEqual(r.data['nettoye'], [])
        lu = self.pro().get(f'/api/sites/{site.id}/').data
        self.assertEqual(lu['projet'], {'pages': [{'id': 'p1'}]})
        self.assertEqual(lu['pages'], [{'chemin': 'index.html', 'titre': 'Accueil', 'description': 'd',
                                        'langue': 'fr'}])

    def test_nettoyage_rendu_par_page(self):
        site = self.creer_site()
        r = self.brouillon(site, pages=[
            {'chemin': 'index.html', 'titre': '', 'description': '', 'langue': 'fr',
             'html': '<p onclick="x()">a</p><script>alert(1)</script>', 'css': '@import url(x.css); p{color:red}'},
            {'chemin': 'tarifs.html', 'titre': 'Tarifs', 'description': '', 'langue': 'fr', 'html': '<p>ok</p>', 'css': ''}])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['nettoye'], [{'chemin': 'index.html',
                                              'retire': ['attribut onclick', '<script>', 'css : @import']}])
        page = PageSite.objects.get(site=site, chemin='index.html')
        self.assertEqual(page.html, '<p>a</p>')
        self.assertNotIn('@import', page.css)

    def test_conflit_de_version(self):
        site = self.creer_site()
        self.brouillon(site)
        r = self.brouillon(site, base=0)
        self.assertEqual((r.status_code, r.data['code'], r.data['version']), (409, 'version', 1))

    def test_refus(self):
        site = self.creer_site()
        p = {'chemin': 'index.html', 'titre': '', 'description': '', 'langue': 'fr', 'html': '', 'css': ''}
        cas = [
            ([{**p, 'chemin': 'tarifs.html'}], 'sans_index', None),
            ([p, {**p, 'chemin': '../x.html'}], 'page_invalide', '../x.html'),
            ([p, p], 'page_invalide', 'index.html'),
            ([{**p, 'titre': 'x' * 121}], 'page_invalide', 'index.html'),
            ([{**p, 'langue': 'fr"><script>'}], 'page_invalide', 'index.html'),
            ([{**p, 'html': 'x' * (1024 * 1024 + 1)}], 'trop_gros', 'index.html'),
            ([{**p, 'css': 'x' * (300 * 1024 + 1)}], 'trop_gros', 'index.html'),
            ([p] + [{**p, 'chemin': f'p{i}.html'} for i in range(30)], 'trop_gros', None),
            ([{**p, 'html': f'<img src="media:{uuid.uuid4()}">'}], 'media_inconnu', 'index.html'),
        ]
        for pages, code, chemin in cas:
            with self.subTest(code):
                r = self.brouillon(site, pages=pages)
                self.assertEqual((r.status_code, r.data['code']), (400, code))
                self.assertEqual(r.data.get('chemin'), chemin)
        r = self.brouillon(site, projet={'x': 'y' * (5 * 1024 * 1024)})
        self.assertEqual(r.data['code'], 'trop_gros')
        self.assertEqual(Site.objects.get().version, 0)

    def test_media_d_un_autre_site_refuse(self):
        site, autre = self.creer_site(), self.creer_site(depot='autre')
        m = self.media(autre)
        r = self.brouillon(site, pages=[{'chemin': 'index.html', 'titre': '', 'description': '', 'langue': 'fr',
                                         'html': f'<img src="media:{m.id}">', 'css': ''}])
        self.assertEqual(r.data['code'], 'media_inconnu')

    def test_site_publie_passe_a_republier(self):
        site = self.creer_site(etat='publie', publie_version=0)
        self.assertEqual(self.brouillon(site).data['site']['etat'], 'a_republier')

    def test_pages_retirees_supprimees(self):
        site = self.creer_site()
        p = {'chemin': 'index.html', 'titre': '', 'description': '', 'langue': 'fr', 'html': '', 'css': ''}
        self.brouillon(site, pages=[p, {**p, 'chemin': 'tarifs.html'}])
        site.refresh_from_db()
        self.brouillon(site, pages=[p])
        self.assertEqual(list(PageSite.objects.values_list('chemin', flat=True)), ['index.html'])


class MediasTests(SitesTestCase):
    def test_envoi_et_lecture(self):
        site = self.creer_site()
        r = self.envoyer(site, nom="Photo d'été.PNG")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(set(r.data), {'id', 'nom', 'nom_publie', 'mime', 'taille', 'ref', 'cree_le'})
        self.assertEqual((r.data['nom'], r.data['nom_publie'], r.data['mime'], r.data['taille']),
                         ("Photo d'été.PNG", 'assets/photo-d-ete.png', 'image/png', len(PNG)))
        self.assertEqual(r.data['ref'], f"media:{r.data['id']}")
        self.assertIn((PRO, f"sites/{site.id}/{r.data['id']}"), self.storage.fichiers)
        self.assertEqual(len(self.pro().get(f'/api/sites/{site.id}/medias/').data), 1)
        c = self.pro().get(f"/api/sites/{site.id}/medias/{r.data['id']}/contenu/")
        self.assertEqual(c.status_code, 200)
        self.assertEqual(c.content, PNG)
        self.assertEqual(c['Content-Type'], 'image/png')
        self.assertEqual(c['Cache-Control'], 'private, no-store')
        self.assertEqual(c['Content-Disposition'], 'inline')
        self.assertEqual(c['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(self.pro().get(f'/api/sites/{site.id}/').data['site']['taille_medias'], len(PNG))

    def test_collision_de_nom_suffixee(self):
        site = self.creer_site()
        noms = [self.envoyer(site, nom='photo.png').data['nom_publie'] for _ in range(3)]
        self.assertEqual(noms, ['assets/photo.png', 'assets/photo-2.png', 'assets/photo-3.png'])
        self.assertEqual(self.envoyer(site, JPEG, nom='!!!.jpg', ct='image/jpeg').data['nom_publie'], 'assets/media.jpg')

    def test_types_par_les_octets(self):
        site = self.creer_site()
        for contenu, ct, attendu in ((PDF, 'application/pdf', 'application/pdf'), (MP4, 'video/mp4', 'video/mp4'),
                                     (JPEG, 'image/jpg', 'image/jpeg'), (PNG, 'application/octet-stream', 'image/png')):
            with self.subTest(ct):
                r = self.envoyer(site, contenu, 'f', ct)
                self.assertEqual((r.status_code, r.data['mime']), (201, attendu))

    def test_types_refuses(self):
        site = self.creer_site()
        for contenu, nom, ct in ((SVG, 'a.svg', 'image/svg+xml'), (SVG, 'a.png', 'image/png'),
                                 (b'<html><script>', 'a.html', 'text/html'), (PNG, 'a.jpg', 'image/jpeg'),
                                 (b'MZ\x90\x00', 'a.exe', 'application/octet-stream')):
            with self.subTest(nom):
                r = self.envoyer(site, contenu, nom, ct)
                self.assertEqual((r.status_code, r.data['code']), (400, 'type_refuse'))
        r = self.pro().post(f'/api/sites/{site.id}/medias/', {}, format='multipart')
        self.assertEqual(r.data['code'], 'type_refuse')
        self.assertFalse(MediaSite.objects.exists())

    def test_tailles(self):
        site = self.creer_site()
        r = self.envoyer(site, PNG + b'\x00' * (5 * 1024 * 1024))
        self.assertEqual((r.status_code, r.data['code']), (400, 'trop_gros'))
        r = self.envoyer(site, MP4 + b'\x00' * (25 * 1024 * 1024), 'v.mp4', 'video/mp4')
        self.assertEqual(r.status_code, 413)

    def test_quota(self):
        site = self.creer_site()
        MediaSite.objects.create(site=site, nom='gros', nom_publie='gros.mp4', mime='video/mp4',
                                 taille=60 * 1024 * 1024 - 10)
        r = self.envoyer(site)
        self.assertEqual((r.status_code, r.data['code'], r.data['quota_medias']), (409, 'quota', 60 * 1024 * 1024))
        self.assertEqual(r.data['taille_medias'], 60 * 1024 * 1024 - 10)

    def test_suppression_refusee_si_utilise(self):
        site = self.creer_site()
        m = self.media(site)
        PageSite.objects.create(site=site, chemin='tarifs.html', css=f'.a{{background:url("media:{m.id}")}}')
        r = self.pro().delete(f'/api/sites/{site.id}/medias/{m.id}/')
        self.assertEqual((r.status_code, r.data['code'], r.data['chemins']), (409, 'media_utilise', ['tarifs.html']))
        PageSite.objects.all().delete()
        self.assertEqual(self.pro().delete(f'/api/sites/{site.id}/medias/{m.id}/').status_code, 204)
        self.assertEqual(self.storage.fichiers, {})
        self.assertEqual(self.pro().get(f'/api/sites/{site.id}/medias/{m.id}/contenu/').status_code, 404)

    def test_stockage_indisponible(self):
        site = self.creer_site()
        with mock.patch.object(storage_client, 'deposer',
                               side_effect=storage_client.StorageIndisponible(storage_client.MSG_INDISPONIBLE)):
            r = self.envoyer(site)
        self.assertEqual((r.status_code, r.data['code']), (502, 'stockage_indisponible'))
        self.assertFalse(MediaSite.objects.exists())


class GithubEtatTests(SitesTestCase):
    def test_relie(self):
        with mock.patch.object(oauth_hub_client, 'statut', return_value={
                'connected': True, 'account_label': 'marie', 'connect_url': 'https://hub/providers?connect=github-pages',
                'scope': 'read:user public_repo'}) as statut:
            r = self.pro().get('/api/github/etat/')
        self.assertEqual(r.data, {'relie': True, 'compte': 'marie',
                                  'connect_url': 'https://hub/providers?connect=github-pages'})
        self.assertEqual(statut.call_args.args[1], 'github-pages')

    def test_non_relie(self):
        with mock.patch.object(oauth_hub_client, 'statut', return_value={
                'connected': False, 'account_label': '', 'connect_url': 'https://hub/c'}):
            r = self.pro().get('/api/github/etat/')
        self.assertEqual(r.data, {'relie': False, 'compte': None, 'connect_url': 'https://hub/c'})

    def test_oauth_hub_en_erreur(self):
        for exc, statut, code in (
                (oauth_hub_client.OauthHubErreur('x'), 502, 'oauth_hub_indisponible'),
                (oauth_hub_client.OauthHubErreur('x', 'oauth_hub_non_autorise'), 403, 'oauth_hub_non_autorise')):
            with self.subTest(code), mock.patch.object(oauth_hub_client, 'statut', side_effect=exc):
                r = self.pro().get('/api/github/etat/')
                self.assertEqual((r.status_code, r.data['code']), (statut, code))

    def test_client_oauth_hub_reel_code_403(self):
        """Le vrai client : 403 d'oauth-hub ⇒ `oauth_hub_non_autorise`, jamais l'URL ni le jeton."""
        class R:
            status_code = 403
        with mock.patch.object(oauth_hub_client.requests, 'get', return_value=R()) as get:
            r = self.pro().get('/api/github/etat/')
        self.assertEqual((r.status_code, r.data['code']), (403, 'oauth_hub_non_autorise'))
        self.assertIn('/api/providers/github-pages/status/', get.call_args.args[0])
        self.assertFalse(get.call_args.kwargs['allow_redirects'])
        self.assertNotIn('Bearer', json.dumps(r.data))
