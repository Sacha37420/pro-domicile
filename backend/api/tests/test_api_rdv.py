"""Tests d'API du lot 3 : chaque route, avec les quatre cas de cloisonnement, puis le contenu."""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from ..models import RendezVous
from . import fabrique as f
from .outils import ApiTestCase, resultats


class RendezVousApiTests(ApiTestCase):
    def setUp(self):
        self.cl = f.client()
        self.p = f.prestation()

    def nouveau(self, statut='prevu'):
        r = f.rdv(cl=self.cl, statut=statut)
        f.ligne(r, self.p)
        return r

    def test_liste(self):
        r = self.nouveau()
        rep = self.verifier_route('GET', '/api/rdv/', attendu=200)
        self.assertEqual([x['id'] for x in resultats(rep)], [r.pk])

    def test_liste_filtree(self):
        demain = self.nouveau()
        plus_tard = f.rdv(cl=self.cl, debut=timezone.now() + timedelta(days=10), statut='confirme')
        jour = timezone.localdate(demain.debut).isoformat()
        ids = lambda q: [x['id'] for x in resultats(self.pro().get(f'/api/rdv/?{q}'))]  # noqa: E731
        self.assertEqual(ids(f'du={jour}&au={jour}'), [demain.pk])
        self.assertEqual(ids('statut=confirme'), [plus_tard.pk])
        self.assertEqual(ids(f'client={self.cl.pk}'), [demain.pk, plus_tard.pk])
        self.assertEqual(self.pro().get('/api/rdv/?du=hier').status_code, 400)
        self.assertEqual(self.pro().get('/api/rdv/?statut=inconnu').status_code, 400)

    def test_creation(self):
        debut = timezone.now() + timedelta(days=2)
        rep = self.verifier_route('POST', '/api/rdv/', {
            'client': self.cl.pk, 'debut': debut.isoformat(), 'prestations': [{'prestation': self.p.pk}]},
            attendu=201)
        self.assertEqual(rep.data['statut'], 'a_qualifier')
        self.assertEqual(len(rep.data['lignes']), 1)
        self.assertEqual(rep.data['montant_attendu_ttc'], '60.00')
        self.assertEqual(rep.data['avertissements'], [])
        # Sans fin, la fin vient de la durée des prestations (60 min).
        self.assertIn('fin', rep.data)
        self.assertEqual(rep.data['fin'][:16], (debut + timedelta(minutes=60)).astimezone(
            timezone.get_current_timezone()).isoformat()[:16])

    def test_creation_qualifiee_a_la_saisie(self):
        corps = {'client': self.cl.pk, 'debut': (timezone.now() + timedelta(days=2)).isoformat(),
                 'prestations': [{'prestation': self.p.pk}]}
        rep = self.pro().post('/api/rdv/', {**corps, 'qualifier': True}, format='json')
        self.assertEqual(rep.status_code, 201, rep.data)
        self.assertEqual(rep.data['statut'], 'prevu')
        self.assertNotIn('qualifier', rep.data)
        self.assertEqual(len(rep.data['lignes']), 1)
        rdv = RendezVous.objects.get(pk=rep.data['id'])
        self.assertEqual(rdv.statut, 'prevu')
        # Déjà qualifié : absent de « À traiter », et la clôture ne demande pas d'autre étape.
        self.assertEqual(self.pro().get('/api/a-traiter/?type=rdv_a_qualifier').data['total'], 0)
        self.assertEqual(self.pro().post(f'/api/rdv/{rdv.pk}/qualifier/', {}, format='json').status_code, 409)
        # Refusé explicitement : le RDV reste à qualifier.
        rep = self.pro().post('/api/rdv/', {**corps, 'qualifier': False}, format='json')
        self.assertEqual((rep.status_code, rep.data['statut']), (201, 'a_qualifier'))

    def test_qualifier_ne_passe_pas_par_la_modification(self):
        r = self.nouveau('a_qualifier')
        rep = self.pro().patch(f'/api/rdv/{r.pk}/', {'qualifier': True}, format='json')
        self.assertEqual(rep.status_code, 400)
        r.refresh_from_db()
        self.assertEqual(r.statut, 'a_qualifier')

    def test_creation_sans_fin_ni_prestation_refusee(self):
        rep = self.pro().post('/api/rdv/', {'client': self.cl.pk, 'debut': timezone.now().isoformat()},
                              format='json')
        self.assertEqual(rep.status_code, 400)
        self.assertIn('fin', rep.data)

    def test_creation_avec_la_prestation_d_un_autre_refusee(self):
        autre_p = f.prestation(owner='autre.pro@exemple.fr')
        rep = self.pro().post('/api/rdv/', {'client': self.cl.pk, 'debut': timezone.now().isoformat(),
                                            'prestations': [{'prestation': autre_p.pk}]}, format='json')
        self.assertEqual(rep.status_code, 400)

    def test_creation_avec_le_client_d_un_autre_refusee(self):
        rep = self.pro().post('/api/rdv/', {'client': f.client(owner='autre.pro@exemple.fr').pk,
                                            'debut': timezone.now().isoformat(),
                                            'fin': (timezone.now() + timedelta(hours=1)).isoformat()}, format='json')
        self.assertEqual(rep.status_code, 400)

    def test_lecture(self):
        r = self.nouveau()
        rep = self.verifier_route('GET', f'/api/rdv/{r.pk}/', attendu=200)
        self.assertEqual(rep.data['code_reference'], r.code_reference)
        self.assertEqual(rep.data['lignes'][0]['prestation_nom'], 'Soin du visage')

    def test_modification(self):
        r = self.nouveau()
        rep = self.verifier_route('PATCH', f'/api/rdv/{r.pk}/', {'commentaire': 'Digicode 42'}, attendu=200)
        self.assertEqual(rep.data['commentaire'], 'Digicode 42')
        self.assertIsNotNone(rep.data['modifie_dans_app_le'])

    def test_modification_adresse_d_un_autre_client_refusee(self):
        r = self.nouveau()
        a = f.adresse(f.client(nom='Autre'))
        rep = self.pro().patch(f'/api/rdv/{r.pk}/', {'adresse': a.pk}, format='json')
        self.assertEqual(rep.status_code, 400)

    def test_suppression(self):
        r = self.nouveau()
        self.verifier_route('DELETE', f'/api/rdv/{r.pk}/', attendu=204)

    def test_ajout_de_ligne(self):
        r = self.nouveau()
        rep = self.verifier_route('POST', f'/api/rdv/{r.pk}/lignes/', {'prestation': self.p.pk, 'quantite': 2},
                                  attendu=201)
        self.assertEqual(rep.data['prix_unitaire_ttc'], '60.00')
        self.assertEqual(rep.data['montant_ttc'], '120.00')

    def test_modification_de_ligne(self):
        ligne = self.nouveau().lignes.first()
        rep = self.verifier_route('PATCH', f'/api/lignes-rdv/{ligne.pk}/', {'remise': '10'}, attendu=200)
        self.assertEqual(rep.data['montant_ttc'], '50.00')
        rep = self.pro().patch(f'/api/lignes-rdv/{ligne.pk}/', {'remise': '500'}, format='json')
        self.assertEqual(rep.status_code, 400)
        rep = self.pro().patch(f'/api/lignes-rdv/{ligne.pk}/', {'prestation': f.prestation(nom='B').pk},
                               format='json')
        self.assertEqual(rep.status_code, 400)

    def test_suppression_de_ligne(self):
        ligne = self.nouveau().lignes.first()
        self.verifier_route('DELETE', f'/api/lignes-rdv/{ligne.pk}/', attendu=204)

    def test_qualifier(self):
        r = self.nouveau('a_qualifier')
        self.verifier_route('POST', f'/api/rdv/{r.pk}/qualifier/', attendu=200)

    def test_qualifier_avec_une_prestation(self):
        r = f.rdv(cl=self.cl, statut='a_qualifier')
        rep = self.pro().post(f'/api/rdv/{r.pk}/qualifier/', {'prestation': self.p.pk}, format='json')
        self.assertEqual(rep.status_code, 200)
        self.assertEqual(len(rep.data['lignes']), 1)

    def test_ignorer(self):
        self.verifier_route('POST', f'/api/rdv/{self.nouveau("a_qualifier").pk}/ignorer/', attendu=200)

    def importe(self, titre='Martin Julie — Soin du visage'):
        return f.rdv(cl=self.cl, statut='a_qualifier', source='ical', identifiant_externe=f'evt-{titre}',
                     agenda_externe='ical', titre_externe=titre)

    def test_qualifier_toujours_cree_une_regle_d_import(self):
        from api.models import RegleImport
        r = self.importe()
        autre_client = f.client(nom='Durand')
        adr = f.adresse(autre_client)
        rep = self.pro().post(f'/api/rdv/{r.pk}/qualifier/', {'prestation': self.p.pk, 'toujours': True,
                                                              'client': autre_client.pk, 'adresse': adr.pk},
                              format='json')
        self.assertEqual(rep.status_code, 200, rep.data)
        self.assertEqual((rep.data['client'], rep.data['adresse']), (autre_client.pk, adr.pk))
        regle = RegleImport.objects.get()
        self.assertEqual((regle.agenda_source, regle.motif_titre, regle.action, regle.prestation_defaut_id),
                         ('ical', 'Soin du visage', 'qualifier_avec_prestation', self.p.pk))

    def test_qualifier_toujours_sans_prestation_refuse(self):
        rep = self.pro().post(f'/api/rdv/{self.importe().pk}/qualifier/', {'toujours': True}, format='json')
        self.assertEqual(rep.status_code, 400)
        self.assertIn('prestation', rep.data)

    def test_qualifier_avec_le_client_d_un_autre_refuse(self):
        etranger = f.client(owner='autre@exemple.fr')
        rep = self.pro().post(f'/api/rdv/{self.importe().pk}/qualifier/', {'client': etranger.pk}, format='json')
        self.assertEqual(rep.status_code, 400)

    def test_ignorer_toujours_cree_une_regle_d_import(self):
        from api.models import RegleImport
        r = self.importe('Réunion d’équipe')
        self.assertEqual(self.pro().post(f'/api/rdv/{r.pk}/ignorer/', {'toujours': True}, format='json').status_code, 200)
        regle = RegleImport.objects.get()
        self.assertEqual((regle.motif_titre, regle.action), ('Réunion d’équipe', 'ignorer'))

    def test_ignorer_toujours_d_un_rdv_de_l_app_refuse(self):
        rep = self.pro().post(f'/api/rdv/{self.nouveau("a_qualifier").pk}/ignorer/', {'toujours': True}, format='json')
        self.assertEqual(rep.status_code, 400)

    def test_confirmer(self):
        self.verifier_route('POST', f'/api/rdv/{self.nouveau().pk}/confirmer/', attendu=200)

    def test_effectuer(self):
        self.verifier_route('POST', f'/api/rdv/{self.nouveau("confirme").pk}/effectuer/', attendu=200)

    def test_annuler(self):
        self.verifier_route('POST', f'/api/rdv/{self.nouveau().pk}/annuler/', attendu=200)

    def test_non_honore(self):
        self.verifier_route('POST', f'/api/rdv/{self.nouveau().pk}/non-honore/', attendu=200)

    def test_ecran_de_cloture(self):
        r = self.nouveau()
        rep = self.verifier_route('GET', f'/api/rdv/{r.pk}/cloture/', attendu=200)
        for cle in ('lignes', 'avance_payee', 'reste_a_payer', 'sorties_stock', 'paiements_candidats'):
            self.assertIn(cle, rep.data)
        self.assertEqual(rep.data['reste_a_payer'], Decimal('60.00'))
        self.assertTrue(rep.data['cloturable'])

    def test_cloturer(self):
        r = self.nouveau()
        rep = self.verifier_route('POST', f'/api/rdv/{r.pk}/cloturer/', {}, attendu=200)
        self.assertEqual(rep.data['statut'], 'cloture')
        self.assertIsNone(rep.data['facture'])
        self.assertEqual(rep.data['reste_a_payer'], Decimal('60.00'))

    def test_rouvrir(self):
        r = self.nouveau('cloture')
        rep = self.verifier_route('POST', f'/api/rdv/{r.pk}/rouvrir/', {'motif': 'Erreur'}, attendu=201)
        self.assertEqual(rep.data['etat_avant_reouverture']['statut'], 'cloture')
        self.assertEqual(len(rep.data['etat_avant_reouverture']['lignes']), 1)

    def test_reouvertures(self):
        self.verifier_route('GET', f'/api/rdv/{self.nouveau().pk}/reouvertures/', attendu=200)

    def test_lignes_du_rdv(self):
        rep = self.verifier_route('GET', f'/api/rdv/{self.nouveau().pk}/lignes/', attendu=200)
        self.assertEqual(len(rep.data), 1)

    # ── Lot 5 : annulation et avances ──
    def test_annuler_avec_issue(self):
        r = self.nouveau()
        rep = self.verifier_route('POST', f'/api/rdv/{r.pk}/annuler/', {'initiative': 'pro', 'motif': 'Malade'},
                                  attendu=200)
        self.assertEqual(rep.data['statut'], 'annule')
        self.assertEqual(rep.data['annulation']['initiative'], 'pro')
        self.assertEqual(rep.data['issue_proposee'], 'remboursee')  # aucune avance payée

    def test_annulation_proposee(self):
        r = self.nouveau()
        rep = self.verifier_route('GET', f'/api/rdv/{r.pk}/annulation-proposee/?initiative=client', attendu=200)
        for cle in ('issue_proposee', 'montant', 'dans_delai_sans_frais', 'nature_avance'):
            self.assertIn(cle, rep.data)
        self.assertEqual(self.pro().get(f'/api/rdv/{r.pk}/annulation-proposee/').status_code, 400)
        r.refresh_from_db()
        self.assertEqual(r.statut, 'prevu')  # rien n'est écrit

    def test_reservations_payees(self):
        r = f.rdv(cl=self.cl, avance_demandee=Decimal('20.00'))
        rep = self.verifier_route('GET', '/api/reservations-payees/', attendu=200)
        self.assertEqual([x['rdv'] for x in rep.data['results']], [r.pk])
        self.assertEqual(rep.data['results'][0]['etat'], 'a_recevoir')


    def test_post_lien_paiement(self):
        from .test_liens_paiement import faux_stripe, rdv_a_payer, stripe_connecte
        stripe_connecte()
        r = rdv_a_payer()
        with faux_stripe():
            rep = self.verifier_route('POST', f'/api/rdv/{r.pk}/lien-paiement/', {'nature': 'arrhes', 'montant': '30.00'},
                                      attendu=201)
        self.assertEqual(set(rep.data) >= {'url', 'nature', 'montant'}, True)

class AccueilApiTests(ApiTestCase):
    def test_aujourdhui(self):
        maintenant = timezone.localtime()
        debut = maintenant.replace(hour=23, minute=0, second=0, microsecond=0) - timedelta(hours=1)
        cl = f.client()
        f.adresse(cl)
        r = f.rdv(cl=cl, debut=debut, adresse=cl.adresses.first())
        f.ligne(r)
        f.ligne(f.rdv(cl=cl, debut=debut - timedelta(hours=2), statut='annule'))
        f.rdv(cl=cl, debut=debut - timedelta(days=3), statut='a_qualifier')
        rep = self.verifier_route('GET', '/api/aujourdhui/', attendu=200)
        for cle in ('km', 'attendu', 'tournee', 'encaisse', 'a_traiter', 'minutes_route'):
            self.assertIn(cle, rep.data)
        self.assertEqual([t['rdv'] for t in rep.data['tournee']], [r.pk])
        self.assertEqual(rep.data['attendu'], Decimal('60.00'))
        self.assertIn('Paris', rep.data['tournee'][0]['adresse'])
        self.assertGreaterEqual(rep.data['a_traiter'], 1)

    def test_aujourdhui_pour_une_date(self):
        rep = self.pro().get('/api/aujourdhui/?date=2026-01-15')
        self.assertEqual(rep.status_code, 200)
        self.assertEqual(rep.data['tournee'], [])
        self.assertEqual(self.pro().get('/api/aujourdhui/?date=demain').status_code, 400)

    def test_le_comptable_lit_l_accueil_du_professionnel(self):
        self.assertEqual(self.comptable().get('/api/aujourdhui/').status_code, 200)

    # ── Lot 5 : liste « À traiter » ──
    def test_a_traiter(self):
        f.rdv(statut='a_qualifier')
        f.paiement()
        rep = self.verifier_route('GET', '/api/a-traiter/', attendu=200)
        types = {e['type'] for e in rep.data['elements']}
        self.assertEqual(rep.data['total'], len(rep.data['elements']))
        self.assertTrue({'rdv_a_qualifier', 'paiement_non_affecte'} <= types)
        for e in rep.data['elements']:
            for cle in ('type', 'gravite', 'texte', 'lien'):
                self.assertIn(cle, e)
        filtre = self.pro().get('/api/a-traiter/?type=paiement_non_affecte').data
        self.assertEqual({e['type'] for e in filtre['elements']}, {'paiement_non_affecte'})
