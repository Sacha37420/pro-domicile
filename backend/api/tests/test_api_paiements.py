"""Tests d'API du lot 5 : chaque route, avec les quatre cas de cloisonnement, puis le contenu."""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.utils import timezone

from api import storage_client, taches

from . import fabrique as f
from .outils import ApiTestCase, resultats


class PaiementsApiTests(ApiTestCase):
    def setUp(self):
        self.r = f.rdv()
        f.ligne(self.r)

    @mock.patch.object(taches, 'lancer_si_libre')
    def test_saisie_manuelle(self, lancer):
        rep = self.verifier_route('POST', '/api/paiements/manuel/', {
            'moyen': 'virement', 'montant_brut': '60.00', 'date_encaissement': timezone.now().isoformat(),
            'libelle': 'VIR Martin'}, attendu=201)
        self.assertEqual(rep.data['source'], 'manuel')
        self.assertRegex(rep.data['empreinte_chainage'], r'^[0-9a-f]{64}$')
        self.assertEqual(rep.data['affectations'], [])
        # Sans RDV : le rapprochement part en tâche de fond (après la transaction).
        self.assertTrue(all(c.args[0] == 'rapprocher' for c in lancer.call_args_list))

    def test_saisie_depuis_le_rdv_affecte_directement(self):
        rep = self.pro().post('/api/paiements/manuel/', {
            'moyen': 'especes', 'montant_brut': '60.00', 'date_encaissement': timezone.now().isoformat(),
            'rendez_vous': self.r.pk}, format='json')
        self.assertEqual(rep.status_code, 201, rep.data)
        self.assertEqual(len(rep.data['affectations']), 1)
        a = rep.data['affectations'][0]
        self.assertEqual((a['methode'], a['validee'], a['montant_affecte']), ('saisie_depuis_rdv', True, '60.00'))

    def test_correction_de_signe_inverse(self):
        p = f.paiement(montant='60.00')
        f.affectation(p, self.r)
        rep = self.pro().post('/api/paiements/manuel/', {
            'moyen': 'especes', 'montant_brut': '-20.00', 'date_encaissement': timezone.now().isoformat(),
            'corrige': p.pk}, format='json')
        self.assertEqual(rep.status_code, 201, rep.data)
        self.assertEqual(rep.data['corrige'], p.pk)
        self.assertEqual(rep.data['affectations'][0]['montant_affecte'], '-20.00')
        trop = self.pro().post('/api/paiements/manuel/', {
            'moyen': 'especes', 'montant_brut': '-50.00', 'date_encaissement': timezone.now().isoformat(),
            'corrige': p.pk}, format='json')
        self.assertEqual(trop.status_code, 400)
        meme_signe = self.pro().post('/api/paiements/manuel/', {
            'moyen': 'especes', 'montant_brut': '5.00', 'date_encaissement': timezone.now().isoformat(),
            'corrige': p.pk}, format='json')
        self.assertEqual(meme_signe.status_code, 400)

    def test_liste(self):
        p = f.paiement()
        f.paiement(nature='arrhes', moyen='virement')
        rep = self.verifier_route('GET', '/api/paiements/', attendu=200)
        self.assertEqual(len(resultats(rep)), 2)
        ids = lambda q: [x['id'] for x in resultats(self.pro().get(f'/api/paiements/?{q}'))]  # noqa: E731
        self.assertEqual(len(ids('nature=arrhes')), 1)
        self.assertEqual(len(ids('non_affectes=true')), 2)
        f.affectation(p, self.r)
        self.assertEqual(len(ids('non_affectes=true')), 1)
        jour = timezone.localdate().isoformat()
        self.assertEqual(len(ids(f'du={jour}&au={jour}')), 2)

    def test_detail(self):
        p = f.paiement()
        f.affectation(p, self.r, score=Decimal('0.95'), methode='score_auto')
        rep = self.verifier_route('GET', f'/api/paiements/{p.pk}/', attendu=200)
        self.assertEqual(rep.data['affectations'][0]['score'], '0.950')
        self.assertEqual(rep.data['reste_a_affecter'], '0.00')

    def test_verifier_chaine(self):
        f.paiement()
        f.paiement()
        rep = self.verifier_route('GET', '/api/paiements/verifier-chaine/', attendu=200)
        self.assertTrue(rep.data['intacte'])


class AffectationsApiTests(ApiTestCase):
    def setUp(self):
        self.r = f.rdv()
        f.ligne(self.r)
        self.p = f.paiement()

    def test_a_traiter(self):
        a = f.affectation(self.p, self.r, validee=False, score=Decimal('0.5'), methode='score_auto')
        rep = self.verifier_route('GET', '/api/affectations/a-traiter/', attendu=200)
        self.assertEqual([x['id'] for x in resultats(rep)], [a.pk])

    def test_valider(self):
        a = f.affectation(self.p, self.r, validee=False)
        rep = self.verifier_route('POST', f'/api/affectations/{a.pk}/valider/', attendu=200)
        self.assertTrue(rep.data['validee'])

    def test_rejeter(self):
        a = f.affectation(self.p, self.r, validee=False)
        rep = self.verifier_route('POST', f'/api/affectations/{a.pk}/rejeter/', attendu=200)
        self.assertIsNotNone(rep.data['rejetee_le'])
        a.refresh_from_db()
        self.assertFalse(a.validee)
        self.assertEqual(self.p.reste_a_affecter(), Decimal('60.00'))

    def test_creation_manuelle(self):
        rep = self.verifier_route('POST', '/api/affectations/', {'paiement': self.p.pk, 'rendez_vous': self.r.pk},
                                  attendu=201)
        self.assertEqual((rep.data['methode'], rep.data['validee'], rep.data['montant_affecte']),
                         ('manuelle', True, '60.00'))

    def test_repartition_d_un_versement_de_plateforme(self):
        r2 = f.rdv(cl=self.r.client, debut=timezone.now() + timedelta(days=2))
        f.ligne(r2)
        v = f.paiement(montant='100.00', nature='versement_plateforme', moyen='virement')
        rep = self.pro().post('/api/affectations/', {'paiement': v.pk, 'repartition': [
            {'rendez_vous': self.r.pk, 'montant_affecte': '50.00', 'frais_affectes': '10.00'},
            {'rendez_vous': r2.pk, 'montant_affecte': '50.00', 'frais_affectes': '10.00'}]}, format='json')
        self.assertEqual(rep.status_code, 201, rep.data)
        self.assertEqual([x['frais_affectes'] for x in rep.data], ['10.00', '10.00'])
        self.assertEqual(v.reste_a_affecter(), Decimal('0'))

    def test_rapprochement(self):
        p = f.paiement(montant='60.00', moyen='virement', libelle=f'VIR {self.r.code_reference}')
        rep = self.verifier_route('GET', '/api/rapprochement/', attendu=200)
        ids = [x['id'] for x in rep.data['paiements']]
        self.assertIn(p.pk, ids)
        candidats = rep.data['candidats'][p.pk]
        self.assertEqual(candidats[0]['rendez_vous'], self.r.pk)
        self.assertTrue(candidats[0]['raisons'])

    def test_get_diagnostic_sources(self):
        f.affectation(self.p, self.r, methode='saisie_depuis_rdv')
        f.paiement(montant='12.00')  # non affecté
        rep = self.verifier_route('GET', '/api/diagnostic-sources/', attendu=200)
        manuel = rep.data['par_source'][0]
        self.assertEqual((manuel['source'], manuel['paiements'], manuel['affectes'], manuel['non_affectes']),
                         ('manuel', 2, 1, 1))
        self.assertEqual(manuel['par_methode']['saisie_depuis_rdv'], {'nombre': 1, 'pct': Decimal('50.00')})
        self.assertEqual(self.pro().get('/api/diagnostic-sources/?du=hier').status_code, 400)
        self.assertEqual(self.comptable().get('/api/diagnostic-sources/').status_code, 200)


@mock.patch.object(storage_client, 'deposer', side_effect=lambda o, c, b, t: c)
class FacturesApiTests(ApiTestCase):
    def setUp(self):
        f.profil_factures()
        self.cl = f.client(email='julie@exemple.fr')
        self.r = f.rdv(cl=self.cl)
        f.ligne(self.r)

    def test_emettre(self, deposer):
        fa = f.facture(r=self.r)
        rep = self.verifier_route('POST', f'/api/factures/{fa.pk}/emettre/', {}, attendu=200)
        self.assertEqual(rep.data['numero'], f'F{timezone.localdate().year}-00001')
        self.assertEqual(rep.data['pdf'], f"factures/{rep.data['numero']}.pdf")
        deposer.assert_called_once()

    def test_emettre_sans_storage_garde_le_numero(self, deposer):
        deposer.side_effect = storage_client.StorageIndisponible('Service de fichiers indisponible.')
        fa = f.facture(r=self.r)
        rep = self.pro().post(f'/api/factures/{fa.pk}/emettre/', {}, format='json')
        self.assertEqual(rep.status_code, 200)
        self.assertEqual(rep.data['statut'], 'emise')
        self.assertTrue(rep.data['message'])
        self.assertIsNone(rep.data['pdf'])

    def test_liste(self, _):
        f.facture(r=self.r)
        f.facture(cl=self.cl, statut='emise', numero='F-1')
        rep = self.verifier_route('GET', '/api/factures/', attendu=200)
        self.assertEqual(len(resultats(rep)), 2)
        self.assertEqual(len(resultats(self.pro().get('/api/factures/?statut=emise'))), 1)

    def test_creation(self, _):
        rep = self.verifier_route('POST', '/api/factures/', {'client': self.cl.pk, 'rendez_vous': self.r.pk,
                                                             'date': timezone.localdate().isoformat()}, attendu=201)
        self.assertEqual(rep.data['totaux_par_taux']['20']['ttc'], '60.00')

    def test_creation_avec_le_rdv_d_un_autre_client_refusee(self, _):
        autre = f.client(nom='Autre')
        rep = self.pro().post('/api/factures/', {'client': autre.pk, 'rendez_vous': self.r.pk,
                                                 'date': timezone.localdate().isoformat()}, format='json')
        self.assertEqual(rep.status_code, 400)

    def test_lecture(self, _):
        fa = f.facture(r=self.r)
        rep = self.verifier_route('GET', f'/api/factures/{fa.pk}/', attendu=200)
        self.assertEqual(rep.data['rdv_code'], self.r.code_reference)

    def test_modification(self, _):
        fa = f.facture(r=self.r)
        rep = self.verifier_route('PATCH', f'/api/factures/{fa.pk}/', {'date': '2026-11-30'}, attendu=200)
        self.assertEqual(rep.data['date'], '2026-11-30')

    def test_pdf_relu_par_l_api(self, _):
        fa = f.facture(r=self.r)
        self.assertEqual(self.pro().get(f'/api/factures/{fa.pk}/pdf/').status_code, 404)
        self.pro().post(f'/api/factures/{fa.pk}/emettre/', {}, format='json')
        with mock.patch.object(storage_client, 'lire', return_value=(b'%PDF-1.4 test', 'application/pdf')) as lire:
            rep = self.verifier_route('GET', f'/api/factures/{fa.pk}/pdf/', attendu=200)
        self.assertEqual(rep['Content-Type'], 'application/pdf')
        self.assertEqual(rep.content, b'%PDF-1.4 test')
        self.assertEqual(lire.call_args.args[1], f'factures/F{timezone.localdate().year}-00001.pdf')

    def test_avoir(self, _):
        fa = f.facture(r=self.r)
        self.pro().post(f'/api/factures/{fa.pk}/emettre/', {}, format='json')
        rep = self.verifier_route('POST', f'/api/factures/{fa.pk}/avoir/', {}, attendu=201)
        avoir = self.pro().get(f"/api/factures/{rep.data['avoir']}/").data
        self.assertEqual((avoir['type'], avoir['total_ttc'], avoir['facture_origine']), ('avoir', '-60.00', fa.pk))
        emis = self.pro().post(f"/api/factures/{rep.data['avoir']}/emettre/", {}, format='json')
        self.assertEqual(emis.data['numero'], f'F{timezone.localdate().year}-00002')


class AnnulationApiTests(ApiTestCase):
    """Complète RendezVousApiTests (annulation) ; voir aussi IssueProposeeALAnnulationRuleTests."""

    def test_reservations_payees_par_etat(self):
        r = f.rdv(avance_demandee=Decimal('20.00'), nature_avance='arrhes')
        rep = self.pro().get('/api/reservations-payees/?etat=a_recevoir')
        self.assertEqual([x['rdv'] for x in rep.data['results']], [r.pk])
        self.assertEqual(self.pro().get('/api/reservations-payees/?etat=inconnu').status_code, 400)
