"""Tests des règles métier du lot 3 : le cas permis passe, le cas interdit est refusé avec un
message clair."""
import re
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.utils import timezone

from api.models import HistoriquePrix, LigneRdv, PrixCanal, RendezVous, VariantePrestation
from api.models.rdv import tirer_code

from . import fabrique as f
from .outils import AUTRE, PRO, ApiTestCase, resultats


def creer(client_api, cl, debut, duree=60, **extra):
    data = {'client': cl.pk, 'debut': debut.isoformat(), 'fin': (debut + timedelta(minutes=duree)).isoformat(),
            **extra}
    return client_api.post('/api/rdv/', data, format='json')


class CodeDeReferenceDuRDVRuleTests(ApiTestCase):
    def test_code_genere_a_la_creation(self):
        rep = creer(self.pro(), f.client(), timezone.now() + timedelta(days=1))
        self.assertEqual(rep.status_code, 201)
        self.assertRegex(rep.data['code_reference'], r'^[A-HJ-NP-Z2-9]{6}$')

    def test_nouveau_tirage_en_cas_de_collision(self):
        existant = f.rdv(code_reference='AAAAAA')
        tirages = iter(['AAAAAA', 'BBBBBB'])
        with mock.patch('api.models.rdv.tirer_code', side_effect=lambda: next(tirages)):
            r = f.rdv(cl=existant.client)
        self.assertEqual(r.code_reference, 'BBBBBB')

    def test_jamais_modifiable(self):
        r = f.rdv()
        rep = self.pro().patch(f'/api/rdv/{r.pk}/', {'code_reference': 'ZZZZZZ'}, format='json')
        self.assertEqual(rep.status_code, 400)
        self.assertIn('ne se modifie jamais', str(rep.data['code_reference']))
        r.refresh_from_db()
        self.assertNotEqual(r.code_reference, 'ZZZZZZ')

    def test_alphabet_sans_caracteres_ambigus(self):
        for _ in range(200):
            self.assertIsNone(re.search('[O0I1]', tirer_code()))


class ChevauchementDeRDVSignaleRuleTests(ApiTestCase):
    def setUp(self):
        self.cl = f.client()
        self.debut = timezone.now() + timedelta(days=1)
        self.existant = f.rdv(cl=self.cl, debut=self.debut, duree=60)

    def test_sans_chevauchement_pas_d_avertissement(self):
        rep = creer(self.pro(), self.cl, self.debut + timedelta(minutes=60))
        self.assertEqual(rep.status_code, 201)
        self.assertEqual(rep.data['avertissements'], [])

    def test_chevauchement_accepte_mais_signale(self):
        rep = creer(self.pro(), self.cl, self.debut + timedelta(minutes=30))
        self.assertEqual(rep.status_code, 201)
        av = rep.data['avertissements'][0]
        self.assertEqual(av['type'], 'chevauchement')
        self.assertEqual([r['id'] for r in av['rdv']], [self.existant.pk])
        self.assertIn('chevauche', av['message'])

    def test_signale_aussi_a_la_modification(self):
        autre = f.rdv(cl=self.cl, debut=self.debut + timedelta(hours=3))
        rep = self.pro().patch(f'/api/rdv/{autre.pk}/', {'debut': self.debut.isoformat(),
                                                         'fin': (self.debut + timedelta(minutes=45)).isoformat()},
                               format='json')
        self.assertEqual(rep.status_code, 200)
        self.assertEqual(len(rep.data['avertissements']), 1)

    def test_rdv_annule_et_autre_professionnel_ignores(self):
        self.existant.statut = 'annule'
        self.existant.save()
        f.rdv(owner=AUTRE, debut=self.debut)
        rep = creer(self.pro(), self.cl, self.debut)
        self.assertEqual(rep.data['avertissements'], [])


class RDVClotureFigeRuleTests(ApiTestCase):
    def setUp(self):
        self.r = f.rdv(statut='cloture')
        self.ligne = f.ligne(self.r)

    def test_rdv_non_cloture_modifiable(self):
        self.r.statut = 'effectue'
        self.r.save()
        self.assertEqual(self.pro().patch(f'/api/rdv/{self.r.pk}/', {'commentaire': 'x'},
                                          format='json').status_code, 200)

    def test_rdv_cloture_refuse_toute_modification(self):
        rep = self.pro().patch(f'/api/lignes-rdv/{self.ligne.pk}/', {'quantite': 2}, format='json')
        self.assertEqual(rep.status_code, 409)
        self.assertIn('Rouvrez-le', rep.data['detail'])
        self.assertEqual(rep.data['proposition'], 'rouvrir')

    def test_rouvrir_exige_un_motif(self):
        rep = self.pro().post(f'/api/rdv/{self.r.pk}/rouvrir/', {'motif': '  '}, format='json')
        self.assertEqual(rep.status_code, 400)
        self.assertIn('obligatoire', str(rep.data['motif']))
        self.r.refresh_from_db()
        self.assertEqual(self.r.statut, 'cloture')

    def test_rouvrir_trace_l_etat_et_ramene_a_effectue(self):
        rep = self.pro().post(f'/api/rdv/{self.r.pk}/rouvrir/', {'motif': 'Remise oubliée'}, format='json')
        self.assertEqual(rep.status_code, 201)
        self.r.refresh_from_db()
        self.assertEqual(self.r.statut, 'effectue')
        trace = self.r.reouvertures.get()
        self.assertEqual(trace.rouvert_par, PRO)
        self.assertEqual(trace.etat_avant_reouverture['lignes'][0]['prix_unitaire_ttc'], '60.00')
        # Une fois rouvert, il se modifie de nouveau.
        self.assertEqual(self.pro().patch(f'/api/lignes-rdv/{self.ligne.pk}/', {'quantite': 2},
                                          format='json').status_code, 200)


class AvanceDuRDVRuleTests(ApiTestCase):
    def setUp(self):
        self.profil = f.profil(avance_mode_defaut='pourcentage', avance_valeur_defaut=Decimal('30'),
                               avance_nature_defaut='acompte')
        self.cl = f.client()
        self.debut = timezone.now() + timedelta(days=5)

    def test_avance_du_profil_par_defaut(self):
        p = f.prestation(prix='80.00')
        rep = creer(self.pro(), self.cl, self.debut, prestations=[{'prestation': p.pk}])
        self.assertEqual(rep.data['avance_demandee'], '24.00')
        self.assertEqual(rep.data['nature_avance'], 'acompte')

    def test_avance_de_la_prestation_prioritaire(self):
        p = f.prestation(prix='80.00', avance_mode='montant', avance_valeur=Decimal('15'))
        rep = creer(self.pro(), self.cl, self.debut, prestations=[{'prestation': p.pk}])
        self.assertEqual(rep.data['avance_demandee'], '15.00')
        p2 = f.prestation(nom='Pourcent', prix='50.00', avance_mode='pourcentage', avance_valeur=Decimal('50'))
        rep = creer(self.pro(), self.cl, self.debut + timedelta(hours=3), prestations=[{'prestation': p2.pk}])
        self.assertEqual(rep.data['avance_demandee'], '25.00')

    def test_module_avances_inactif_pas_d_avance(self):
        self.profil.modules_actives = {**self.profil.modules_actives, 'avances': False}
        self.profil.save()
        rep = creer(self.pro(), self.cl, self.debut, prestations=[{'prestation': f.prestation().pk}])
        self.assertEqual(rep.data['avance_demandee'], '0.00')

    def test_modifiable_tant_que_non_cloture(self):
        r = f.rdv(cl=self.cl)
        self.assertEqual(self.pro().patch(f'/api/rdv/{r.pk}/', {'avance_demandee': '20'},
                                          format='json').status_code, 200)
        rep = self.pro().patch(f'/api/rdv/{r.pk}/', {'avance_demandee': '-5'}, format='json')
        self.assertEqual(rep.status_code, 400)
        r.statut = 'cloture'
        r.save()
        self.assertEqual(self.pro().patch(f'/api/rdv/{r.pk}/', {'avance_demandee': '10'},
                                          format='json').status_code, 409)

    def test_avance_payee_deduite_a_la_cloture(self):
        r = f.rdv(cl=self.cl, avance_demandee=Decimal('20'))
        f.ligne(r)
        with mock.patch('api.services.crochets.AVANCE_PAYEE', [lambda rdv: Decimal('20')]):
            ecran = self.pro().get(f'/api/rdv/{r.pk}/cloture/').data
            self.assertEqual(ecran['avance_payee'], Decimal('20.00'))
            self.assertEqual(ecran['reste_a_payer'], Decimal('40.00'))
            rep = self.pro().post(f'/api/rdv/{r.pk}/cloturer/', {}, format='json')
        self.assertEqual(rep.data['reste_a_payer'], Decimal('40.00'))


class PrixEtTVAFigesSurLaLigneRuleTests(ApiTestCase):
    def setUp(self):
        self.p = f.prestation(prix='60.00', taux_tva='20')
        self.r = f.rdv()

    def ajouter(self, **data):
        return self.pro().post(f'/api/rdv/{self.r.pk}/lignes/', {'prestation': self.p.pk, **data}, format='json')

    def test_prix_et_tva_copies_a_l_ajout(self):
        rep = self.ajouter()
        self.assertEqual((rep.data['prix_unitaire_ttc'], rep.data['taux_tva']), ('60.00', '20'))

    def test_prix_du_canal_prioritaire(self):
        c = f.canal()
        PrixCanal.objects.create(prestation=self.p, canal=c, prix_ttc=Decimal('70'))
        self.r.canal = c
        self.r.save()
        self.assertEqual(self.ajouter().data['prix_unitaire_ttc'], '70.00')

    def test_changer_la_prestation_ne_change_pas_les_lignes(self):
        ligne_id = self.ajouter().data['id']
        rep = self.pro().patch(f'/api/prestations/{self.p.pk}/', {'prix_ttc': '90', 'taux_tva': '10'}, format='json')
        self.assertEqual(rep.status_code, 200)
        ligne = LigneRdv.objects.get(pk=ligne_id)
        self.assertEqual((ligne.prix_unitaire_ttc, ligne.taux_tva), (Decimal('60.00'), '20'))

    def test_prix_fige_non_modifiable_par_l_api(self):
        ligne_id = self.ajouter(prix_unitaire_ttc='1').data['id']
        self.pro().patch(f'/api/lignes-rdv/{ligne_id}/', {'prix_unitaire_ttc': '1', 'taux_tva': '0'}, format='json')
        ligne = LigneRdv.objects.get(pk=ligne_id)
        self.assertEqual((ligne.prix_unitaire_ttc, ligne.taux_tva), (Decimal('60.00'), '20'))


class ClotureEnUnSeulGesteRuleTests(ApiTestCase):
    def setUp(self):
        self.p = f.prestation()

    def test_cloture_directe_depuis_prevu(self):
        r = f.rdv(statut='prevu')
        f.ligne(r, self.p)
        appels = []
        with mock.patch('api.services.crochets.CLOTURE_EFFETS',
                        [lambda rdv, corps, res, acces: appels.append(rdv.statut)]):
            rep = self.pro().post(f'/api/rdv/{r.pk}/cloturer/', {}, format='json')
        self.assertEqual(rep.status_code, 200)
        self.assertEqual(appels, ['cloture'])
        r.refresh_from_db()
        self.assertEqual(r.statut, 'cloture')

    def test_lignes_definitives_dans_le_meme_geste(self):
        r = f.rdv(statut='confirme')
        ligne = f.ligne(r, self.p)
        retiree = f.ligne(r, f.prestation(nom='Retirée'))
        autre = f.prestation(nom='Ajoutée', prix='20.00')
        rep = self.pro().post(f'/api/rdv/{r.pk}/cloturer/', {'lignes': [
            {'id': ligne.pk, 'quantite': 2}, {'prestation': autre.pk}]}, format='json')
        self.assertEqual(rep.status_code, 200, rep.data)
        self.assertEqual(rep.data['reste_a_payer'], Decimal('140.00'))
        self.assertFalse(LigneRdv.objects.filter(pk=retiree.pk).exists())

    def test_tout_ou_rien(self):
        r = f.rdv(statut='prevu')
        f.ligne(r, self.p)

        def echec(rdv, corps, res, acces):
            raise ValueError('effet en échec')
        with mock.patch('api.services.crochets.CLOTURE_EFFETS', [echec]):
            with self.assertRaises(ValueError):
                self.pro().post(f'/api/rdv/{r.pk}/cloturer/', {'lignes': [{'prestation': self.p.pk}]}, format='json')
        r.refresh_from_db()
        self.assertEqual(r.statut, 'prevu')
        self.assertEqual(r.lignes.count(), 1)

    def test_cloture_refusee_sans_prestation_ou_depuis_a_qualifier(self):
        vide = f.rdv(statut='prevu')
        rep = self.pro().post(f'/api/rdv/{vide.pk}/cloturer/', {}, format='json')
        self.assertEqual(rep.status_code, 400)
        self.assertIn('au moins une prestation', str(rep.data['lignes']))
        r = f.rdv(statut='a_qualifier')
        f.ligne(r, self.p)
        rep = self.pro().post(f'/api/rdv/{r.pk}/cloturer/', {}, format='json')
        self.assertEqual(rep.status_code, 409)
        self.assertIn('Action impossible', rep.data['detail'])


class UnProfessionnelNeVoitQueSesDonneesRuleTests(ApiTestCase):
    def setUp(self):
        self.mien = f.rdv()
        self.sien = f.rdv(owner=AUTRE)

    def test_le_professionnel_voit_ses_rdv(self):
        ids = [r['id'] for r in resultats(self.pro().get('/api/rdv/'))]
        self.assertEqual(ids, [self.mien.pk])

    def test_rdv_d_un_autre_invisible_et_intouchable(self):
        lien = f'/api/rdv/{self.sien.pk}/'
        self.assertEqual(self.pro().get(lien).status_code, 404)
        self.assertEqual(self.pro().patch(lien, {'commentaire': 'x'}, format='json').status_code, 404)
        self.assertEqual(self.pro().delete(lien).status_code, 404)
        self.assertEqual(self.pro().post(f'{lien}cloturer/', {}, format='json').status_code, 404)
        self.assertEqual(self.pro().get(f'/api/clients/{self.sien.client_id}/').status_code, 404)
        self.assertEqual(self.pro().get(f'/api/rdv/?client={self.sien.client_id}').data['count'], 0)

    def test_le_comptable_ne_voit_que_le_partage_actif(self):
        c = self.comptable()
        self.assertEqual([r['id'] for r in resultats(c.get('/api/rdv/'))], [self.mien.pk])
        from api.models import PartageComptable
        PartageComptable.objects.filter(owner_email=PRO).update(actif=False)
        self.assertEqual(c.get('/api/rdv/').status_code, 404)


class PrestationUtiliseeArchiveeJamaisSupprimeeRuleTests(ApiTestCase):
    def setUp(self):
        self.p = f.prestation()
        self.v = f.variante(self.p)

    def test_prestation_jamais_utilisee_supprimee(self):
        self.assertEqual(self.pro().delete(f'/api/prestations/{self.p.pk}/').status_code, 204)

    def test_prestation_utilisee_refusee_avec_proposition_d_archiver(self):
        f.ligne(f.rdv(), self.p)
        rep = self.pro().delete(f'/api/prestations/{self.p.pk}/')
        self.assertEqual(rep.status_code, 409)
        self.assertEqual(rep.data['proposition'], 'archiver')
        self.assertIn('ligne(s) de rendez-vous', rep.data['utilisations'][0])
        self.assertEqual(self.pro().post(f'/api/prestations/{self.p.pk}/archiver/').status_code, 200)
        r = f.rdv()
        rep = self.pro().post(f'/api/rdv/{r.pk}/lignes/', {'prestation': self.p.pk}, format='json')
        self.assertEqual(rep.status_code, 400)
        self.assertIn('archivée', str(rep.data['prestation']))

    def test_variante_utilisee_refusee(self):
        f.ligne(f.rdv(), self.p, variante=self.v)
        rep = self.pro().delete(f'/api/variantes/{self.v.pk}/')
        self.assertEqual(rep.status_code, 409)
        self.assertTrue(VariantePrestation.objects.filter(pk=self.v.pk).exists())


class ChangementDePrixHistoriseRuleTests(ApiTestCase):
    def setUp(self):
        self.p = f.prestation(prix='60.00')
        self.futur = f.rdv(debut=timezone.now() + timedelta(days=3))
        self.ligne_future = f.ligne(self.futur, self.p)
        self.passe = f.rdv(debut=timezone.now() - timedelta(days=3), statut='cloture')
        self.ligne_passee = f.ligne(self.passe, self.p)

    def test_par_defaut_les_rdv_futurs_ne_suivent_pas(self):
        self.pro().patch(f'/api/prestations/{self.p.pk}/', {'prix_ttc': '75'}, format='json')
        self.ligne_future.refresh_from_db()
        self.assertEqual(self.ligne_future.prix_unitaire_ttc, Decimal('60.00'))
        self.assertTrue(HistoriquePrix.objects.filter(prestation=self.p, prix_ttc=Decimal('75')).exists())

    def test_sur_demande_les_rdv_futurs_non_clotures_suivent(self):
        self.pro().patch(f'/api/prestations/{self.p.pk}/', {'prix_ttc': '75', 'rdv_futurs_suivent': True},
                         format='json')
        self.ligne_future.refresh_from_db()
        self.ligne_passee.refresh_from_db()
        self.assertEqual(self.ligne_future.prix_unitaire_ttc, Decimal('75.00'))
        self.assertEqual(self.ligne_passee.prix_unitaire_ttc, Decimal('60.00'))
        self.assertTrue(HistoriquePrix.objects.get(prestation=self.p, prix_ttc=Decimal('75')).rdv_futurs_mis_a_jour)

    def test_variante_suit_aussi_sur_demande(self):
        v = f.variante(self.p, prix='35.00')
        ligne = f.ligne(self.futur, self.p, variante=v, prix_unitaire_ttc=Decimal('35'))
        self.pro().patch(f'/api/variantes/{v.pk}/', {'prix_ttc': '40', 'rdv_futurs_suivent': True}, format='json')
        ligne.refresh_from_db()
        self.ligne_future.refresh_from_db()
        self.assertEqual(ligne.prix_unitaire_ttc, Decimal('40.00'))
        self.assertEqual(self.ligne_future.prix_unitaire_ttc, Decimal('60.00'))


class VarianteSurLaLigneDeRDVRuleTests(ApiTestCase):
    def setUp(self):
        self.p = f.prestation(prix='60.00', duree=60)
        self.v = f.variante(self.p, libelle='30 min', prix='35.00', duree=30)
        self.r = f.rdv()

    def ajouter(self, **data):
        return self.pro().post(f'/api/rdv/{self.r.pk}/lignes/', {'prestation': self.p.pk, **data}, format='json')

    def test_prix_et_duree_de_la_variante(self):
        rep = self.ajouter(variante=self.v.pk)
        self.assertEqual(rep.status_code, 201)
        self.assertEqual(rep.data['prix_unitaire_ttc'], '35.00')
        self.assertEqual(rep.data['duree_minutes'], 30)
        # À la création d'un RDV sans fin, la durée vient de la variante.
        debut = timezone.now() + timedelta(days=4)
        rep = self.pro().post('/api/rdv/', {'client': self.r.client_id, 'debut': debut.isoformat(),
                                            'prestations': [{'prestation': self.p.pk, 'variante': self.v.pk}]},
                              format='json')
        r = RendezVous.objects.get(pk=rep.data['id'])
        self.assertEqual(r.fin - r.debut, timedelta(minutes=30))

    def test_prix_canal_s_applique_apres_la_variante(self):
        c = f.canal()
        PrixCanal.objects.create(prestation=self.p, canal=c, prix_ttc=Decimal('50'))
        self.r.canal = c
        self.r.save()
        self.assertEqual(self.ajouter(variante=self.v.pk).data['prix_unitaire_ttc'], '50.00')

    def test_variante_archivee_ou_inactive_refusee(self):
        self.v.archivee = True
        self.v.save()
        rep = self.ajouter(variante=self.v.pk)
        self.assertEqual(rep.status_code, 400)
        self.assertIn('archivée ou inactive', str(rep.data['variante']))
        inactive = f.variante(self.p, libelle='90 min', active=False)
        self.assertEqual(self.ajouter(variante=inactive.pk).status_code, 400)

    def test_variante_d_une_autre_prestation_refusee(self):
        autre = f.variante(f.prestation(nom='Autre'), libelle='Autre')
        rep = self.ajouter(variante=autre.pk)
        self.assertEqual(rep.status_code, 400)
        self.assertIn('n’appartient pas', str(rep.data['variante']))
