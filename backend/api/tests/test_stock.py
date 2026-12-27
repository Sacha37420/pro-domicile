"""Tests du lot 9 : module stock (fournisseurs, articles, achats, mouvements, recettes), CUMP,
sorties à la clôture, inventaire, seuil, coût de revient, module activable. storage est simulé."""
from datetime import date
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import ProtectedError
from django.test import TestCase
from django.utils import timezone

from api import storage_client
from api.models import (Achat, Article, Fournisseur, LigneAchat, LigneRecette, MouvementStock, Prestation,
                        ProfilPro, RendezVous, VariantePrestation)
from api.services import a_traiter
from api.services import imports as svc_imports
from api.services import stock as svc

from . import fabrique as f
from .mixins import ProAccesMixin
from .outils import AUTRE, PRO, ApiTestCase, resultats
from .test_imports import StorageSimule, analyse, nouvel_import
from .test_modeles_paiements import contrainte_existe
from .test_modeles_socle import RefusMixin

D = Decimal


def fournisseur(owner=PRO, nom='Beauté Pro', **kw):
    return Fournisseur.objects.create(owner_email=owner, nom=nom, **kw)


def article(owner=PRO, nom='Huile de massage', unite='ml', facteur='500', seuil=None, **kw):
    return Article.objects.create(owner_email=owner, nom=nom, unite_usage=unite, unite_achat='flacon 500 ml',
                                  facteur_conversion=D(facteur), seuil_alerte=seuil, **kw)


def achat(owner=PRO, statut='brouillon', fourn=None, **kw):
    return Achat.objects.create(owner_email=owner, date=kw.pop('date', date(2026, 11, 2)), statut=statut,
                                fournisseur=fourn, **kw)


def ligne_achat(a, art, quantite='2', prix='12.50', **kw):
    return LigneAchat.objects.create(achat=a, article=art, quantite_achat=D(quantite), prix_unitaire_ht=D(prix), **kw)


def mvt(art, quantite='10', cout='0.025', type_='ajustement_inventaire', **kw):
    return MouvementStock.objects.create(owner_email=art.owner_email, article=art, type=type_, quantite=D(quantite),
                                         cout_unitaire_ht=D(cout), date=kw.pop('date', timezone.now()), **kw)


def recette(p, art, quantite='20', **kw):
    return LigneRecette.objects.create(prestation=p, article=art, quantite=D(quantite), **kw)


def achat_valide(art, quantite='2', prix='12.50', owner=PRO):
    a = achat(owner=owner)
    ligne_achat(a, art, quantite, prix)
    svc.valider(a)
    return a


def desactiver_stock(owner=PRO):
    p = ProfilPro.objects.filter(owner_email=owner).first() or f.profil(owner=owner)
    p.modules_actives = {**(p.modules_actives or {}), 'stock': False}
    p.save()
    return p


# ── Modèles ──────────────────────────────────────────────────────────────────
class FournisseurModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        fo = fournisseur(pays='DE')
        fo.full_clean()
        self.assertEqual(fournisseur(nom='Autre').pays, 'FR')

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(Fournisseur(owner_email=PRO), 'nom')
        self.assertChampRequis(Fournisseur(owner_email=PRO, nom='x', pays='fr'), 'pays')  # motif ^[A-Z]{2}$

    def test_unique_owner_nom(self):
        self.assertTrue(contrainte_existe('fournisseur_nom_unique'))
        fournisseur()
        self.assertRefuseEnBase(lambda: fournisseur())
        fournisseur(owner=AUTRE)


class ArticleModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        a = article()
        a.full_clean()
        self.assertEqual((a.taux_tva_achat, a.actif, a.quantite_en_stock()), ('20', True, D('0')))

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(Article(owner_email=PRO, unite_usage='ml', unite_achat='flacon', facteur_conversion=1),
                               'nom')
        self.assertChampRequis(Article(owner_email=PRO, nom='x', unite_achat='flacon', facteur_conversion=1),
                               'unite_usage')

    def test_suppression_des_relations(self):
        imp = nouvel_import(objet='articles')
        a = article(import_origine=imp)
        imp.delete()
        a.refresh_from_db()
        self.assertIsNone(a.import_origine)  # SET_NULL
        mvt(a)
        with self.assertRaises(ProtectedError):
            a.delete()  # un article qui a des mouvements ne se supprime pas

    def test_unique_owner_nom(self):
        self.assertTrue(contrainte_existe('article_nom_unique'))
        article()
        self.assertRefuseEnBase(lambda: article())
        article(owner=AUTRE)

    def test_check_facteur_positif(self):
        self.assertTrue(contrainte_existe('article_facteur_positif'))
        self.assertRefuseEnBase(lambda: article(nom='Zéro', facteur='0'))


class AchatModelTests(StorageSimule, RefusMixin, TestCase):
    def test_creation_valide(self):
        a = achat()
        a.full_clean()
        self.assertEqual((a.statut, a.total_ttc), ('brouillon', D('0')))

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(Achat(owner_email=PRO), 'date')

    def test_suppression_des_relations(self):
        fo = fournisseur()
        a = achat(fourn=fo)
        with self.assertRaises(ProtectedError):
            fo.delete()  # PROTECT
        art = article()
        ligne_achat(a, art)
        a.delete()  # les lignes suivent (CASCADE)
        self.assertFalse(LigneAchat.objects.exists())

    def test_piece_deposee_et_relue_par_storage(self):
        a = achat()
        a.piece = storage_client.deposer(PRO, f'achats/{a.pk}.pdf', b'%PDF-1.4 facture', 'application/pdf')
        a.save()
        octets, type_ = storage_client.lire(PRO, a.piece)
        self.assertEqual((octets, type_), (b'%PDF-1.4 facture', 'application/pdf'))


class LigneAchatModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        la = ligne_achat(achat(), article())
        la.full_clean()
        self.assertEqual((la.montant_ht(), la.montant_tva(), la.tva_recuperable_pct), (D('25.00'), D('5.00'), D('100')))

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(LigneAchat(achat=achat(), article=article(), prix_unitaire_ht=1), 'quantite_achat')

    def test_suppression_des_relations(self):
        art = article()
        la = ligne_achat(achat(), art)
        with self.assertRaises(ProtectedError):
            art.delete()  # PROTECT
        la.achat.delete()
        self.assertFalse(LigneAchat.objects.filter(pk=la.pk).exists())

    def test_check_quantite_positive(self):
        self.assertTrue(contrainte_existe('ligne_achat_quantite_positive'))
        self.assertRefuseEnBase(lambda: ligne_achat(achat(), article(), quantite='0'))

    def test_check_tva_recuperable_0_100(self):
        self.assertTrue(contrainte_existe('ligne_achat_tva_recup_0_100'))
        a, art = achat(), article()
        self.assertRefuseEnBase(lambda: ligne_achat(a, art, tva_recuperable_pct=D('120')))
        self.assertRefuseEnBase(lambda: ligne_achat(a, art, tva_recuperable_pct=D('-1')))


class MouvementStockModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        m = mvt(article())
        m.full_clean()
        self.assertEqual(m.article.quantite_en_stock(), D('10'))

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(MouvementStock(owner_email=PRO, article=article(), quantite=1, cout_unitaire_ht=0,
                                              date=timezone.now()), 'type')

    def test_suppression_des_relations(self):
        art = article()
        a = achat()
        r = f.rdv()
        m = mvt(art, achat=a, rendez_vous=r)
        a.delete()
        RendezVous.objects.filter(pk=r.pk).delete()
        m.refresh_from_db()
        self.assertEqual((m.achat_id, m.rendez_vous_id), (None, None))  # SET_NULL : le journal reste
        with self.assertRaises(ProtectedError):
            art.delete()

    def test_check_quantite_non_nulle(self):
        self.assertTrue(contrainte_existe('mouvement_quantite_non_nulle'))
        self.assertRefuseEnBase(lambda: mvt(article(), quantite='0'))


class LigneRecetteModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        lr = recette(f.prestation(), article())
        lr.full_clean()

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(LigneRecette(prestation=f.prestation(), article=article()), 'quantite')

    def test_suppression_des_relations(self):
        p, art = f.prestation(), article()
        va = f.variante(p)
        lr = recette(p, art, variante=va)
        VariantePrestation.objects.filter(pk=va.pk).delete()
        lr.refresh_from_db()
        self.assertIsNone(lr.variante)  # SET_NULL
        with self.assertRaises(ProtectedError):
            art.delete()  # PROTECT
        Prestation.objects.filter(pk=p.pk).delete()
        self.assertFalse(LigneRecette.objects.filter(pk=lr.pk).exists())  # CASCADE

    def test_unique_prestation_article(self):
        self.assertTrue(contrainte_existe('ligne_recette_unique'))
        p, art = f.prestation(), article()
        recette(p, art)
        self.assertRefuseEnBase(lambda: recette(p, art))

    def test_check_quantite_positive(self):
        self.assertTrue(contrainte_existe('ligne_recette_quantite_positive'))
        self.assertRefuseEnBase(lambda: recette(f.prestation(), article(), quantite='0'))


# ── Accès ────────────────────────────────────────────────────────────────────
class FournisseurAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/fournisseurs/'

    def objet(self, owner=PRO):
        return fournisseur(owner=owner)

    def donnees_creation(self):
        return {'nom': 'Cosmétiques du Sud', 'pays': 'fr'}

    def donnees_modif(self):
        return {'email': 'contact@exemple.fr'}


class ArticleAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/articles/'

    def objet(self, owner=PRO):
        return article(owner=owner)

    def donnees_creation(self):
        return {'nom': 'Cire tiède', 'unite_usage': 'g', 'unite_achat': 'pot 400 g', 'facteur_conversion': '400'}

    def donnees_modif(self):
        return {'seuil_alerte': '100'}


class AchatAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/achats/'

    def objet(self, owner=PRO):
        return achat(owner=owner)

    def donnees_creation(self):
        return {'date': '2026-11-03', 'numero_facture_fournisseur': 'F-123'}

    def donnees_modif(self):
        return {'paye_le': '2026-11-05'}


class LigneAchatAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/lignes-achat/'

    def objet(self, owner=PRO):
        return ligne_achat(achat(owner=owner), article(owner=owner))

    def donnees_creation(self):
        return {'achat': achat().pk, 'article': article(nom='Cire').pk, 'quantite_achat': '3', 'prix_unitaire_ht': '8.00'}

    def donnees_modif(self):
        return {'quantite_achat': '4'}


class MouvementStockAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/mouvements-stock/'
    modifiable = False
    supprimable = False

    def objet(self, owner=PRO):
        return mvt(article(owner=owner))

    def donnees_creation(self):
        return {'article': article(nom='Coton').pk, 'type': 'perte', 'quantite': '5', 'commentaire': 'Flacon cassé'}

    def test_journal_jamais_modifie_ni_supprime(self):
        m = self.objet()
        self.assertEqual(self.pro().patch(self.lien(m), {'quantite': '1'}, format='json').status_code, 405)
        self.assertEqual(self.pro().delete(self.lien(m)).status_code, 405)


class LigneRecetteAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/recettes/'

    def objet(self, owner=PRO):
        return recette(f.prestation(owner=owner), article(owner=owner))

    def donnees_creation(self):
        return {'prestation': f.prestation(nom='Massage').pk, 'article': article(nom='Huile').pk, 'quantite': '15'}

    def donnees_modif(self):
        return {'quantite': '25'}


# ── États ────────────────────────────────────────────────────────────────────
class AchatStateTests(ApiTestCase):
    def test_achat_cree_brouillon(self):
        r = self.pro().post('/api/achats/', {'date': '2026-11-03', 'statut': 'valide'}, format='json')
        self.assertEqual(r.status_code, 400)  # le statut ne s'écrit pas
        r = self.pro().post('/api/achats/', {'date': '2026-11-03'}, format='json')
        self.assertEqual(r.data['statut'], 'brouillon')

    def test_brouillon_vers_valide_par_le_proprietaire(self):
        a = achat()
        ligne_achat(a, article())
        r = self.pro().post(f'/api/achats/{a.pk}/valider/')
        self.assertEqual(r.status_code, 200, r.data)
        a.refresh_from_db()
        self.assertEqual(a.statut, 'valide')

    def test_brouillon_vers_valide_refuse_au_non_proprietaire(self):
        a = achat()
        ligne_achat(a, article())
        self.assertEqual(self.comptable().post(f'/api/achats/{a.pk}/valider/').status_code, 403)
        self.assertEqual(self.autre().post(f'/api/achats/{a.pk}/valider/').status_code, 404)
        a.refresh_from_db()
        self.assertEqual(a.statut, 'brouillon')

    def test_transition_non_declaree_refusee(self):
        a = achat()
        ligne_achat(a, article())
        svc.valider(a)
        r = self.pro().post(f'/api/achats/{a.pk}/valider/')
        self.assertEqual(r.status_code, 409)  # valide → valide n'existe pas
        r = self.pro().patch(f'/api/achats/{a.pk}/', {'statut': 'brouillon'}, format='json')
        self.assertIn(r.status_code, (400, 409))
        a.refresh_from_db()
        self.assertEqual(a.statut, 'valide')

    def test_achat_valide_n_est_plus_modifiable(self):
        a = achat()
        la = ligne_achat(a, article())
        svc.valider(a)
        self.assertEqual(self.pro().patch(f'/api/achats/{a.pk}/', {'paye_le': '2026-11-10'}, format='json').status_code, 409)
        self.assertEqual(self.pro().delete(f'/api/achats/{a.pk}/').status_code, 409)
        self.assertEqual(self.pro().patch(f'/api/lignes-achat/{la.pk}/', {'quantite_achat': '9'}, format='json').status_code,
                         409)
        self.assertEqual(self.pro().delete(f'/api/lignes-achat/{la.pk}/').status_code, 409)
        r = self.pro().post('/api/lignes-achat/', {'achat': a.pk, 'article': la.article_id, 'quantite_achat': '1',
                                                   'prix_unitaire_ht': '1'}, format='json')
        self.assertEqual(r.status_code, 409)
        self.assertTrue(Achat.objects.filter(pk=a.pk).exists())


# ── API ──────────────────────────────────────────────────────────────────────
class StockApiTests(StorageSimule, ApiTestCase):
    def test_valider(self):
        a = achat()
        ligne_achat(a, article())
        r = self.verifier_route('POST', f'/api/achats/{a.pk}/valider/')
        self.assertEqual(r.data['statut'], 'valide')
        self.assertEqual(len(r.data['mouvements']), 1)

    def test_sorties_stock_proposees(self):
        p, art = f.prestation(), article()
        recette(p, art, '20')
        rdv = f.rdv()
        f.ligne(rdv, p, quantite=2)
        r = self.verifier_route('GET', f'/api/rdv/{rdv.pk}/sorties-stock-proposees/')
        self.assertEqual(r.data['sorties'][0]['article'], art.pk)
        self.assertEqual(D(r.data['sorties'][0]['quantite']), D('40'))

    def test_fournisseurs(self):
        self.verifier_route('GET', '/api/fournisseurs/')
        r = self.verifier_route('POST', '/api/fournisseurs/', {'nom': 'Grossiste', 'pays': 'BE'}, attendu=201)
        self.verifier_route('PATCH', f'/api/fournisseurs/{r.data["id"]}/', {'site': 'https://exemple.fr'})
        self.verifier_route('DELETE', f'/api/fournisseurs/{r.data["id"]}/', attendu=204)

    def test_articles(self):
        r = self.verifier_route('POST', '/api/articles/', {'nom': 'Vernis', 'unite_usage': 'dose',
                                                           'unite_achat': 'flacon', 'facteur_conversion': '40'},
                                attendu=201)
        i = r.data['id']
        r = self.verifier_route('GET', '/api/articles/')
        self.assertEqual(resultats(r)[0]['quantite_en_stock'], '0')
        self.verifier_route('GET', f'/api/articles/{i}/')
        self.verifier_route('PATCH', f'/api/articles/{i}/', {'seuil_alerte': '5'})
        self.verifier_route('DELETE', f'/api/articles/{i}/', attendu=204)

    def test_articles_sous_seuil_et_cump_calcules(self):
        a1, a2 = article(seuil=D('600')), article(nom='Cire', unite='g', facteur='400', seuil=D('10'))
        achat_valide(a1, '1', '12.50')  # 500 ml < 600
        achat_valide(a2, '1', '20.00')  # 400 g ≥ 10
        r = self.pro().get('/api/articles/?sous_seuil=true')
        self.assertEqual([x['id'] for x in resultats(r)], [a1.pk])
        self.assertEqual(resultats(r)[0]['cump_ht'], '0.025000')
        self.assertTrue(resultats(r)[0]['sous_seuil'])

    def test_article_utilise_ne_se_supprime_pas(self):
        a = article()
        mvt(a)
        r = self.pro().delete(f'/api/articles/{a.pk}/')
        self.assertEqual(r.status_code, 409)
        self.assertIn('actif', r.data['detail'])

    def test_achats(self):
        fo = fournisseur()
        r = self.verifier_route('POST', '/api/achats/', {'date': '2026-11-03', 'fournisseur': fo.pk}, attendu=201)
        i = r.data['id']
        self.verifier_route('GET', '/api/achats/')
        self.verifier_route('GET', f'/api/achats/{i}/')
        self.verifier_route('PATCH', f'/api/achats/{i}/', {'numero_facture_fournisseur': 'FA-9'})
        self.verifier_route('DELETE', f'/api/achats/{i}/', attendu=204)

    def test_achat_fournisseur_d_un_autre_refuse(self):
        r = self.pro().post('/api/achats/', {'date': '2026-11-03', 'fournisseur': fournisseur(owner=AUTRE).pk},
                            format='json')
        self.assertEqual(r.status_code, 400)

    def test_piece_deposee_dans_storage(self):
        a = achat()
        fichier = SimpleUploadedFile('facture.pdf', b'%PDF-1.4 x', content_type='application/pdf')
        r = self.pro().patch(f'/api/achats/{a.pk}/', {'piece': fichier}, format='multipart')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(r.data['a_une_piece'])
        r = self.pro().get(f'/api/achats/{a.pk}/piece/')
        self.assertEqual((r.status_code, r.content), (200, b'%PDF-1.4 x'))
        mauvais = SimpleUploadedFile('x.exe', b'MZ', content_type='application/x-msdownload')
        self.assertEqual(self.pro().patch(f'/api/achats/{a.pk}/', {'piece': mauvais}, format='multipart').status_code,
                         400)

    def test_lignes_achat_et_totaux(self):
        a, art = achat(), article()
        r = self.verifier_route('POST', '/api/lignes-achat/', {'achat': a.pk, 'article': art.pk, 'quantite_achat': '2',
                                                               'prix_unitaire_ht': '10.00'}, attendu=201)
        a.refresh_from_db()
        self.assertEqual((a.total_ht, a.total_tva, a.total_ttc), (D('20.00'), D('4.00'), D('24.00')))
        self.verifier_route('PATCH', f'/api/lignes-achat/{r.data["id"]}/', {'quantite_achat': '3'})
        a.refresh_from_db()
        self.assertEqual(a.total_ttc, D('36.00'))
        self.verifier_route('DELETE', f'/api/lignes-achat/{r.data["id"]}/', attendu=204)
        a.refresh_from_db()
        self.assertEqual(a.total_ttc, D('0.00'))

    def test_ligne_achat_prend_le_taux_de_l_article(self):
        art = article(taux_tva_achat='5.5')
        r = self.pro().post('/api/lignes-achat/', {'achat': achat().pk, 'article': art.pk, 'quantite_achat': '1',
                                                   'prix_unitaire_ht': '10'}, format='json')
        self.assertEqual(r.data['taux_tva'], '5.5')

    def test_mouvements_stock(self):
        art = article()
        mvt(art, '100')
        r = self.verifier_route('GET', f'/api/mouvements-stock/?article={art.pk}&type=ajustement_inventaire')
        self.assertEqual(len(resultats(r)), 1)
        r = self.pro().post('/api/mouvements-stock/', {'article': art.pk, 'type': 'perte', 'quantite': '30'},
                            format='json')
        self.assertEqual((r.status_code, D(r.data['quantite'])), (201, D('-30')))  # une perte sort toujours
        self.assertEqual(D(r.data['cout_unitaire_ht']), D('0.025'))  # au CUMP
        r = self.pro().post('/api/mouvements-stock/', {'article': art.pk, 'type': 'entree_achat', 'quantite': '30'},
                            format='json')
        self.assertEqual(r.status_code, 400)  # les entrées viennent des achats validés

    def test_inventaires(self):
        art = article()
        achat_valide(art, '1', '12.50')  # 500 ml
        r = self.verifier_route('POST', '/api/inventaires/', {'comptages': [{'article': art.pk, 'quantite': '420'}]},
                                attendu=201)
        self.assertEqual(D(r.data['mouvements'][0]['ecart']), D('-80'))
        self.assertEqual(svc.etat_article(art)[0], D('420'))
        r = self.pro().post('/api/inventaires/', {'comptages': [{'article': art.pk, 'quantite': '420'}]}, format='json')
        self.assertEqual(r.data['mouvements'], [])  # aucun écart, aucun mouvement
        r = self.pro().post('/api/inventaires/', {'comptages': [{'article': article(owner=AUTRE).pk, 'quantite': '1'}]},
                            format='json')
        self.assertEqual(r.status_code, 400)


    def test_inventaire_quantite_non_finie_refusee(self):
        art = article()
        achat_valide(art, '1', '12.50')
        for brut in ('NaN', 'Infinity', '-Infinity'):
            r = self.pro().post('/api/inventaires/', {'comptages': [{'article': art.pk, 'quantite': brut}]},
                                format='json')
            self.assertEqual(r.status_code, 400, brut)
            self.assertIn('comptages', r.data)
        self.assertEqual(svc.etat_article(art)[0], D('500'))


class PrestationsApiTests(ApiTestCase):
    def test_cout_de_revient(self):
        p = f.prestation()
        r = self.verifier_route('GET', f'/api/prestations/{p.pk}/cout-de-revient/')
        self.assertEqual(D(r.data['total']), D('0'))
        self.assertEqual(r.data['detail']['temps']['minutes'], 60)
        self.assertEqual(self.autre().get(f'/api/prestations/{p.pk}/cout-de-revient/').status_code, 404)

    def test_cout_de_revient_variante_non_numerique_refusee(self):
        # Un identifiant illisible est un refus (400), pas une erreur 500 (rapport de sécurité du 2026-12-09).
        p = f.prestation()
        r = self.pro().get(f'/api/prestations/{p.pk}/cout-de-revient/', {'variante': 'abc'})
        self.assertEqual(r.status_code, 400)
        self.assertIn('variante', r.data)

    def test_recettes(self):
        p, art = f.prestation(), article()
        r = self.verifier_route('POST', '/api/recettes/', {'prestation': p.pk, 'article': art.pk, 'quantite': '20'},
                                attendu=201)
        r2 = self.verifier_route('GET', f'/api/recettes/?prestation={p.pk}')
        self.assertEqual(len(resultats(r2)), 1)
        self.verifier_route('PATCH', f'/api/recettes/{r.data["id"]}/', {'quantite': '25'})
        self.verifier_route('DELETE', f'/api/recettes/{r.data["id"]}/', attendu=204)

    def test_recette_variante_d_une_autre_prestation_refusee(self):
        p, autre_p, art = f.prestation(), f.prestation(nom='Massage'), article()
        va = f.variante(autre_p)
        r = self.pro().post('/api/recettes/', {'prestation': p.pk, 'article': art.pk, 'quantite': '5', 'variante': va.pk},
                            format='json')
        self.assertEqual(r.status_code, 400)

    def test_recette_doublon_refuse_lisiblement(self):
        p, art = f.prestation(), article()
        recette(p, art)
        r = self.pro().post('/api/recettes/', {'prestation': p.pk, 'article': art.pk, 'quantite': '5'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('article', r.data)

    def test_duplication_copie_la_recette(self):
        p, art = f.prestation(), article()
        va = f.variante(p)
        recette(p, art, '10', variante=va)
        r = self.pro().post(f'/api/prestations/{p.pk}/dupliquer/')
        self.assertIn(r.status_code, (200, 201))
        copie = Prestation.objects.get(pk=r.data['prestation'])
        lr = copie.recette.get()
        self.assertEqual(lr.variante.prestation_id, copie.pk)


# ── Règles ───────────────────────────────────────────────────────────────────
class ModulesStockEtDeplacementsActivablesRuleTests(ApiTestCase):
    def test_module_actif_permis(self):
        self.assertEqual(self.pro().get('/api/articles/').status_code, 200)

    def test_module_desactive_refuse_et_donnees_conservees(self):
        art = article()
        a = achat()
        ligne_achat(a, art)
        desactiver_stock()
        for url in ('/api/articles/', '/api/achats/', '/api/fournisseurs/', '/api/mouvements-stock/', '/api/recettes/'):
            r = self.pro().get(url)
            self.assertEqual(r.status_code, 403, url)
            self.assertIn('module stock', r.data['detail'])
        r = self.pro().post(f'/api/achats/{a.pk}/valider/')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.pro().post('/api/inventaires/', {'comptages': []}, format='json').status_code, 403)
        a.refresh_from_db()
        self.assertEqual(a.statut, 'brouillon')
        self.assertTrue(Article.objects.filter(pk=art.pk).exists())  # données conservées

    def test_module_desactive_aucun_calcul(self):
        p, art = f.prestation(), article()
        recette(p, art)
        desactiver_stock()
        rdv = f.rdv()
        f.ligne(rdv, p)
        r = self.pro().post(f'/api/rdv/{rdv.pk}/cloturer/', {}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(MouvementStock.objects.exists())  # aucune sortie
        self.assertEqual(self.pro().get(f'/api/rdv/{rdv.pk}/cloture/').data['sorties_stock'], [])
        cout = self.pro().get(f'/api/prestations/{p.pk}/cout-de-revient/').data
        self.assertEqual((cout['detail']['module_stock_actif'], cout['detail']['matieres']), (False, []))


class ValidationDUnAchatRuleTests(TestCase):
    def test_validation_cree_les_entrees_et_le_cump(self):
        art = article()  # flacon de 500 ml
        a = achat()
        ligne_achat(a, art, '2', '12.50')
        res = svc.valider(a)
        m = MouvementStock.objects.get(pk=res['mouvements'][0]['id'])
        self.assertEqual((m.type, m.quantite, m.cout_unitaire_ht, m.achat_id), ('entree_achat', D('1000'), D('0.025'), a.pk))
        achat_valide(art, '1', '15.00')  # 500 ml à 0,03
        q, cump = svc.etat_article(art)
        self.assertEqual((q, cump), (D('1500'), D('0.026667')))  # (1000×0,025 + 500×0,03) / 1500
        a.refresh_from_db()
        self.assertEqual((a.statut, a.total_ht, a.total_ttc), ('valide', D('25.00'), D('30.00')))

    def test_achat_sans_ligne_refuse(self):
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError) as ctx:
            svc.valider(achat())
        self.assertIn('ligne', str(ctx.exception.detail['lignes']))

    def test_achat_valide_fige(self):
        from api.erreurs import Conflit
        a = achat_valide(article())
        with self.assertRaises(Conflit):
            svc.valider(a)
        self.assertEqual(MouvementStock.objects.count(), 1)


class SortiesDeStockALaClotureRuleTests(ApiTestCase):
    def preparer(self):
        p, art = f.prestation(), article()
        achat_valide(art, '2', '12.50')  # 1000 ml à 0,025
        recette(p, art, '20')
        rdv = f.rdv()
        f.ligne(rdv, p, quantite=1)
        return p, art, rdv

    def test_cloture_cree_les_sorties_proposees_au_cump(self):
        p, art, rdv = self.preparer()
        ecran = self.pro().get(f'/api/rdv/{rdv.pk}/cloture/').data
        self.assertEqual(D(ecran['sorties_stock'][0]['quantite']), D('20'))
        r = self.pro().post(f'/api/rdv/{rdv.pk}/cloturer/', {}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        m = MouvementStock.objects.get(type='sortie_rdv')
        self.assertEqual((m.quantite, m.cout_unitaire_ht, m.rendez_vous_id), (D('-20'), D('0.025'), rdv.pk))
        self.assertEqual(svc.etat_article(art)[0], D('980'))

    def test_sorties_modifiees_avant_validation(self):
        p, art, rdv = self.preparer()
        r = self.pro().post(f'/api/rdv/{rdv.pk}/cloturer/', {'sorties_stock': [{'article': art.pk, 'quantite': '35'}]},
                            format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(MouvementStock.objects.get(type='sortie_rdv').quantite, D('-35'))

    def test_sorties_recalculees_sur_les_lignes_definitives(self):
        p, art, rdv = self.preparer()
        ligne = rdv.lignes.get()
        r = self.pro().post(f'/api/rdv/{rdv.pk}/cloturer/', {'lignes': [{'id': ligne.pk, 'quantite': 3, 'remise': '0'}]},
                            format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(MouvementStock.objects.get(type='sortie_rdv').quantite, D('-60'))

    def test_recette_de_variante(self):
        p, art = f.prestation(), article()
        va = f.variante(p)
        cire = article(nom='Cire', unite='g', facteur='400')
        recette(p, art, '10')
        recette(p, cire, '30', variante=va)
        rdv = f.rdv()
        f.ligne(rdv, p)  # sans variante : la ligne de la variante ne s'applique pas
        self.assertEqual([s['article'] for s in svc.proposer_sorties(rdv)], [art.pk])

    def test_sortie_invalide_refusee_et_rien_n_est_clos(self):
        p, art, rdv = self.preparer()
        r = self.pro().post(f'/api/rdv/{rdv.pk}/cloturer/',
                            {'sorties_stock': [{'article': article(owner=AUTRE, nom='X').pk, 'quantite': '1'}]},
                            format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('sorties_stock', r.data)
        rdv.refresh_from_db()
        self.assertEqual(rdv.statut, 'prevu')  # tout ou rien
        self.assertFalse(MouvementStock.objects.filter(type='sortie_rdv').exists())

    def test_reouverture_cree_les_mouvements_inverses(self):
        p, art, rdv = self.preparer()
        self.pro().post(f'/api/rdv/{rdv.pk}/cloturer/', {}, format='json')
        r = self.pro().post(f'/api/rdv/{rdv.pk}/rouvrir/', {'motif': 'Erreur de prestation'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        retour = MouvementStock.objects.get(type='retour')
        self.assertEqual((retour.quantite, retour.cout_unitaire_ht), (D('20'), D('0.025')))
        self.assertEqual(svc.etat_article(art)[0], D('1000'))
        self.pro().post(f'/api/rdv/{rdv.pk}/cloturer/', {}, format='json')
        self.assertEqual(svc.etat_article(art)[0], D('980'))  # pas de double sortie


class SeuilDeStockRuleTests(ApiTestCase):
    def types(self):
        return [e['type'] for e in a_traiter.elements(PRO)]

    def test_au_dessus_du_seuil_rien(self):
        art = article(seuil=D('300'))
        achat_valide(art, '1', '12.50')  # 500 ≥ 300
        self.assertNotIn('stock_sous_seuil', self.types())

    def test_sous_le_seuil_a_traiter(self):
        art = article(seuil=D('300'))
        achat_valide(art, '1', '12.50')
        mvt(art, '-250', type_='perte')  # 250 < 300
        e = next(e for e in a_traiter.elements(PRO) if e['type'] == 'stock_sous_seuil')
        self.assertIn('Huile de massage', e['texte'])
        self.assertEqual(e['lien'], '/stock/articles')
        r = self.pro().get('/api/a-traiter/')
        self.assertIn('stock_sous_seuil', [x['type'] for x in r.data['elements']] if isinstance(r.data, dict)
                      else [x['type'] for x in r.data])

    def test_article_inactif_ou_module_desactive_rien(self):
        art = article(seuil=D('300'), actif=False)
        mvt(art, '10')
        self.assertNotIn('stock_sous_seuil', self.types())
        Article.objects.filter(pk=art.pk).update(actif=True)
        self.assertIn('stock_sous_seuil', self.types())
        desactiver_stock()
        self.assertNotIn('stock_sous_seuil', self.types())


class CoutMatiereSelonLeRegimeRuleTests(TestCase):
    def preparer(self, regime, recup='100'):
        f.profil(regime_fiscal=regime)
        p, art = f.prestation(), article()
        a = achat()
        ligne_achat(a, art, '1', '10.00', tva_recuperable_pct=D(recup))  # 500 ml à 0,02 HT, TVA 20 %
        svc.valider(a)
        recette(p, art, '50')  # 50 ml → 1,00 € HT
        return p

    def test_au_reel_la_tva_deductible_est_exclue(self):
        res = svc.cout_de_revient(self.preparer('reel_simplifie'))
        self.assertEqual(res['total'], D('1.00'))
        self.assertEqual(res['detail']['matieres'][0]['tva_non_recuperable'], D('0.00'))

    def test_au_reel_la_part_non_recuperable_est_un_cout(self):
        res = svc.cout_de_revient(self.preparer('reel_simplifie', recup='50'))
        self.assertEqual(res['total'], D('1.10'))  # 1,00 + 20 % × 50 % non récupérable

    def test_en_franchise_la_tva_d_achat_s_ajoute(self):
        res = svc.cout_de_revient(self.preparer('franchise_tva'))
        self.assertEqual(res['total'], D('1.20'))
        self.assertEqual(res['detail']['regime'], 'franchise_tva')

    def test_sans_recette_cout_matiere_nul(self):
        f.profil(regime_fiscal='reel_simplifie')
        res = svc.cout_de_revient(f.prestation())
        self.assertEqual((res['total'], res['detail']['matieres']), (D('0.00'), []))


class ImportArticlesTests(StorageSimule, TestCase):
    def test_import_puis_annulation(self):
        imp = analyse(nouvel_import(objet='articles', contenu='nom;reference;unite;prix;tva\nCrème 50 ml;CR-50;ml;12,50;20'))
        self.assertFalse(imp.apercu.get('erreur'), imp.apercu)
        svc_imports.appliquer(imp, {})
        a = Article.objects.get(owner_email=PRO, nom='Crème 50 ml')
        self.assertEqual((a.reference, a.unite_usage, a.facteur_conversion, a.import_origine_id),
                         ('CR-50', 'ml', D('1'), imp.pk))
        svc_imports.annuler(imp)
        self.assertFalse(Article.objects.filter(pk=a.pk).exists())

    def test_annulation_refusee_si_l_article_a_servi(self):
        from api.erreurs import Conflit
        imp = analyse(nouvel_import(objet='articles', contenu='nom;unite\nCoton;sachet'))
        svc_imports.appliquer(imp, {})
        mvt(Article.objects.get(nom='Coton'))
        with self.assertRaises(Conflit):
            svc_imports.annuler(imp)

    def test_export_articles(self):
        art = article()
        achat_valide(art, '1', '12.50')
        texte = svc_imports.exporter(PRO, 'articles')
        self.assertIn('Huile de massage;;flacon 500 ml;15.00;20', texte)
