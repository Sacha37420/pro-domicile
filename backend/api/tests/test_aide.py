"""Tests du lot 17 : aide évolutive — illustrations (storage simulé), rendu markdown assaini, recherche,
ordre de la page d'aide, aide en contexte, diagnostic par connexion."""
import re
from datetime import timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone

from api import storage_client
from api.models import ArticleAide, Connexion, IllustrationAide, TypeConnecteur
from api.services import a_traiter
from api.services import aide as svc
from api.views.aide import ESPACE_AIDE

from . import fabrique as f
from .mixins import ReferentielAccesMixin
from .outils import AUTRE, PRO, ApiTestCase, resultats
from .test_imports import StorageSimule
from .test_modeles_socle import RefusMixin

PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 32


def article(slug='article-aide', publie=True, **kw):
    kw.setdefault('sections', [{'id': 'intro', 'titre': 'Intro', 'contenu': 'Bonjour **vous**.'}])
    return ArticleAide.objects.create(slug=slug, titre=kw.pop('titre', 'Article'), categorie=kw.pop('categorie', 'faq'),
                                      publie=publie, mis_a_jour_le=timezone.now(), **kw)


def image(nom='capture.png', contenu=PNG, type_='image/png'):
    return SimpleUploadedFile(nom, contenu, content_type=type_)


def section_existe(ancre: str) -> bool:
    slug, _, sec = ancre.partition('#')
    a = ArticleAide.objects.filter(slug=slug, publie=True).first()
    return a is not None and (not sec or sec in {s['id'] for s in a.sections})


# ── Modèle IllustrationAide ──────────────────────────────────────────────────
class IllustrationAideModelTests(StorageSimule, RefusMixin, TestCase):
    def test_creation_valide(self):
        i = IllustrationAide.objects.create(article=article(), fichier='aide/a/x.png', legende='Écran')
        i.full_clean()
        self.assertEqual(i.ordre, 0)

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(IllustrationAide(article=article()), 'fichier')
        self.assertRefuseEnBase(lambda: IllustrationAide.objects.create(article=article(slug='b'), fichier=''))

    def test_legende_trop_longue_refusee(self):
        self.assertChampRequis(IllustrationAide(article=article(), fichier='x.png', legende='x' * 201), 'legende')

    def test_suppression_de_l_article_supprime_ses_illustrations(self):
        a = article()
        IllustrationAide.objects.create(article=a, fichier='aide/a/x.png')
        a.delete()  # CASCADE
        self.assertFalse(IllustrationAide.objects.exists())

    def test_fichier_depose_et_relu_par_storage(self):
        i = IllustrationAide.objects.create(article=article(), fichier='aide/a/x.png')
        storage_client.deposer(ESPACE_AIDE, i.fichier, PNG, 'image/png')
        self.assertEqual(storage_client.lire(ESPACE_AIDE, i.fichier), (PNG, 'image/png'))


class IllustrationAideAccessTests(StorageSimule, ReferentielAccesMixin, ApiTestCase):
    url = '/api/aide/illustrations/'
    donnees_modif = {'legende': 'Nouvelle légende'}

    def setUp(self):
        super().setUp()
        self.article = article()

    def donnees_creation(self):
        return {'article': self.article.slug, 'fichier': image(), 'legende': 'Écran'}

    def objet(self):
        return IllustrationAide.objects.create(article=self.article, fichier='aide/article-aide/x.png')

    def test_creation_permise_au_groupe_admins(self):
        r = self.admin().post(self.url, self.donnees_creation(), format='multipart')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIn((ESPACE_AIDE, r.data['fichier']), self.fichiers)

    def test_hors_du_groupe_admins_ne_cree_pas(self):
        r = self.pro().post(self.url, self.donnees_creation(), format='multipart')
        self.assertEqual(r.status_code, 403)
        self.assertIn('administrateurs', str(r.data['detail']))
        self.assertEqual(self.fichiers, {})

    def test_illustration_d_un_article_non_publie_lue_par_les_seuls_administrateurs(self):
        i = IllustrationAide.objects.create(article=article(slug='brouillon', publie=False), fichier='x.png')
        self.assertEqual(self.pro().get(self.lien(i)).status_code, 404)
        self.assertEqual(self.admin().get(self.lien(i)).status_code, 200)


# ── API ──────────────────────────────────────────────────────────────────────
class AideRoutesMixin(StorageSimule):
    """Routes du lot 17, ajoutées à AideApiTests (test_api_socle)."""

    def test_get_aide(self):
        r = self.verifier_route('GET', '/api/aide/')
        for cle in ('connectes', 'disponibles', 'bientot', 'articles', 'ecrans'):
            self.assertIn(cle, r.data)

    def test_get_aide_articles(self):
        article(titre='Dépannage du terminal', mots_cles='sumup')
        r = self.verifier_route('GET', '/api/aide/articles/?q=depannage')
        self.assertEqual([a['slug'] for a in resultats(r)], ['article-aide'])

    def test_get_aide_article(self):
        r = self.verifier_route('GET', f'/api/aide/articles/{article().slug}/')
        self.assertEqual(r.data['sommaire'], [{'id': 'intro', 'titre': 'Intro'}])
        self.assertEqual(r.data['sections_rendues'][0]['html'], '<p>Bonjour <strong>vous</strong>.</p>')

    def test_post_aide_article(self):
        corps = {'slug': 'nouveau', 'titre': 'Nouveau', 'categorie': 'faq',
                 'sections': [{'id': 'intro', 'titre': 'Intro', 'contenu': 'Texte'}]}
        self.verifier_route('POST', '/api/aide/articles/', corps, 201, client=self.admin())
        self.assertEqual(self.pro().post('/api/aide/articles/', corps, format='json').status_code, 403)

    def test_patch_aide_article(self):
        a = article()
        r = self.verifier_route('PATCH', f'/api/aide/articles/{a.slug}/', {'titre': 'Autre'}, 200, client=self.admin())
        self.assertEqual(r.data['version'], 2)
        self.assertEqual(self.pro().patch(f'/api/aide/articles/{a.slug}/', {'titre': 'X'}, format='json').status_code, 403)

    def test_delete_aide_article(self):
        a = article()
        IllustrationAide.objects.create(article=a, fichier='aide/article-aide/x.png')
        self.fichiers[(ESPACE_AIDE, 'aide/article-aide/x.png')] = (PNG, 'image/png')
        self.assertEqual(self.pro().delete(f'/api/aide/articles/{a.slug}/').status_code, 403)
        self.verifier_route('DELETE', f'/api/aide/articles/{a.slug}/', attendu=204, client=self.admin())
        self.assertEqual(self.fichiers, {})

    def test_delete_guide_d_un_connecteur_disponible_refuse(self):
        r = self.admin().delete('/api/aide/articles/guide-stripe/')
        self.assertEqual(r.status_code, 409)
        self.assertIn('connecteur disponible', r.data['detail'])

    def test_post_aide_illustration(self):
        a = article()
        appel = lambda c: c.post('/api/aide/illustrations/', {'article': a.slug, 'fichier': image()}, format='multipart')  # noqa: E731
        self.assertIn(appel(self.anonyme()).status_code, (401, 403))
        self.assertEqual(appel(self.autre_client()).status_code, 403)
        self.assertEqual(appel(self.hors_groupe()).status_code, 403)
        self.assertEqual(appel(self.pro()).status_code, 403)
        r = appel(self.admin())
        self.assertEqual(r.status_code, 201, r.data)
        lu = self.pro().get(f"/api/{r.data['adresse']}")
        self.assertEqual((lu.status_code, lu.content), (200, PNG))

    def test_illustration_au_mauvais_type_ou_trop_grosse_refusee(self):
        a = article()
        r = self.admin().post('/api/aide/illustrations/', {'article': a.slug, 'fichier': image('x.png', b'<svg onload=1>', 'image/png')},
                              format='multipart')
        self.assertEqual(r.status_code, 400)
        self.assertIn('PNG, JPEG, WebP ou GIF', str(r.data['fichier']))
        gros = image(contenu=PNG + b'\x00' * (5 * 1024 * 1024))
        r = self.admin().post('/api/aide/illustrations/', {'article': a.slug, 'fichier': gros}, format='multipart')
        self.assertEqual(r.status_code, 400)
        self.assertIn('5 Mo', str(r.data['fichier']))

    def test_delete_aide_illustration(self):
        i = IllustrationAide.objects.create(article=article(), fichier='aide/article-aide/x.png')
        self.fichiers[(ESPACE_AIDE, i.fichier)] = (PNG, 'image/png')
        self.assertEqual(self.pro().delete(f'/api/aide/illustrations/{i.pk}/').status_code, 403)
        self.verifier_route('DELETE', f'/api/aide/illustrations/{i.pk}/', attendu=204, client=self.admin())
        self.assertEqual(self.fichiers, {})


# ── Règles ───────────────────────────────────────────────────────────────────
class MarkdownDAideAssainiRuleTests(ApiTestCase):
    def test_cas_permis_markdown_rendu_sans_html_brut(self):
        rendu = svc.rendre_markdown('Un <b onclick="x()">gras</b> & **vrai gras**\n\n- [Stripe](https://stripe.com)\n'
                                    '- [Guide](/aide/guide-sumup#brancher)\n- `<script>`')
        self.assertNotIn('<b ', rendu)
        self.assertNotIn('onclick="', rendu)
        self.assertIn('&lt;b onclick=&quot;x()&quot;&gt;', rendu)
        self.assertIn('<strong>vrai gras</strong>', rendu)
        self.assertIn('<a href="https://stripe.com" target="_blank" rel="noopener noreferrer">Stripe</a>', rendu)
        self.assertIn('<a href="aide/guide-sumup#brancher" class="lien-interne">Guide</a>', rendu)
        self.assertIn('<code>&lt;script&gt;</code>', rendu)
        self.assertEqual(re.findall(r'<(\w+)', rendu), ['p', 'strong', 'ul', 'li', 'a', 'li', 'a', 'li', 'code'])

    def test_lien_dangereux_jamais_rendu_en_lien(self):
        for lien in ('javascript:alert(1)', 'data:text/html,x', '//ailleurs.fr', 'ftp://x.fr'):
            self.assertNotIn('<a', svc.rendre_markdown(f'[clic]({lien})'), lien)

    def test_cas_interdit_html_brut_refuse_a_l_ecriture_avec_un_message(self):
        for contenu, attendu in (('<script>alert(1)</script>', 'balise HTML interdite'),
                                 ('<a href=x onmouseover=y>', 'attribut d’événement'),
                                 ('[x](javascript:alert(1))', 'lien « javascript: » interdit')):
            r = self.admin().post('/api/aide/articles/', {'slug': 'piege', 'titre': 'Piège', 'categorie': 'faq',
                                                          'sections': [{'id': 'a', 'titre': 'A', 'contenu': contenu}]},
                                  format='json')
            self.assertEqual(r.status_code, 400, contenu)
            self.assertIn(attendu, str(r.data['sections']))

    def test_ancre_unique_et_bien_formee(self):
        r = self.admin().post('/api/aide/articles/', {'slug': 'x', 'titre': 'X', 'categorie': 'faq', 'sections': [
            {'id': 'a', 'contenu': '1'}, {'id': 'a', 'contenu': '2'}]}, format='json')
        self.assertIn('ancre unique', str(r.data['sections']))
        r = self.admin().post('/api/aide/articles/', {'slug': 'x', 'titre': 'X', 'categorie': 'faq', 'sections': [
            {'id': 'Avec espace', 'contenu': '1'}]}, format='json')
        self.assertIn('invalide', str(r.data['sections']))

    def test_patch_qui_injecte_du_html_refuse(self):
        a = article()
        r = self.admin().patch(f'/api/aide/articles/{a.slug}/', {'sections': [
            {'id': 'intro', 'contenu': '<iframe src=x>'}]}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_tous_les_articles_livres_sont_valides_et_rendus(self):
        for a in ArticleAide.objects.all():
            for s in a.sections:
                self.assertTrue(svc.MOTIF_ANCRE.match(s['id']), (a.slug, s['id']))
                self.assertEqual(svc.defauts_markdown(s.get('contenu') or ''), [], (a.slug, s['id']))
            r = self.pro().get(f'/api/aide/articles/{a.slug}/')
            if a.publie:
                self.assertEqual(r.status_code, 200, a.slug)
                self.assertNotIn('<script', str(r.data['sections_rendues']))


class OrdreDeLaPageDAideRuleTests(ApiTestCase):
    def test_cas_permis_connectes_puis_disponibles_puis_bientot_puis_articles(self):
        Connexion.objects.create(owner_email=PRO, type=TypeConnecteur.objects.get(slug='stripe'))
        TypeConnecteur.objects.create(slug='qonto', nom='Qonto', categorie='paiement', statut='bientot')
        TypeConnecteur.objects.create(slug='ancien', nom='Ancien', categorie='autre', statut='retire')
        r = self.pro().get('/api/aide/')
        self.assertEqual([c['slug'] for c in r.data['connectes']], ['stripe'])
        self.assertEqual(r.data['connectes'][0]['guide'], 'guide-stripe')
        dispo = [c['slug'] for c in r.data['disponibles']]
        self.assertNotIn('stripe', dispo)
        self.assertIn('outlook', dispo)
        self.assertEqual([c['slug'] for c in r.data['bientot']], ['qonto'])
        tous = [c['slug'] for k in ('connectes', 'disponibles', 'bientot') for c in r.data[k]]
        self.assertNotIn('ancien', tous)
        slugs = [a['slug'] for g in r.data['articles'] for a in g['articles']]
        self.assertNotIn('guide-stripe', slugs)  # les guides sont avec leurs connecteurs
        self.assertIn('premiers-pas', slugs)
        ordre = [g['categorie'] for g in r.data['articles']]
        self.assertEqual(ordre, [c for c, _ in ArticleAide.CATEGORIES if c in ordre])

    def test_cas_interdit_article_non_publie_invisible_des_non_administrateurs(self):
        article(slug='brouillon', publie=False, titre='Brouillon secret')
        for url in ('/api/aide/', '/api/aide/articles/?q=brouillon'):
            self.assertNotIn('brouillon', str(self.pro().get(url).data))
            self.assertIn('brouillon', str(self.admin().get(url).data))
        self.assertEqual(self.pro().get('/api/aide/articles/brouillon/').status_code, 404)

    def test_recherche_insensible_aux_accents_titre_d_abord(self):
        article(slug='a1', titre='Clôture du rendez-vous', mots_cles='')
        article(slug='a2', titre='Autre', sections=[{'id': 's', 'titre': 'S', 'contenu': 'Avant la cloture, vérifiez…'}])
        r = self.pro().get('/api/aide/articles/?q=CLOTURE')
        slugs = [a['slug'] for a in resultats(r)]
        self.assertEqual(slugs[:2], ['a1', 'a2'])
        self.assertEqual(resultats(self.pro().get('/api/aide/articles/?q=cloture zzz')), [])

    def test_filtre_par_categorie(self):
        r = self.pro().get('/api/aide/articles/?categorie=connecteur')
        self.assertTrue(all(a['categorie'] == 'connecteur' for a in resultats(r)))
        self.assertEqual(self.pro().get('/api/aide/articles/?categorie=inconnue').status_code, 400)


class AideEnContexteRuleTests(ApiTestCase):
    def test_cas_permis_chaque_ecran_et_chaque_raison_a_une_ancre_qui_existe(self):
        for ecran, ancre in svc.ECRANS.items():
            self.assertTrue(section_existe(ancre), (ecran, ancre))
        for raison, ancre in svc.RAISONS.items():
            self.assertTrue(section_existe(ancre), (raison, ancre))
        self.assertEqual(self.pro().get('/api/aide/').data['ecrans'], svc.ECRANS)

    def test_paiement_non_affecte_porte_l_ancre_de_sa_raison(self):
        p = f.paiement(montant='60.00', moyen='virement', quand=timezone.now() - timedelta(days=20))
        elements = [e for e in a_traiter.elements(PRO) if e['type'] == 'paiement_non_affecte']
        self.assertEqual(len(elements), 1)
        self.assertEqual(elements[0]['aide'], svc.RAISONS['hors_fenetre'])
        self.assertEqual(svc.raison_echec(p), 'hors_fenetre')

    def test_rdv_importe_a_qualifier_porte_l_aide_du_titre(self):
        f.rdv(statut='a_qualifier', source='google', identifiant_externe='g1')
        r_app = f.rdv(statut='a_qualifier')
        elements = {e['lien']: e for e in a_traiter.elements(PRO) if e['type'] == 'rdv_a_qualifier'}
        importes = [e for e in elements.values() if e.get('aide')]
        self.assertEqual([e['aide'] for e in importes], [svc.RAISONS['rdv_mal_titre']])
        self.assertNotIn('aide', elements[f'/rdv/{r_app.pk}'])  # saisi dans l'app : pas un défaut de titre

    def test_suggestion_porte_l_aide_des_candidats_multiples(self):
        r = f.rdv(statut='prevu')
        f.ligne(r)
        p = f.paiement(montant='60.00')
        f.affectation(p, r, validee=False, methode='score_auto')
        sugg = [e for e in a_traiter.elements(PRO) if e['type'] == 'suggestion_a_valider']
        self.assertEqual(sugg[0]['aide'], svc.RAISONS['plusieurs_candidats'])

    def test_cas_interdit_ancre_inexistante_detectee(self):
        self.assertFalse(section_existe('pourquoi-un-paiement-n-est-pas-affecte#inexistante'))
        self.assertFalse(section_existe('article-qui-n-existe-pas'))


def en_cours(montant='60.00', minutes_depuis=30, **kw):
    r = f.rdv(statut='prevu', debut=timezone.now() - timedelta(minutes=minutes_depuis), **kw)
    f.ligne(r, prix_unitaire_ttc=Decimal(montant))
    return r


class DiagnosticParConnexionRuleTests(ApiTestCase):
    def setUp(self):
        self.c = Connexion.objects.create(owner_email=PRO, type=TypeConnecteur.objects.get(slug='virement'))

    def payer(self, montant, **kw):
        from api.services.paiements import rapprocher
        p = f.paiement(montant=montant, moyen='virement', **kw)
        rapprocher(p)  # comme après la saisie (la file est simulée)
        return p

    def test_cas_permis_paiements_methodes_et_raisons_avec_ancres(self):
        r1 = en_cours()
        self.payer('60.00', libelle=f'Virement {r1.code_reference.lower()}')  # code de référence
        self.payer('60.00', quand=timezone.now() - timedelta(days=20))  # aucun RDV à cette date
        en_cours(montant='80.00', cl=f.client(nom='Durand'))
        self.payer('45.00')  # montant différent
        f.paiement(montant='60.00', moyen='especes')  # autre source : non compté
        f.paiement(montant='60.00', moyen='virement', quand=timezone.now() - timedelta(days=40))  # hors 30 jours
        d = self.pro().get(f'/api/connexions/{self.c.pk}/diagnostic/').data
        self.assertEqual(d['paiements'], 3)
        self.assertEqual(d['guide'], 'guide-virement')
        self.assertEqual(d['par_methode']['code_reference'], {'nombre': 1, 'part': 0.333})
        self.assertEqual(d['echecs']['hors_fenetre']['nombre'], 1)
        self.assertEqual(d['echecs']['montant_different']['nombre'], 1)
        for raison, e in d['echecs'].items():
            self.assertEqual(e['aide'], svc.RAISONS[raison])
        self.assertEqual(set(d['echecs']), {'sans_code', 'montant_different', 'plusieurs_candidats', 'payeur_inconnu',
                                            'hors_fenetre'})

    def test_raisons_payeur_inconnu_plusieurs_candidats_sans_code(self):
        r = f.rdv(statut='prevu', debut=timezone.now() + timedelta(days=5), avance_demandee=Decimal('20.00'))
        f.ligne(r)
        p = self.payer('20.00', nature='arrhes')
        self.assertEqual(svc.raison_echec(p), 'payeur_inconnu')
        en_cours(cl=f.client(nom='A'))
        en_cours(cl=f.client(nom='B'))
        p = self.payer('60.00')
        self.assertEqual(svc.raison_echec(p), 'plusieurs_candidats')

    def test_sans_code(self):
        en_cours(montant='100.00', cl=f.client(nom='Zola'))
        p = self.payer('97.00', payeur_nom='M. ZOLA')  # montant proche, nom reconnu : score insuffisant
        self.assertEqual(svc.raison_echec(p), 'sans_code')

    def test_calcule_jamais_stocke_et_agenda_sans_paiement(self):
        g = Connexion.objects.create(owner_email=PRO, type=TypeConnecteur.objects.get(slug='google_agenda'))
        d = self.pro().get(f'/api/connexions/{g.pk}/diagnostic/').data
        self.assertEqual((d['paiements'], d['guide']), (0, 'guide-google-agenda'))
        self.assertFalse(any('diagnostic' in f.name for f in Connexion._meta.fields))

    def test_cas_interdit_connexion_d_un_autre_ou_comptable(self):
        autre = Connexion.objects.create(owner_email=AUTRE, type=TypeConnecteur.objects.get(slug='virement'))
        self.assertEqual(self.pro().get(f'/api/connexions/{autre.pk}/diagnostic/').status_code, 404)
        self.assertIn(self.comptable().get(f'/api/connexions/{self.c.pk}/diagnostic/').status_code, (403, 404))
