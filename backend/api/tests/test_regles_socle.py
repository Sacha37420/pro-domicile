"""Tests des règles métier du socle (lot 2) : le cas permis passe, le cas interdit est refusé avec
un message clair."""
import importlib
from decimal import Decimal
from unittest import mock

import requests
from django.apps import apps
from django.test import TestCase
from django.utils import timezone

from api.models import (AdresseClient, ArticleAide, CanalVente, Client, FicheSante, Metier, ModelePrestation,
                        Prestation, PrixCanal, ProfilPro, TypeConnecteur)
from api.models.aide import SECTIONS_GUIDE
from config.test_runner import AppelReseauInterdit

from . import fabrique as f
from .outils import AUTRE, PRO, ApiTestCase, resultats

depart = importlib.import_module('api.migrations.0004_donnees_depart')


def guide_complet(slug='guide-complet', publie=True, **kw):
    sections = [{'id': s, 'titre': s, 'contenu': f'Contenu de {s}.'} for s in SECTIONS_GUIDE]
    return ArticleAide.objects.create(slug=slug, titre='Guide', categorie='connecteur', publie=publie,
                                      sections=sections, mis_a_jour_le=timezone.now(), **kw)


class ListesCommunesInitialesRuleTests(TestCase):
    def test_metiers_et_modeles_crees(self):
        self.assertEqual(list(Metier.objects.values_list('slug', flat=True)),
                         ['estheticienne', 'coiffeuse', 'prothesiste-ongulaire', 'maquilleuse', 'masseuse',
                          'socio-estheticienne', 'autre'])
        sante = set(Metier.objects.filter(donnees_sante_possibles=True).values_list('slug', flat=True))
        self.assertEqual(sante, {'estheticienne', 'masseuse', 'socio-estheticienne'})
        self.assertEqual(ModelePrestation.objects.filter(metier__slug='estheticienne').count(), 17)
        self.assertEqual(ModelePrestation.objects.filter(metier__slug='masseuse').count(), 5)
        self.assertTrue(all(m.taux_tva == '20' for m in ModelePrestation.objects.all()))
        self.assertEqual(ModelePrestation.objects.get(metier__slug='masseuse', nom__contains='(90 min)').duree_minutes,
                         90)

    def test_idempotente_ne_recree_ni_n_ecrase_rien(self):
        esth = Metier.objects.get(slug='estheticienne')
        esth.nom = 'Esthéticienne (corrigé par un admin)'
        esth.save()
        soin = ModelePrestation.objects.get(metier=esth, nom='Soin du visage')
        soin.prix_indicatif_min = Decimal('55')
        soin.save()
        avant = (Metier.objects.count(), ModelePrestation.objects.count())
        depart.charger(apps, None)
        self.assertEqual((Metier.objects.count(), ModelePrestation.objects.count()), avant)
        self.assertEqual(Metier.objects.get(slug='estheticienne').nom, 'Esthéticienne (corrigé par un admin)')
        self.assertEqual(ModelePrestation.objects.get(pk=soin.pk).prix_indicatif_min, Decimal('55'))


class ListesCommunesReserveesAuxAdministrateursRuleTests(ApiTestCase):
    def test_admin_ecrit_les_listes_communes(self):
        r = self.admin().post('/api/metiers/', {'nom': 'Tatoueuse', 'slug': 'tatoueuse'}, format='json')
        self.assertEqual(r.status_code, 201)
        r = self.admin().post('/api/modeles-prestation/', {'metier': r.data['id'], 'nom': 'Retouche'}, format='json')
        self.assertEqual(r.status_code, 201)

    def test_un_professionnel_n_ecrit_pas_les_listes_communes(self):
        for methode, url, data in [('post', '/api/metiers/', {'nom': 'X', 'slug': 'x'}),
                                   ('patch', f"/api/metiers/{Metier.objects.first().pk}/", {'nom': 'X'}),
                                   ('delete', f"/api/metiers/{Metier.objects.first().pk}/", None),
                                   ('post', '/api/modeles-prestation/', {'metier': 1, 'nom': 'X'}),
                                   ('patch', f"/api/modeles-prestation/{ModelePrestation.objects.first().pk}/",
                                    {'nom': 'X'})]:
            r = getattr(self.pro(), methode)(url, data, format='json')
            self.assertEqual(r.status_code, 403, url)
            self.assertEqual(str(r.data['detail']), 'Réservé aux administrateurs (groupe admins).')

    def test_un_admin_ne_voit_pas_les_donnees_des_professionnels(self):
        f.client(PRO)
        f.profil(PRO)
        self.assertEqual(resultats(self.admin().get('/api/clients/')), [])
        self.assertEqual(self.admin().get('/api/profil/').status_code, 404)


class CanauxCreesAuDemarrageRuleTests(ApiTestCase):
    def test_creation_du_profil_cree_les_trois_canaux(self):
        self.pro().put('/api/profil/', {}, format='json')
        canaux = {c.nom: c for c in CanalVente.objects.filter(owner_email=PRO)}
        self.assertEqual(set(canaux), {'Direct', 'Zen Agenda en ligne', 'Wecasa'})
        self.assertEqual(canaux['Direct'].type, 'direct')
        self.assertEqual(canaux['Direct'].commission_pourcentage, 0)
        self.assertEqual(canaux['Zen Agenda en ligne'].type, 'agenda_en_ligne')
        self.assertEqual((canaux['Wecasa'].type, canaux['Wecasa'].mode_encaissement), ('plateforme', 'plateforme_reverse'))

    def test_canaux_existants_ni_recrees_ni_ecrases(self):
        CanalVente.objects.create(owner_email=PRO, nom='Wecasa', type='plateforme', commission_pourcentage=Decimal('22'))
        self.pro().put('/api/profil/', {}, format='json')
        self.pro().put('/api/profil/', {'raison_sociale': 'Mise à jour'}, format='json')
        self.assertEqual(CanalVente.objects.filter(owner_email=PRO).count(), 3)
        self.assertEqual(CanalVente.objects.get(owner_email=PRO, nom='Wecasa').commission_pourcentage, Decimal('22'))


class ChoisirUnMetierProposeLesPrestationsModelesRuleTests(ApiTestCase):
    def test_choisir_un_metier_propose_ses_modeles_sans_rien_creer(self):
        self.pro().put('/api/profil/', {'metier_principal': Metier.objects.get(slug='masseuse').pk}, format='json')
        r = self.pro().get('/api/profil/prestations-proposees/')
        self.assertEqual(len(r.data['modeles']), 5)
        self.assertFalse(Prestation.objects.filter(owner_email=PRO).exists())

    def test_changer_de_metier_ne_modifie_ni_ne_supprime_aucune_prestation(self):
        self.pro().put('/api/profil/', {'metier_principal': Metier.objects.get(slug='estheticienne').pk}, format='json')
        p = f.prestation(nom='Ma prestation', prix='42.00')
        self.pro().put('/api/profil/', {'metier_principal': Metier.objects.get(slug='coiffeuse').pk,
                                        'metiers_secondaires': [Metier.objects.get(slug='masseuse').pk]},
                       format='json')
        p.refresh_from_db()
        self.assertEqual((p.nom, p.prix_ttc), ('Ma prestation', Decimal('42.00')))
        self.assertEqual(Prestation.objects.filter(owner_email=PRO).count(), 1)
        self.assertEqual(len(self.pro().get('/api/profil/prestations-proposees/').data['modeles']), 5)

    def test_modeles_deja_copies_marques(self):
        self.pro().put('/api/profil/', {'metier_principal': Metier.objects.get(slug='masseuse').pk}, format='json')
        m = ModelePrestation.objects.filter(metier__slug='masseuse').first()
        self.pro().post('/api/prestations/depuis-modeles/', {'modeles': [m.pk]}, format='json')
        modeles = self.pro().get('/api/profil/prestations-proposees/').data['modeles']
        self.assertEqual([x['id'] for x in modeles if x['deja_copiee']], [m.pk])


class PrestationCopieeDepuisUnModeleRuleTests(ApiTestCase):
    def setUp(self):
        f.profil()
        self.modele = ModelePrestation.objects.get(metier__slug='estheticienne', nom='Soin du visage')
        self.modele.duree_minutes, self.modele.taux_tva = 50, '10'
        self.modele.prix_indicatif_min, self.modele.prix_indicatif_max = Decimal('45'), Decimal('70')
        self.modele.save()

    def test_copie_nom_duree_tva_et_prix_puis_reste_modifiable(self):
        r = self.pro().post('/api/prestations/depuis-modeles/', {'modeles': [self.modele.pk]}, format='json')
        p = Prestation.objects.get(pk=r.data['creees'][0]['id'])
        self.assertEqual((p.nom, p.duree_minutes, p.taux_tva, p.prix_ttc, p.owner_email),
                         ('Soin du visage', 50, '10', Decimal('45.00'), PRO))
        self.assertEqual(self.pro().patch(f'/api/prestations/{p.pk}/', {'prix_ttc': '52'}, format='json').status_code, 200)

    def test_modifier_ou_supprimer_le_modele_ne_change_pas_la_copie(self):
        r = self.pro().post('/api/prestations/depuis-modeles/', {'modeles': [self.modele.pk]}, format='json')
        p = Prestation.objects.get(pk=r.data['creees'][0]['id'])
        self.admin().patch(f'/api/modeles-prestation/{self.modele.pk}/', {'nom': 'Soin renommé', 'duree_minutes': 90},
                           format='json')
        p.refresh_from_db()
        self.assertEqual((p.nom, p.duree_minutes), ('Soin du visage', 50))
        self.admin().delete(f'/api/modeles-prestation/{self.modele.pk}/')
        p.refresh_from_db()
        self.assertIsNone(p.modele_origine)
        self.assertEqual(p.nom, 'Soin du visage')

    def test_liste_de_modeles_invalide_refusee(self):
        r = self.pro().post('/api/prestations/depuis-modeles/', {'modeles': 'tous'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('identifiants', str(r.data['modeles']))


class FicheSanteConditionnelleRuleTests(ApiTestCase):
    def test_fiche_creee_avec_metier_sante_et_consentement(self):
        f.profil(metier='masseuse')
        cl = f.client()
        r = self.pro().put(f'/api/clients/{cl.pk}/fiche-sante/',
                           {'allergies': 'Huiles essentielles', 'consentement_explicite': timezone.now().isoformat()},
                           format='json')
        self.assertEqual(r.status_code, 200)
        self.assertIsNotNone(r.data['mis_a_jour_le'])

    def test_refusee_sans_metier_avec_donnees_de_sante(self):
        f.profil(metier='coiffeuse')
        cl = f.client()
        r = self.pro().put(f'/api/clients/{cl.pk}/fiche-sante/',
                           {'allergies': 'X', 'consentement_explicite': timezone.now().isoformat()}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('données de santé', str(r.data['detail']))
        self.assertFalse(FicheSante.objects.exists())

    def test_metier_secondaire_suffit(self):
        p = f.profil(metier='coiffeuse')
        p.metiers_secondaires.add(Metier.objects.get(slug='socio-estheticienne'))
        cl = f.client()
        r = self.pro().put(f'/api/clients/{cl.pk}/fiche-sante/',
                           {'allergies': 'X', 'consentement_explicite': timezone.now().isoformat()}, format='json')
        self.assertEqual(r.status_code, 200)

    def test_refusee_sans_consentement_explicite(self):
        f.profil()
        cl = f.client()
        r = self.pro().put(f'/api/clients/{cl.pk}/fiche-sante/', {'allergies': 'Latex'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('consentement_explicite', r.data)
        r = self.pro().put(f'/api/clients/{cl.pk}/fiche-sante/',
                           {'allergies': 'Latex', 'consentement_explicite': None}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertFalse(FicheSante.objects.exists())


class FicheSanteJamaisPartageeNiExporteeRuleTests(ApiTestCase):
    def setUp(self):
        f.profil()
        self.cl = f.client()
        FicheSante.objects.create(client=self.cl, allergies='Latex', consentement_explicite=timezone.now())

    def test_le_proprietaire_lit_sa_fiche(self):
        self.assertEqual(self.pro().get(f'/api/clients/{self.cl.pk}/fiche-sante/').data['allergies'], 'Latex')

    def test_le_comptable_ne_la_lit_jamais(self):
        self.assertEqual(self.comptable().get(f'/api/clients/{self.cl.pk}/fiche-sante/').status_code, 404)

    def test_absente_de_toute_autre_reponse(self):
        for c in (self.pro(), self.comptable()):
            for url in ('/api/clients/', f'/api/clients/{self.cl.pk}/'):
                texte = c.get(url).content.decode()
                self.assertNotIn('Latex', texte)
                self.assertNotIn('fiche_sante', texte)

    def test_supprimee_avec_le_client(self):
        self.pro().delete(f'/api/clients/{self.cl.pk}/')
        self.assertFalse(FicheSante.objects.exists())


class NotesClientSansDonneesDeSanteRuleTests(ApiTestCase):
    AVERTISSEMENT = ('Ne notez pas ici de données de santé (allergies, contre-indications…) : '
                     'utilisez la fiche santé.')

    def test_avertissement_rendu_avec_le_client(self):
        r = self.pro().post('/api/clients/', {'nom': 'Durand', 'notes': 'Aime le thé'}, format='json')
        self.assertEqual(r.data['avertissement_notes'], self.AVERTISSEMENT)
        r = self.pro().patch(f"/api/clients/{r.data['id']}/", {'notes': 'Aime le café'}, format='json')
        self.assertEqual(r.data['avertissement_notes'], self.AVERTISSEMENT)

    def test_notes_jamais_rendues_au_comptable(self):
        cl = f.client(notes='Aime le thé')
        self.assertNotIn('notes', self.comptable().get(f'/api/clients/{cl.pk}/').data)


class ComptableEnLectureSeuleRuleTests(ApiTestCase):
    def setUp(self):
        f.profil()
        self.cl = f.client(notes='Secret')

    def test_le_comptable_lit_les_donnees_du_professionnel_qui_l_a_invite(self):
        r = self.comptable().get('/api/clients/')
        self.assertEqual([c['id'] for c in resultats(r)], [self.cl.pk])

    def test_toute_ecriture_lui_est_refusee(self):
        c = self.comptable()
        r = c.patch(f'/api/clients/{self.cl.pk}/', {'nom': 'Pirate'}, format='json')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(str(r.data['detail']), 'Le comptable a un accès en lecture seule.')
        self.assertEqual(c.post('/api/clients/', {'nom': 'X'}, format='json').status_code, 403)
        self.assertEqual(c.put('/api/profil/', {'raison_sociale': 'X'}, format='json').status_code, 403)
        self.assertEqual(Client.objects.get(pk=self.cl.pk).nom, 'Martin')

    def test_rien_d_un_autre_professionnel(self):
        f.client(AUTRE, nom='Autre cliente')
        r = self.client_de('compta@exemple.fr', pour=AUTRE).get('/api/clients/')
        self.assertEqual(r.status_code, 404)
        self.assertIn('Aucun partage actif', str(r.data['detail']))

    def test_ni_notes_ni_instructions_d_acces(self):
        f.adresse(self.cl, instructions_acces='Digicode 1234')
        c = self.comptable()
        self.assertNotIn('notes', c.get(f'/api/clients/{self.cl.pk}/').data)
        adresses = c.get(f'/api/clients/{self.cl.pk}/adresses/').data
        self.assertTrue(adresses)
        self.assertNotIn('instructions_acces', adresses[0])


class UneSeuleAdresseParDefautRuleTests(ApiTestCase):
    def setUp(self):
        self.cl = f.client()

    def test_premiere_adresse_par_defaut(self):
        r = self.pro().post(f'/api/clients/{self.cl.pk}/adresses/', {'adresse': 'A'}, format='json')
        self.assertTrue(r.data['par_defaut'])

    def test_marquer_par_defaut_retire_le_marqueur_des_autres(self):
        a1 = self.pro().post(f'/api/clients/{self.cl.pk}/adresses/', {'adresse': 'A'}, format='json').data
        a2 = self.pro().post(f'/api/clients/{self.cl.pk}/adresses/', {'adresse': 'B', 'par_defaut': True},
                             format='json').data
        self.assertEqual(list(AdresseClient.objects.filter(par_defaut=True).values_list('id', flat=True)), [a2['id']])
        self.pro().patch(f"/api/adresses/{a1['id']}/", {'par_defaut': True}, format='json')
        self.assertEqual(list(AdresseClient.objects.filter(par_defaut=True).values_list('id', flat=True)), [a1['id']])

    def test_les_adresses_d_un_autre_client_ne_bougent_pas(self):
        autre = f.adresse(f.client(nom='Autre'), par_defaut=True)
        self.pro().post(f'/api/clients/{self.cl.pk}/adresses/', {'adresse': 'A', 'par_defaut': True}, format='json')
        autre.refresh_from_db()
        self.assertTrue(autre.par_defaut)


class TestsSansAppelExterneRuleTests(TestCase):
    def test_un_double_remplace_le_client_d_api(self):
        with mock.patch('api.storage_client.requests.post') as post:
            post.return_value = mock.Mock(status_code=201, json=lambda: {})
            with mock.patch('api.storage_client._token', return_value='jeton'):
                from api import storage_client
                self.assertEqual(storage_client.deposer(PRO, 'a/b.pdf', b'%PDF', 'application/pdf'), 'a/b.pdf')

    def test_un_appel_reseau_reel_fait_echouer_le_test(self):
        with self.assertRaises(AppelReseauInterdit) as ctx:
            requests.get('https://api.stripe.com/v1/charges', timeout=1)
        self.assertIn('double', str(ctx.exception))


class DuplicationDUnePrestationRuleTests(ApiTestCase):
    def setUp(self):
        f.profil()
        self.p = f.prestation(nom='Modelage', prix='60.00')
        self.v1 = f.variante(self.p, '30 min', '35.00', 30)
        self.v2 = f.variante(self.p, '90 min', '85.00', 90)
        PrixCanal.objects.create(prestation=self.p, canal=CanalVente.objects.get(owner_email=PRO, nom='Wecasa'),
                                 prix_ttc=Decimal('70'))

    def test_copie_avec_variantes_prix_par_canal_et_historique_neuf(self):
        r = self.pro().post(f'/api/prestations/{self.p.pk}/dupliquer/')
        copie = Prestation.objects.get(pk=r.data['prestation'])
        self.assertEqual(copie.nom, 'Modelage (copie)')
        self.assertEqual(sorted(copie.variantes.values_list('libelle', 'prix_ttc')),
                         [('30 min', Decimal('35.00')), ('90 min', Decimal('85.00'))])
        self.assertEqual(list(copie.prix_canaux.values_list('prix_ttc', flat=True)), [Decimal('70.00')])
        self.assertEqual(copie.historique_prix.count(), 3)  # prestation + 2 variantes, à la duplication
        self.assertEqual(self.p.variantes.count(), 2)

    def test_le_comptable_ne_duplique_pas(self):
        r = self.comptable().post(f'/api/prestations/{self.p.pk}/dupliquer/')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(Prestation.objects.filter(owner_email=PRO).count(), 1)


class ConnecteurDisponibleGuideCompletExigeRuleTests(ApiTestCase):
    def test_disponible_avec_guide_complet_accepte(self):
        g = guide_complet()
        r = self.admin().post('/api/connecteurs/', {'slug': 'qonto', 'nom': 'Qonto', 'categorie': 'paiement',
                                                    'statut': 'disponible', 'guide': g.pk}, format='json')
        self.assertEqual(r.status_code, 201)

    def test_disponible_sans_guide_complet_refuse_avec_les_sections_manquantes(self):
        g = guide_complet(slug='incomplet')
        g.sections = [s for s in g.sections if s['id'] != 'verifier'] + [{'id': 'verifier', 'titre': 'V', 'contenu': ' '}]
        g.save()
        r = self.admin().post('/api/connecteurs/', {'slug': 'qonto', 'nom': 'Qonto', 'categorie': 'paiement',
                                                    'statut': 'disponible', 'guide': g.pk}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('verifier', str(r.data['statut']))
        sumup = TypeConnecteur.objects.get(slug='outlook')
        g = sumup.guide  # guide vidé pour l'essai (il est complet depuis le lot 16)
        g.sections = [dict(x, contenu='') for x in g.sections]
        g.save()
        TypeConnecteur.objects.filter(pk=sumup.pk).update(statut='bientot')
        r = self.admin().patch(f'/api/connecteurs/{sumup.pk}/', {'statut': 'disponible'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('a_quoi_ca_sert', str(r.data['statut']))

    def test_guide_non_publie_refuse(self):
        g = guide_complet(publie=False)
        r = self.admin().post('/api/connecteurs/', {'slug': 'qonto', 'nom': 'Qonto', 'categorie': 'paiement',
                                                    'statut': 'disponible', 'guide': g.pk}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('publié', str(r.data['statut']))

    def test_vider_une_section_du_guide_d_un_connecteur_disponible_refuse(self):
        g = guide_complet()
        TypeConnecteur.objects.create(slug='qonto', nom='Qonto', categorie='paiement', statut='disponible', guide=g)
        sections = [dict(s, contenu='') if s['id'] == 'brancher' else s for s in g.sections]
        r = self.admin().patch(f'/api/aide/articles/{g.slug}/', {'sections': sections}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('brancher', str(r.data['sections']))


class CatalogueDeConnecteursEtArticlesDeDepartRuleTests(TestCase):
    def test_catalogue_et_articles_crees(self):
        self.assertEqual(set(TypeConnecteur.objects.values_list('slug', flat=True)),
                         {'stripe', 'sumup', 'virement', 'lydia', 'paypal', 'especes', 'cheque', 'google_agenda',
                          'outlook', 'zen_agenda', 'ical', 'planity', 'treatwell', 'wecasa', 'import_fichier'})
        for t in TypeConnecteur.objects.all():
            self.assertIsNotNone(t.guide, t.slug)
            self.assertEqual(t.guide.categorie, 'connecteur')
        for slug in ['premiers-pas', 'arrhes-ou-acompte', 'tva-a-l-encaissement', 'cout-de-revient-d-une-prestation',
                     'risques-sur-les-trajets', 'donnees-de-sante-et-consentement', 'importer-ses-prestations']:
            self.assertTrue(ArticleAide.objects.filter(slug=slug).exists(), slug)
        guide_stripe = TypeConnecteur.objects.get(slug='stripe').guide
        quoi = next(s for s in guide_stripe.sections if s['id'] == 'quoi_saisir_pour_l_affectation')
        self.assertIn('jamais un lien créé dans Stripe', quoi['contenu'])

    def test_un_connecteur_sans_guide_complet_reste_bientot(self):
        # Avant le lot qui le livre, aucun connecteur n'est « disponible » (son guide est incomplet).
        for t in TypeConnecteur.objects.filter(statut='disponible'):
            from api.services.aide import defauts_guide
            self.assertEqual(defauts_guide(t.guide), [], t.slug)

    def test_idempotente_n_ecrase_rien(self):
        stripe = TypeConnecteur.objects.get(slug='stripe')
        stripe.nom = 'Stripe (renommé)'
        stripe.save()
        avant = (TypeConnecteur.objects.count(), ArticleAide.objects.count())
        depart.charger(apps, None)
        self.assertEqual((TypeConnecteur.objects.count(), ArticleAide.objects.count()), avant)
        self.assertEqual(TypeConnecteur.objects.get(slug='stripe').nom, 'Stripe (renommé)')


_ = (ProfilPro,)
