"""Publication d'un site sur GitHub Pages (I2) avec un faux GitHub (Git Data API simulée),
un faux oauth-hub et un faux storage : aucun appel réseau."""
import base64
import json
from datetime import timedelta
from unittest import mock

import requests
from django.utils import timezone

from api import oauth_hub_client
from api.models import PageSite, Site
from api.services import github_pages
from api.services.github_pages import blob_sha

from .test_sites import PNG, SitesTestCase

JETON_GH = 'gho_SECRET-JETON-GITHUB-123'
API = 'https://api.github.com'


class Rep:
    def __init__(self, status, corps=None):
        self.status_code = status
        self._corps = corps
        self.content = b'' if corps is None else json.dumps(corps).encode()

    def json(self):
        if self._corps is None:
            raise ValueError
        return self._corps


class FauxGitHub:
    """Un compte GitHub en mémoire : dépôts, objets git, branche, Pages."""

    def __init__(self, login='Marie-Dupont'):
        self.login = login
        self.repos = {}
        self.blobs = {}
        self.trees = {}
        self.commits = {}
        self.appels = []
        self.pages_get = 404
        self.pages_post = 201
        self.echecs = {}          # (méthode, fragment de chemin) → statut ou exception
        self.ref_404 = 0          # nombre de lectures de branche à 404 juste après la création
        self.horloge = None       # fonction appelée à chaque requête (faux temps qui passe)

    def depot(self, nom, fichiers, private=False, owner=None):
        for contenu in fichiers.values():
            self.blobs[blob_sha(contenu)] = contenu
        arbre = f'arbre-{len(self.trees)}'
        self.trees[arbre] = {p: blob_sha(c) for p, c in fichiers.items()}
        commit = f'commit-{len(self.commits)}'
        self.commits[commit] = arbre
        self.repos[nom] = {'id': 1000 + len(self.repos) + len(self.commits), 'name': nom, 'private': private, 'owner': {'login': owner or self.login},
                           'default_branch': 'main', 'head': commit}

    def fichiers(self, nom):
        arbre = self.trees[self.commits[self.repos[nom]['head']]]
        return {p: self.blobs[s] for p, s in arbre.items()}

    def __call__(self, methode, url, headers=None, json=None, timeout=None, allow_redirects=True):
        assert url.startswith(API), url
        assert allow_redirects is False
        assert headers['Authorization'] == f'Bearer {JETON_GH}'
        assert 0 < timeout <= 15
        chemin = url[len(API):]
        self.appels.append((methode, chemin, json))
        if self.horloge:
            self.horloge(methode, chemin)
        for (m, fragment), echec in self.echecs.items():
            if m == methode and fragment in chemin:
                if isinstance(echec, Exception):
                    raise echec
                return Rep(echec, {'message': 'non'})
        return self.repondre(methode, chemin, json)

    def repondre(self, methode, chemin, corps):  # noqa: C901 — un aiguilleur de faux serveur
        if chemin == '/user':
            return Rep(200, {'login': self.login})
        if methode == 'POST' and chemin == '/user/repos':
            if corps['name'] in self.repos:
                return Rep(422, {'message': 'name already exists'})
            self.depot(corps['name'], {'README.md': b'# depot\n'})
            self.repo_cree = corps
            return Rep(201, self._repo(corps['name']))
        parties = chemin.split('?')[0].split('/')
        if parties[1] != 'repos' or parties[2] != self.login:
            return Rep(404, {})
        nom = parties[3]
        if nom not in self.repos:
            return Rep(404, {'message': 'Not Found'})
        reste = '/'.join(parties[4:])
        repo = self.repos[nom]
        if reste == '':
            return Rep(200, self._repo(nom))
        if reste == 'git/ref/heads/main':
            if self.ref_404:
                self.ref_404 -= 1
                return Rep(404, {})
            return Rep(200, {'object': {'sha': repo['head']}})
        if reste.startswith('git/commits/') and methode == 'GET':
            return Rep(200, {'tree': {'sha': self.commits[parties[-1]]}})
        if reste.startswith('git/trees/') and methode == 'GET':
            arbre = self.trees[parties[-1]]
            return Rep(200, {'truncated': False, 'tree': [{'path': p, 'type': 'blob', 'sha': s, 'mode': '100644'}
                                                          for p, s in arbre.items()]
                             + [{'path': 'assets', 'type': 'tree', 'sha': 'x'}]})
        if reste.startswith('git/blobs/') and methode == 'GET':
            return Rep(200, {'content': base64.b64encode(self.blobs[parties[-1]]).decode(), 'encoding': 'base64'})
        if reste == 'git/blobs' and methode == 'POST':
            octets = base64.b64decode(corps['content'])
            self.blobs[blob_sha(octets)] = octets
            return Rep(201, {'sha': blob_sha(octets)})
        if reste == 'git/trees' and methode == 'POST':
            arbre = dict(self.trees[corps['base_tree']])
            for e in corps['tree']:
                if e['sha'] is None:
                    arbre.pop(e['path'], None)
                else:
                    arbre[e['path']] = e['sha']
            sha = f'arbre-{len(self.trees)}'
            self.trees[sha] = arbre
            return Rep(201, {'sha': sha})
        if reste == 'git/commits' and methode == 'POST':
            assert corps['parents'] == [repo['head']]
            sha = f'commit-{len(self.commits)}'
            self.commits[sha] = corps['tree']
            return Rep(201, {'sha': sha})
        if reste == 'git/refs/heads/main' and methode == 'PATCH':
            assert corps['force'] is False
            repo['head'] = corps['sha']
            return Rep(200, {'object': {'sha': corps['sha']}})
        if reste == 'pages' and methode == 'GET':
            return Rep(self.pages_get, {'status': 'built'} if self.pages_get == 200 else {})
        if reste == 'pages' and methode == 'POST':
            self.pages_corps = corps
            if self.pages_post == 201:
                self.pages_get = 200
            return Rep(self.pages_post, {})
        raise AssertionError(f'appel inattendu : {methode} {chemin}')

    def _repo(self, nom):
        r = self.repos[nom]
        return {k: v for k, v in r.items() if k != 'head'}

    def ecritures(self):
        return [(m, c) for m, c, _ in self.appels if m != 'GET']


class PublicationTests(SitesTestCase):
    def setUp(self):
        super().setUp()
        self.gh = FauxGitHub()
        p = mock.patch.object(github_pages.requests, 'request', side_effect=self.gh)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(github_pages.time, 'sleep')
        p.start()
        self.addCleanup(p.stop)
        self.amont = mock.patch.object(oauth_hub_client, 'jeton_amont', return_value=JETON_GH)
        self.jeton_amont = self.amont.start()
        self.addCleanup(self.amont.stop)
        self.site = self.creer_site(nom='Salon Marie', depot='salon-marie')
        self.photo = self.media(self.site)
        self.ecrire_pages()

    def ecrire_pages(self, accueil='<h1 id="t" data-gjs-type="text">Bienvenue</h1>', version=None):
        PageSite.objects.update_or_create(site=self.site, chemin='index.html', defaults={
            'titre': 'Accueil <Marie>', 'description': 'Soins "à domicile"', 'langue': 'fr', 'ordre': 0,
            'html': accueil + f'<img id="p" src="media:{self.photo.id}" alt="Photo"><a href="tarifs.html">Tarifs</a>',
            'css': f'#t{{color:red}} #p{{background:url("media:{self.photo.id}")}}'})
        PageSite.objects.update_or_create(site=self.site, chemin='tarifs.html', defaults={
            'titre': 'Tarifs', 'description': '', 'langue': 'en', 'ordre': 1, 'html': '<p>Prix</p>', 'css': ''})
        Site.objects.filter(pk=self.site.pk).update(version=version if version is not None else self.site.version + 1)
        self.site.refresh_from_db()

    def publier(self):
        return self.pro().post(f'/api/sites/{self.site.id}/publier/', {}, format='json')

    # ── Premier envoi ──
    def test_premiere_publication_cree_le_depot_et_un_seul_commit(self):
        r = self.publier()
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.gh.repo_cree, {'name': 'salon-marie', 'private': False, 'auto_init': True,
                                             'description': 'Site « Salon Marie », publié depuis Pro à domicile.'})
        ecritures = self.gh.ecritures()
        self.assertEqual(sum(1 for m, c in ecritures if c.endswith('/git/commits')), 1)
        self.assertEqual(sum(1 for m, c in ecritures if m == 'PATCH'), 1)
        self.assertEqual(ecritures[-2], ('PATCH', '/repos/Marie-Dupont/salon-marie/git/refs/heads/main'))
        self.assertEqual(ecritures[-1], ('POST', '/repos/Marie-Dupont/salon-marie/pages'))
        self.assertEqual(self.gh.pages_corps, {'source': {'branch': 'main', 'path': '/'}})
        fichiers = self.gh.fichiers('salon-marie')
        self.assertEqual(set(fichiers), {'README.md', 'index.html', 'tarifs.html', 'assets/photo.png', '.nojekyll',
                                         '.pro-domicile-site.json'})
        self.assertEqual(fichiers['assets/photo.png'], PNG)
        self.assertEqual(json.loads(fichiers['.pro-domicile-site.json']),
                         {'app': 'pro-domicile', 'site_id': str(self.site.id), 'version': self.site.version})
        self.assertEqual((r.data['fichiers'], r.data['inchanges']), (5, 0))
        self.assertEqual(r.data['commit'], self.gh.repos['salon-marie']['head'])
        s = r.data['site']
        self.assertEqual((s['etat'], s['pages_etat'], s['publie_version'], s['dernier_commit']),
                         ('publie', 'actif', self.site.version, r.data['commit']))
        self.assertEqual(s['url_publique'], 'https://marie-dupont.github.io/salon-marie/')
        self.assertIsNone(s['lien_activation'])
        self.assertIsNone(s['erreur'])
        self.assertIsNotNone(s['publie_le'])
        self.jeton_amont.assert_called_once()
        self.assertEqual(self.jeton_amont.call_args.args[1], 'github-pages')
        self.assertTrue(self.jeton_amont.call_args.args[0])   # jeton Keycloak de la requête

    def test_documents_complets_et_medias_en_relatif(self):
        self.publier()
        index = self.gh.fichiers('salon-marie')['index.html'].decode()
        self.assertTrue(index.startswith('<!DOCTYPE html>\n<html lang="fr">'))
        for attendu in ('<meta charset="utf-8">', '<meta name="viewport" content="width=device-width, initial-scale=1">',
                        '<title>Accueil &lt;Marie&gt;</title>',
                        '<meta name="description" content="Soins &quot;à domicile&quot;">',
                        '<style>\n#t{color: red}', 'src="assets/photo.png"', 'url("assets/photo.png")',
                        '<a href="tarifs.html">Tarifs</a>'):
            self.assertIn(attendu, index)
        self.assertNotIn('media:', index)
        self.assertNotIn('data-gjs', index)
        self.assertIn('<html lang="en">', self.gh.fichiers('salon-marie')['tarifs.html'].decode())

    def test_medias_non_references_non_publies(self):
        self.media(self.site, nom='inutile.png')
        self.publier()
        self.assertNotIn('assets/inutile.png', self.gh.fichiers('salon-marie'))

    # ── Republication ──
    def test_fichiers_inchanges_non_renvoyes(self):
        premier = self.publier().data['commit']
        self.gh.appels.clear()
        r = self.publier()   # rien n'a changé : aucun blob, aucun commit
        self.assertEqual((r.status_code, r.data['commit'], r.data['fichiers'], r.data['inchanges']),
                         (200, premier, 0, 5))
        self.assertEqual([m for m, c in self.gh.ecritures()], [])
        self.ecrire_pages(accueil='<h1 id="t">Bienvenue chez Marie</h1>')
        self.gh.appels.clear()
        r = self.publier()
        blobs = [j for m, c, j in self.gh.appels if c.endswith('/git/blobs') and m == 'POST']
        envoyes = sorted(base64.b64decode(b['content'])[:15] for b in blobs)
        self.assertEqual(len(blobs), 2)   # la page modifiée et le marqueur (version)
        self.assertEqual((r.data['fichiers'], r.data['inchanges']), (2, 3))
        self.assertTrue(any(e.startswith(b'<!DOCTYPE') for e in envoyes))
        self.assertIn('Bienvenue chez Marie', self.gh.fichiers('salon-marie')['index.html'].decode())

    def test_fichiers_retires_supprimes_sauf_readme_licence_cname(self):
        self.gh.depot('salon-marie', {
            'README.md': b'# moi\n', 'LICENSE': b'MIT', 'CNAME': b'www.exemple.fr', 'ancienne.html': b'<p>vieux</p>',
            'assets/vieux.png': PNG + b'v',
            '.pro-domicile-site.json': json.dumps({'app': 'pro-domicile', 'site_id': str(self.site.id)}).encode()})
        r = self.publier()
        self.assertEqual(r.status_code, 200, r.data)
        self.assertNotIn('salon-marie', getattr(self.gh, 'repo_cree', {}).get('name', ''))
        fichiers = self.gh.fichiers('salon-marie')
        self.assertEqual(set(fichiers), {'README.md', 'LICENSE', 'CNAME', 'index.html', 'tarifs.html',
                                         'assets/photo.png', '.nojekyll', '.pro-domicile-site.json'})
        arbre = next(j for m, c, j in self.gh.appels if m == 'POST' and c.endswith('/git/trees'))
        self.assertEqual(sorted(e['path'] for e in arbre['tree'] if e['sha'] is None), ['ancienne.html', 'assets/vieux.png'])

    def test_brouillon_modifie_pendant_la_publication_reste_a_republier(self):
        def horloge(methode, chemin):
            if chemin.endswith('/git/refs/heads/main') and methode == 'PATCH':
                Site.objects.filter(pk=self.site.pk).update(version=self.site.version + 1)
        self.gh.horloge = horloge
        r = self.publier()
        self.assertEqual((r.data['site']['etat'], r.data['site']['publie_version']), ('a_republier', self.site.version))

    def test_depot_cree_puis_premier_commit_en_echec_reste_le_notre(self):
        self.gh.echecs[('PATCH', '/git/refs')] = 500
        self.assertEqual(self.publier().status_code, 502)
        self.assertEqual(set(self.gh.fichiers('salon-marie')), {'README.md'})   # sans marqueur
        self.gh.echecs = {}
        r = self.publier()
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIn('.pro-domicile-site.json', self.gh.fichiers('salon-marie'))
        # Un autre dépôt du même nom (supprimé puis recréé à la main) n'est plus le nôtre.
        self.gh.repos.clear()
        self.gh.depot('salon-marie', {'README.md': b'x'})
        self.assertEqual(self.publier().data['code'], 'depot_etranger')

    def test_depot_tout_juste_cree_lent_a_exposer_sa_branche(self):
        self.gh.ref_404 = 2
        self.assertEqual(self.publier().status_code, 200)

    # ── Dépôt étranger ──
    def test_depot_etranger_refuse(self):
        cas = {
            'sans marqueur': ({'README.md': b'x', 'index.html': b'<p>moi</p>'}, {}),
            'autre site': ({'.pro-domicile-site.json': json.dumps(
                {'app': 'pro-domicile', 'site_id': '00000000-0000-0000-0000-000000000000'}).encode()}, {}),
            'marqueur illisible': ({'.pro-domicile-site.json': b'\xff{'}, {}),
            'privé': ({'.pro-domicile-site.json': json.dumps(
                {'app': 'pro-domicile', 'site_id': str(self.site.id)}).encode()}, {'private': True}),
        }
        for nom, (fichiers, kw) in cas.items():
            with self.subTest(nom):
                self.gh.repos.clear()
                self.gh.appels.clear()
                self.gh.depot('salon-marie', fichiers, **kw)
                avant = self.gh.fichiers('salon-marie')
                r = self.publier()
                self.assertEqual((r.status_code, r.data['code']), (409, 'depot_etranger'))
                self.assertEqual(self.gh.ecritures(), [])
                self.assertEqual(self.gh.fichiers('salon-marie'), avant)
        self.site.refresh_from_db()
        self.assertEqual((self.site.etat, self.site.erreur['code']), ('erreur', 'depot_etranger'))

    def test_nom_pris_par_un_depot_invisible(self):
        with mock.patch.object(self.gh, 'repondre', side_effect=lambda m, c, j: (
                Rep(200, {'login': 'Marie-Dupont'}) if c == '/user' else Rep(404, {}) if m == 'GET' else Rep(422, {'message': 'name already exists'}))):
            r = self.publier()
        self.assertEqual((r.status_code, r.data['code']), (409, 'depot_etranger'))

    def test_depot_renomme_redirige(self):
        self.gh.echecs[('GET', '/repos/Marie-Dupont/salon-marie')] = 301
        r = self.publier()
        self.assertEqual((r.status_code, r.data['code']), (409, 'depot_etranger'))

    # ── Pages ──
    def test_pages_refuse_par_github_a_activer(self):
        for statut in (403, 404, 422):
            with self.subTest(statut):
                self.gh.repos.clear()
                self.gh.pages_get, self.gh.pages_post = 404, statut
                Site.objects.filter(pk=self.site.pk).update(version=self.site.version + 1)
                r = self.publier()
                self.assertEqual(r.status_code, 200)
                s = r.data['site']
                self.assertEqual((s['etat'], s['pages_etat']), ('publie', 'a_activer'))
                self.assertEqual(s['lien_activation'], 'https://github.com/Marie-Dupont/salon-marie/settings/pages')
                self.assertEqual(s['url_publique'], 'https://marie-dupont.github.io/salon-marie/')

    def test_pages_deja_actif_ou_409(self):
        self.gh.pages_get = 200
        self.assertEqual(self.publier().data['site']['pages_etat'], 'actif')
        self.assertFalse(any(m == 'POST' and c.endswith('/pages') for m, c, _ in self.gh.appels))
        self.gh.pages_get, self.gh.pages_post = 404, 409
        self.ecrire_pages(accueil='<h1>b</h1>')
        self.assertEqual(self.publier().data['site']['pages_etat'], 'actif')

    def test_pages_en_panne_ne_fait_pas_echouer(self):
        self.gh.echecs[('GET', '/pages')] = requests.ConnectionError(f'{API}/x?access_token={JETON_GH}')
        r = self.publier()
        self.assertEqual((r.status_code, r.data['site']['pages_etat']), (200, 'a_activer'))

    # ── Budget et erreurs ──
    def test_budget_depasse_avant_le_commit_rien_n_est_publie(self):
        temps = [1000.0]

        def horloge(methode, chemin):
            if chemin.endswith('/git/blobs') and methode == 'POST':
                temps[0] += 100      # l'envoi d'un média traîne
        self.gh.horloge = horloge
        with mock.patch.object(github_pages.time, 'monotonic', side_effect=lambda: temps[0]):
            r = self.publier()
        self.assertEqual((r.status_code, r.data['code']), (504, 'github_lent'))
        self.assertFalse(any(m == 'PATCH' for m, c in self.gh.ecritures()))
        self.assertFalse(any(c.endswith('/git/commits') for m, c in self.gh.ecritures()))
        self.assertEqual(set(self.gh.fichiers('salon-marie')), {'README.md'})

    def test_delai_d_un_appel_rend_504(self):
        self.gh.echecs[('POST', '/git/commits')] = requests.Timeout('trop lent')
        r = self.publier()
        self.assertEqual((r.status_code, r.data['code']), (504, 'github_lent'))
        self.assertEqual(set(self.gh.fichiers('salon-marie')), {'README.md'})

    def test_erreurs_github(self):
        for echec, statut in ((500, 500), (requests.ConnectionError(f'https://api.github.com/?t={JETON_GH}'), 0)):
            with self.subTest(statut):
                self.gh.echecs = {('POST', '/git/trees'): echec}
                r = self.publier()
                self.assertEqual((r.status_code, r.data['code'], r.data.get('statut')), (502, 'github_erreur', statut), r.data)
                self.assertEqual(r.data['detail'], github_pages.DETAILS['github_erreur'])
                self.assertNotIn('api.github.com', json.dumps(r.data))

    def test_github_non_relie(self):
        self.jeton_amont.side_effect = oauth_hub_client.PasRelie('https://hub/providers?connect=github-pages')
        r = self.publier()
        self.assertEqual((r.status_code, r.data['code'], r.data['connect_url']),
                         (409, 'github_non_relie', 'https://hub/providers?connect=github-pages'))
        self.assertEqual(self.gh.appels, [])
        self.site.refresh_from_db()
        self.assertEqual(self.site.erreur, {'code': 'github_non_relie', 'detail': github_pages.DETAILS['github_non_relie']})
        self.assertEqual(self.pro().get(f'/api/sites/{self.site.id}/').data['site']['erreur']['code'], 'github_non_relie')

    def test_oauth_hub_en_panne(self):
        for exc, statut, code in ((oauth_hub_client.OauthHubErreur('x'), 502, 'oauth_hub_indisponible'),
                                  (oauth_hub_client.OauthHubErreur('x', 'oauth_hub_non_autorise'), 403,
                                   'oauth_hub_non_autorise')):
            with self.subTest(code):
                self.jeton_amont.side_effect = exc
                r = self.publier()
                self.assertEqual((r.status_code, r.data['code']), (statut, code))

    def test_publication_en_cours(self):
        Site.objects.filter(pk=self.site.pk).update(publication_depuis=timezone.now())
        r = self.publier()
        self.assertEqual((r.status_code, r.data['code']), (409, 'publication_en_cours'))
        self.assertEqual(self.gh.appels, [])
        self.site.refresh_from_db()
        self.assertEqual(self.site.erreur, None)
        # Un verrou périmé (5 min) ne bloque plus.
        Site.objects.filter(pk=self.site.pk).update(publication_depuis=timezone.now() - timedelta(minutes=6))
        self.assertEqual(self.publier().status_code, 200)
        self.assertIsNone(Site.objects.get(pk=self.site.pk).publication_depuis)

    def test_verrou_rendu_apres_un_echec(self):
        self.gh.echecs[('GET', '/user')] = 500
        self.assertEqual(self.publier().status_code, 502)
        self.assertIsNone(Site.objects.get(pk=self.site.pk).publication_depuis)

    def test_brouillon_vide_et_media_inconnu(self):
        site = self.creer_site(depot='vide')
        r = self.pro().post(f'/api/sites/{site.id}/publier/', {}, format='json')
        self.assertEqual((r.status_code, r.data['code']), (400, 'brouillon_vide'))
        PageSite.objects.filter(site=self.site, chemin='tarifs.html').update(
            html='<img src="media:0b6f2c1e-1234-4abc-8def-0123456789ab">')
        r = self.publier()
        self.assertEqual((r.status_code, r.data['code']), (400, 'media_inconnu'))
        self.assertEqual(self.gh.appels, [])
        self.jeton_amont.assert_not_called()

    def test_stockage_indisponible(self):
        self.storage.fichiers.clear()
        r = self.publier()
        self.assertEqual((r.status_code, r.data['code']), (502, 'stockage_indisponible'))
        self.assertFalse(any(c.endswith('/git/commits') for m, c in self.gh.ecritures()))

    # ── Le jeton GitHub ne sort jamais ──
    def test_jeton_github_ni_au_journal_ni_dans_les_reponses(self):
        self.gh.echecs[('GET', '/pages')] = requests.ConnectionError(f'https://api.github.com/?t={JETON_GH}')
        with self.assertLogs('api', level='INFO') as journal:
            r = self.publier()
            self.ecrire_pages(accueil='<h1>autre</h1>')
            self.gh.echecs = {('POST', '/git/trees'): requests.ConnectionError(f'https://x/?t={JETON_GH}')}
            r2 = self.publier()
        tout = '\n'.join(journal.output)
        self.assertIn('publié dans Marie-Dupont/salon-marie', tout)
        self.assertNotIn(JETON_GH, tout)
        self.assertNotIn('SECRET', tout)
        for rep in (r, r2, self.pro().get(f'/api/sites/{self.site.id}/'), self.pro().get('/api/sites/')):
            self.assertNotIn(JETON_GH, rep.content.decode())
        for valeurs in Site.objects.values_list():
            self.assertNotIn(JETON_GH, json.dumps(valeurs, default=str))
