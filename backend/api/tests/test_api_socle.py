"""Tests d'API du socle (lot 2) : pour chaque route, réponse attendue pour un membre du groupe
pro-domicile ; refus sans jeton ; refus (403) d'un jeton émis pour un autre client (`azp`) ;
refus (403) d'un compte hors des groupes requis."""
from decimal import Decimal

from django.utils import timezone

from api.models import FicheSante, Metier, ModelePrestation, PartageComptable, PrixCanal, TypeConnecteur

from . import fabrique as f
from .test_aide import AideRoutesMixin
from .outils import COMPTABLE, PRO, ApiTestCase


class ReferentielsApiTests(ApiTestCase):
    def setUp(self):
        self.metier = Metier.objects.create(nom='Barbière', slug='barbiere')
        self.modele = ModelePrestation.objects.create(metier=self.metier, nom='Taille de barbe')

    def test_get_metiers(self):
        r = self.verifier_route('GET', '/api/metiers/')
        self.assertGreaterEqual(r.data['count'], 8)

    def test_post_metiers(self):
        self.verifier_route('POST', '/api/metiers/', {'nom': 'Tatoueuse', 'slug': 'tatoueuse'}, 201,
                            client=self.admin())

    def test_get_metier(self):
        self.verifier_route('GET', f'/api/metiers/{self.metier.pk}/')

    def test_patch_metier(self):
        self.verifier_route('PATCH', f'/api/metiers/{self.metier.pk}/', {'actif': False}, 200, client=self.admin())

    def test_delete_metier(self):
        self.verifier_route('DELETE', f'/api/metiers/{self.metier.pk}/', None, 204, client=self.admin())

    def test_get_modeles(self):
        r = self.verifier_route('GET', f'/api/modeles-prestation/?metier={self.metier.pk}')
        self.assertEqual(r.data['count'], 1)

    def test_post_modeles(self):
        self.verifier_route('POST', '/api/modeles-prestation/', {'metier': self.metier.pk, 'nom': 'Rasage'}, 201,
                            client=self.admin())

    def test_get_modele(self):
        self.verifier_route('GET', f'/api/modeles-prestation/{self.modele.pk}/')

    def test_patch_modele(self):
        self.verifier_route('PATCH', f'/api/modeles-prestation/{self.modele.pk}/',
                            {'prix_indicatif_min': '10', 'prix_indicatif_max': '20'}, 200, client=self.admin())

    def test_patch_modele_prix_incoherents_refuse(self):
        r = self.admin().patch(f'/api/modeles-prestation/{self.modele.pk}/',
                               {'prix_indicatif_min': '30', 'prix_indicatif_max': '20'}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_delete_modele(self):
        self.verifier_route('DELETE', f'/api/modeles-prestation/{self.modele.pk}/', None, 204, client=self.admin())


    # ── Seuils de TVA (lot 12) ──
    def seuil(self):
        from api.models import SeuilTVA
        return SeuilTVA.objects.create(annee=2031, seuil_franchise='40000', source='https://exemple.gouv.fr/s')

    def test_get_seuils_tva(self):
        r = self.verifier_route('GET', '/api/seuils-tva/?annee=2026')
        self.assertEqual(r.data['count'], 2)  # chargés depuis la source officielle

    def test_post_seuils_tva(self):
        self.verifier_route('POST', '/api/seuils-tva/', {'annee': 2032, 'seuil_franchise': '41000',
                                                         'source': 'https://exemple.gouv.fr/s'}, 201, client=self.admin())
        self.assertEqual(self.pro().post('/api/seuils-tva/', {}, format='json').status_code, 403)

    def test_get_seuil_tva(self):
        self.verifier_route('GET', f'/api/seuils-tva/{self.seuil().pk}/')

    def test_patch_seuil_tva(self):
        s = self.seuil()
        self.verifier_route('PATCH', f'/api/seuils-tva/{s.pk}/', {'seuil_majore': '44000'}, 200, client=self.admin())
        self.assertEqual(self.pro().patch(f'/api/seuils-tva/{s.pk}/', {}, format='json').status_code, 403)

    def test_delete_seuil_tva(self):
        s = self.seuil()
        self.assertEqual(self.pro().delete(f'/api/seuils-tva/{s.pk}/').status_code, 403)
        self.verifier_route('DELETE', f'/api/seuils-tva/{s.pk}/', None, 204, client=self.admin())

class ProfilApiTests(ApiTestCase):
    def test_get_profil(self):
        f.profil()
        r = self.verifier_route('GET', '/api/profil/')
        self.assertEqual(r.data['owner_email'], PRO)

    def test_get_profil_absent_rend_404(self):
        self.assertEqual(self.pro().get('/api/profil/').status_code, 404)

    def test_put_profil(self):
        r = self.verifier_route('PUT', '/api/profil/', {'metier_principal': Metier.objects.get(slug='masseuse').pk,
                                                        'regime_fiscal': 'reel_simplifie'}, 201)
        self.assertEqual(r.data['regime_fiscal'], 'reel_simplifie')
        r = self.pro().put('/api/profil/', {'siret': '12345678901234'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['regime_fiscal'], 'reel_simplifie')

    def test_put_profil_siret_invalide(self):
        r = self.pro().put('/api/profil/', {'siret': '12AB'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('siret', r.data)

    def test_get_prestations_proposees(self):
        f.profil()
        r = self.verifier_route('GET', '/api/profil/prestations-proposees/')
        self.assertEqual(len(r.data['modeles']), 17)

    def test_get_partages(self):
        PartageComptable.objects.create(owner_email=PRO, email_comptable=COMPTABLE, invite_le=timezone.now())
        r = self.verifier_route('GET', '/api/partages-comptable/')
        self.assertEqual(r.data['count'], 1)

    def test_post_partage(self):
        r = self.verifier_route('POST', '/api/partages-comptable/', {'email_comptable': 'Cabinet@Exemple.fr'}, 201)
        self.assertEqual(r.data['email_comptable'], 'cabinet@exemple.fr')
        self.assertIsNotNone(r.data['invite_le'])

    def test_post_partage_doublon_refuse(self):
        self.pro().post('/api/partages-comptable/', {'email_comptable': 'c@exemple.fr'}, format='json')
        r = self.pro().post('/api/partages-comptable/', {'email_comptable': 'c@exemple.fr'}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_patch_partage(self):
        p = PartageComptable.objects.create(owner_email=PRO, email_comptable=COMPTABLE, invite_le=timezone.now())
        self.verifier_route('PATCH', f'/api/partages-comptable/{p.pk}/', {'actif': False}, 200)

    def test_delete_partage(self):
        p = PartageComptable.objects.create(owner_email=PRO, email_comptable=COMPTABLE, invite_le=timezone.now())
        self.verifier_route('DELETE', f'/api/partages-comptable/{p.pk}/', None, 204)

    def test_partage_desactive_coupe_l_acces_du_comptable(self):
        f.profil()
        c = self.comptable()
        self.assertEqual(c.get('/api/profil/').status_code, 200)
        PartageComptable.objects.filter(email_comptable=COMPTABLE).update(actif=False)
        self.assertEqual(c.get('/api/profil/').status_code, 404)

    def test_premier_acces_du_comptable_date_l_acceptation(self):
        f.profil()
        self.comptable().get('/api/profil/')
        self.assertIsNotNone(PartageComptable.objects.get(email_comptable=COMPTABLE).accepte_le)


class ClientsApiTests(ApiTestCase):
    def setUp(self):
        f.profil()
        self.cl = f.client(notes='RAS')
        self.adr = f.adresse(self.cl)

    def test_get_clients(self):
        f.client(nom='Archivée', archive=True)
        r = self.verifier_route('GET', '/api/clients/?recherche=mart')
        self.assertEqual([c['id'] for c in r.data['results']], [self.cl.pk])
        r = self.pro().get('/api/clients/?archive=true')
        self.assertEqual(r.data['count'], 1)

    def test_post_client(self):
        r = self.verifier_route('POST', '/api/clients/', {'nom': 'Durand'}, 201)
        self.assertIn('fiche santé', r.data['avertissement_notes'])

    def test_get_client(self):
        self.verifier_route('GET', f'/api/clients/{self.cl.pk}/')

    def test_patch_client(self):
        self.verifier_route('PATCH', f'/api/clients/{self.cl.pk}/', {'archive': True}, 200)

    def test_put_client_refuse(self):
        self.assertEqual(self.pro().put(f'/api/clients/{self.cl.pk}/', {'nom': 'X'}, format='json').status_code, 405)

    def test_delete_client(self):
        self.verifier_route('DELETE', f'/api/clients/{self.cl.pk}/', None, 204)

    def test_get_adresses(self):
        r = self.verifier_route('GET', f'/api/clients/{self.cl.pk}/adresses/')
        self.assertEqual(len(r.data), 1)

    def test_post_adresse(self):
        r = self.verifier_route('POST', f'/api/clients/{self.cl.pk}/adresses/',
                                {'adresse': '2 avenue Foch', 'par_defaut': True}, 201)
        self.assertTrue(r.data['par_defaut'])

    def test_patch_adresse(self):
        self.verifier_route('PATCH', f'/api/adresses/{self.adr.pk}/', {'zone': 'urbaine'}, 200)

    def test_delete_adresse(self):
        self.verifier_route('DELETE', f'/api/adresses/{self.adr.pk}/', None, 204)

    def test_delete_adresse_utilisee_par_un_rdv_refusee(self):
        r = f.rdv(cl=self.cl, adresse=self.adr, statut='cloture')
        rep = self.pro().delete(f'/api/adresses/{self.adr.pk}/')
        self.assertEqual(rep.status_code, 409)
        self.assertEqual(rep.data['utilisations'], ['1 rendez-vous'])
        r.refresh_from_db()
        self.assertEqual(r.adresse_id, self.adr.pk)

    def test_get_fiche_sante(self):
        FicheSante.objects.create(client=self.cl, allergies='Latex', consentement_explicite=timezone.now())
        self.verifier_route('GET', f'/api/clients/{self.cl.pk}/fiche-sante/')

    def test_put_fiche_sante(self):
        self.verifier_route('PUT', f'/api/clients/{self.cl.pk}/fiche-sante/',
                            {'allergies': 'Latex', 'consentement_explicite': timezone.now().isoformat()}, 200)


    def test_synthese(self):
        r = f.rdv(cl=self.cl, statut='cloture')
        f.ligne(r)
        f.affectation(f.paiement(montant='40.00'), r)
        rep = self.verifier_route('GET', f'/api/clients/{self.cl.pk}/synthese/', attendu=200)
        self.assertEqual(rep.data['ca'], Decimal('60.00'))
        self.assertEqual(rep.data['impayes'], Decimal('20.00'))
        self.assertEqual(rep.data['rdv']['total'], 1)
        self.assertIn('marge', rep.data)


class PrestationsApiTests(ApiTestCase):
    def setUp(self):
        f.profil()
        self.p = f.prestation()
        self.v = f.variante(self.p)
        self.canal = f.canal()
        self.cat = f.categorie()

    def test_get_prestations(self):
        f.prestation(nom='Ancienne', archivee=True)
        r = self.verifier_route('GET', '/api/prestations/?archivee=false')
        self.assertEqual(r.data['count'], 1)

    def test_post_prestation(self):
        r = self.verifier_route('POST', '/api/prestations/', {'nom': 'Manucure', 'duree_minutes': 30,
                                                              'prix_ttc': '25.00', 'categorie': self.cat.pk}, 201)
        self.assertEqual(r.data['categorie_nom'], 'Soins visage')

    def test_post_prestation_categorie_d_un_autre_refusee(self):
        cat_autre = f.categorie('autre@exemple.fr')
        r = self.pro().post('/api/prestations/', {'nom': 'X', 'duree_minutes': 30, 'prix_ttc': '1',
                                                  'categorie': cat_autre.pk}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_get_prestation(self):
        self.verifier_route('GET', f'/api/prestations/{self.p.pk}/')

    def test_patch_prestation(self):
        self.verifier_route('PATCH', f'/api/prestations/{self.p.pk}/', {'prix_ttc': '62.00'}, 200)

    def test_delete_prestation(self):
        self.verifier_route('DELETE', f'/api/prestations/{self.p.pk}/', None, 204)

    def test_post_depuis_modeles(self):
        ids = list(ModelePrestation.objects.filter(metier__slug='estheticienne').values_list('id', flat=True)[:2])
        r = self.verifier_route('POST', '/api/prestations/depuis-modeles/', {'modeles': ids}, 201)
        self.assertEqual(len(r.data['creees']), 2)

    def test_get_prix_canal(self):
        PrixCanal.objects.create(prestation=self.p, canal=self.canal, prix_ttc=Decimal('70'))
        r = self.verifier_route('GET', f'/api/prix-canal/?prestation={self.p.pk}')
        self.assertEqual(r.data['count'], 1)

    def test_post_prix_canal(self):
        self.verifier_route('POST', '/api/prix-canal/', {'prestation': self.p.pk, 'canal': self.canal.pk,
                                                         'prix_ttc': '70'}, 201)

    def test_patch_prix_canal(self):
        pc = PrixCanal.objects.create(prestation=self.p, canal=self.canal, prix_ttc=Decimal('70'))
        self.verifier_route('PATCH', f'/api/prix-canal/{pc.pk}/', {'prix_ttc': None}, 200)

    def test_delete_prix_canal(self):
        pc = PrixCanal.objects.create(prestation=self.p, canal=self.canal, prix_ttc=Decimal('70'))
        self.verifier_route('DELETE', f'/api/prix-canal/{pc.pk}/', None, 204)

    def test_get_canaux(self):
        r = self.verifier_route('GET', '/api/canaux/')
        self.assertEqual(r.data['count'], 4)  # 3 canaux de départ + celui du test

    def test_post_canal(self):
        self.verifier_route('POST', '/api/canaux/', {'nom': 'Planity', 'type': 'plateforme'}, 201)

    def test_post_canal_nom_en_double_refuse(self):
        self.assertEqual(self.pro().post('/api/canaux/', {'nom': 'Direct'}, format='json').status_code, 400)

    def test_patch_canal(self):
        self.verifier_route('PATCH', f'/api/canaux/{self.canal.pk}/', {'commission_fixe': '2.50'}, 200)

    def test_delete_canal(self):
        self.verifier_route('DELETE', f'/api/canaux/{self.canal.pk}/', None, 204)

    def test_get_categories(self):
        self.verifier_route('GET', '/api/categories-prestation/')

    def test_post_categorie(self):
        self.verifier_route('POST', '/api/categories-prestation/', {'nom': 'Ongles'}, 201)

    def test_patch_categorie(self):
        self.verifier_route('PATCH', f'/api/categories-prestation/{self.cat.pk}/', {'ordre': 3}, 200)

    def test_delete_categorie_rend_ses_prestations_sans_categorie(self):
        self.p.categorie = self.cat
        self.p.save()
        self.verifier_route('DELETE', f'/api/categories-prestation/{self.cat.pk}/', None, 204)
        self.p.refresh_from_db()
        self.assertIsNone(self.p.categorie)

    def test_get_variantes(self):
        f.variante(self.p, libelle='Ancienne', archivee=True)
        r = self.verifier_route('GET', f'/api/prestations/{self.p.pk}/variantes/?archivee=false')
        self.assertEqual(len(r.data), 1)

    def test_post_variante(self):
        r = self.verifier_route('POST', f'/api/prestations/{self.p.pk}/variantes/',
                                {'libelle': '90 min', 'duree_minutes': 90, 'prix_ttc': '85'}, 201)
        self.assertEqual(self.p.historique_prix.filter(variante_id=r.data['id']).count(), 1)

    def test_patch_variante(self):
        self.verifier_route('PATCH', f'/api/variantes/{self.v.pk}/', {'prix_ttc': '38'}, 200)

    def test_delete_variante(self):
        self.verifier_route('DELETE', f'/api/variantes/{self.v.pk}/', None, 204)

    def test_post_dupliquer(self):
        r = self.verifier_route('POST', f'/api/prestations/{self.p.pk}/dupliquer/', None, 201)
        self.assertNotEqual(r.data['prestation'], self.p.pk)

    def test_post_archiver(self):
        r = self.verifier_route('POST', f'/api/prestations/{self.p.pk}/archiver/', {'archivee': True}, 200)
        self.assertTrue(r.data['archivee'])
        r = self.pro().post(f'/api/prestations/{self.p.pk}/archiver/', {'archivee': False}, format='json')
        self.assertFalse(r.data['archivee'])

    def test_get_historique_prix(self):
        self.pro().patch(f'/api/prestations/{self.p.pk}/', {'prix_ttc': '64.00'}, format='json')
        r = self.verifier_route('GET', f'/api/prestations/{self.p.pk}/historique-prix/')
        self.assertEqual(r.data['count'], 1)


class AideApiTests(AideRoutesMixin, ApiTestCase):
    def test_get_connecteurs(self):
        r = self.verifier_route('GET', '/api/connecteurs/?categorie=paiement')
        self.assertEqual({c['slug'] for c in r.data},
                         {'stripe', 'sumup', 'virement', 'lydia', 'paypal', 'especes', 'cheque'})

    def test_get_connecteurs_masque_les_retires_aux_membres(self):
        TypeConnecteur.objects.create(slug='ancien', nom='Ancien', categorie='autre', statut='retire')
        self.assertNotIn('ancien', {c['slug'] for c in self.pro().get('/api/connecteurs/').data})
        self.assertIn('ancien', {c['slug'] for c in self.admin().get('/api/connecteurs/').data})

    def test_post_connecteur(self):
        self.verifier_route('POST', '/api/connecteurs/', {'slug': 'qonto', 'nom': 'Qonto', 'categorie': 'paiement'},
                            201, client=self.admin())

    def test_patch_connecteur(self):
        t = TypeConnecteur.objects.get(slug='especes')
        self.verifier_route('PATCH', f'/api/connecteurs/{t.pk}/', {'ordre': 5}, 200, client=self.admin())
