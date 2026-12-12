"""Nettoyage du HTML et du CSS des sites (I4). La table `nettoyage_cas.json` est commune au
frontend (DOMPurify) : mêmes entrées, même verdict."""
import json
from pathlib import Path

from django.test import SimpleTestCase

from api.services import nettoyage

CAS = json.loads((Path(__file__).parent / 'nettoyage_cas.json').read_text(encoding='utf-8'))
U = '0b6f2c1e-1234-4abc-8def-0123456789ab'


def nettoyer(contexte, entree, **kw):
    fonction = {'html': nettoyage.nettoyer_html, 'css': nettoyage.nettoyer_css,
                'style': nettoyage.nettoyer_style}[contexte]
    return fonction(entree, **kw)


class NettoyageCasCommunsTests(SimpleTestCase):
    def test_table_commune(self):
        self.assertGreaterEqual(len(CAS['cas']), 30)
        for cas in CAS['cas']:
            with self.subTest(cas['nom']):
                r = nettoyer(cas['contexte'], cas['entree'])
                bas = r.texte.lower()
                for attendu in cas['doit_contenir']:
                    self.assertIn(attendu.lower(), bas)
                for interdit in cas['ne_doit_pas_contenir']:
                    self.assertNotIn(interdit.lower(), bas)
                self.assertEqual(bool(r.retire), cas['verdict'] == 'retire', r.retire)

    def test_le_resultat_est_stable(self):
        """Nettoyer deux fois ne change plus rien (le brouillon renvoyé reste identique)."""
        for cas in CAS['cas']:
            with self.subTest(cas['nom']):
                une = nettoyer(cas['contexte'], cas['entree']).texte
                deux = nettoyer(cas['contexte'], une)
                self.assertEqual(deux.texte, une)


class NettoyageHtmlTests(SimpleTestCase):
    def test_data_gjs_garde_en_brouillon_retire_a_la_publication(self):
        h = f'<div id="i1" data-gjs-type="text">a</div><img src="media:{U}">'
        self.assertIn('data-gjs-type', nettoyage.nettoyer_html(h).texte)
        pub = nettoyage.nettoyer_html(h, publication=True, medias={U: 'photo.png'})
        self.assertNotIn('data-gjs', pub.texte)
        self.assertEqual(pub.retire, [])

    def test_media_reecrit_en_chemin_relatif_a_la_publication(self):
        h = (f'<img src="media:{U}" srcset="media:{U} 1x"><video poster="media:{U}"></video>'
             f'<a href="media:{U}">PDF</a><div style="background:url(media:{U})"></div>')
        r = nettoyage.nettoyer_html(h, publication=True, medias={U: 'photo.png'})
        self.assertNotIn('media:', r.texte)
        self.assertEqual(r.texte.count('assets/photo.png'), 5)
        css = nettoyage.nettoyer_css(f'.a{{background:url("media:{U}")}}', publication=True, medias={U: 'p.png'})
        self.assertIn('url("assets/p.png")', css.texte)

    def test_media_inconnu_a_la_publication(self):
        with self.assertRaises(nettoyage.MediaInconnu):
            nettoyage.nettoyer_html(f'<img src="media:{U}">', publication=True, medias={})
        with self.assertRaises(nettoyage.MediaInconnu):
            nettoyage.nettoyer_css(f'.a{{background:url(media:{U})}}', publication=True, medias={})

    def test_medias_releves(self):
        r = nettoyage.nettoyer_html(f'<img src="MEDIA:{U.upper()}">')
        self.assertEqual(r.medias, {U})
        self.assertEqual(nettoyage.references_media(f'x media:{U} y'), {U})

    def test_body_d_un_export_grapesjs_retire_sans_bruit(self):
        r = nettoyage.nettoyer_html('<body id="ib"><h1 id="t">Titre</h1></body>')
        self.assertEqual(r.texte, '<h1 id="t">Titre</h1>')
        self.assertEqual(r.retire, [])

    def test_bouton_garde_sa_classe(self):
        r = nettoyage.nettoyer_html('<button class="gros" type="submit" onclick="x()">Go</button>')
        self.assertEqual(r.texte, '<a class="bouton gros">Go</a>')
        self.assertIn('attribut onclick', r.retire)

    def test_rel_existant_complete(self):
        r = nettoyage.nettoyer_html('<a href="#x" target="_blank" rel="nofollow">q</a>')
        self.assertIn('rel="nofollow noopener"', r.texte)

    def test_relatives_refusees(self):
        for href in ('//evil.exemple/x', '..\\x', 'a/../../b', '%2e%2e/x', 'c:/x', 'blob:https://x/1'):
            with self.subTest(href):
                self.assertNotIn('href=', nettoyage.nettoyer_html(f'<a href="{href}">x</a>').texte)

    def test_srcset_refuse_si_une_adresse_l_est(self):
        r = nettoyage.nettoyer_html('<img srcset="https://a.fr/1.png 1x, javascript:x 2x">')
        self.assertNotIn('srcset', r.texte)
        self.assertIn('srcset : adresse refusée', r.retire)


class NettoyageCssTests(SimpleTestCase):
    def test_regles_imbriquees_et_at_regles_inconnues(self):
        r = nettoyage.nettoyer_css('@namespace svg url(x); @page{margin:0} .a{.b{color:red}} .c{color:blue}')
        self.assertNotIn('@namespace', r.texte)
        self.assertNotIn('@page', r.texte)
        self.assertIn('.c{color: blue}', r.texte)
        self.assertNotIn('.b', r.texte)

    def test_jamais_de_chevron_dans_la_feuille(self):
        r = nettoyage.nettoyer_css('.a > .b{color:red} div</style><script>{x:y}')
        self.assertNotIn('<', r.texte)

    def test_image_set_refuse(self):
        r = nettoyage.nettoyer_style('background-image: image-set("https://x.fr/a.png" 1x)')
        self.assertEqual(r.texte, '')
