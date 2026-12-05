"""Tests du lot 14 : liens de paiement Stripe créés depuis le RDV, affectation en lien direct,
relance des avances non payées. L'API Stripe et l'envoi d'email sont simulés."""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.test import TestCase
from django.utils import timezone

from api import taches
from api.models import Affectation, LienPaiement, Paiement
from api.services import a_traiter
from api.services import liens_paiement as svc

from . import fabrique as f
from .outils import PRO, ApiTestCase
from .test_bons_stripe import WebhookMixin, charge, connexion_stripe, evenement

D = Decimal


def reponse(status=200, data=None):
    r = mock.Mock()
    r.status_code = status
    r.json.return_value = data or {}
    return r


def faux_stripe(status=200):
    """Simule POST /v1/prices puis POST /v1/payment_links."""
    def post(url, data=None, **kw):
        if status != 200:
            return reponse(status, {'error': {'message': 'secret https://api.stripe.com/v1/x'}})
        if url.endswith('/prices'):
            return reponse(data={'id': 'price_1'})
        return reponse(data={'id': 'plink_1', 'url': 'https://buy.stripe.com/test_lien'})
    return mock.patch('api.services.stripe.requests.post', side_effect=post)


def rdv_a_payer(heures=24, avance='30.00', email='julie@exemple.fr', **kw):
    cl = f.client(email=email)
    r = f.rdv(cl=cl, debut=timezone.now() + timedelta(hours=heures), avance_demandee=D(avance), **kw)
    f.ligne(r)  # 60 € TTC
    return r


def stripe_connecte(**kw):
    return connexion_stripe(cle='rk_test_cle', etat='connectee', **kw)


class LiensDePaiementGeneresDepuisLeRDVRuleTests(WebhookMixin, ApiTestCase):
    def test_lien_cree_avec_le_rdv_dans_les_metadonnees(self):
        stripe_connecte()
        r = rdv_a_payer()
        with faux_stripe() as post:
            rep = self.pro().post(f'/api/rdv/{r.pk}/lien-paiement/', {}, format='json')
        self.assertEqual(rep.status_code, 201, rep.data)
        self.assertEqual((rep.data['url'], rep.data['nature'], rep.data['montant']),
                         ('https://buy.stripe.com/test_lien', 'arrhes', D('30.00')))  # arrhes par défaut, avance restante
        corps_prix, corps_lien = post.call_args_list[0].kwargs['data'], post.call_args_list[1].kwargs['data']
        self.assertEqual(corps_prix['unit_amount'], '3000')
        self.assertIn(r.code_reference, corps_prix['product_data[name]'])
        self.assertEqual((corps_lien['metadata[rendez_vous_id]'], corps_lien['metadata[code]'],
                          corps_lien['payment_intent_data[metadata][rendez_vous_id]']),
                         (str(r.pk), r.code_reference, str(r.pk)))
        self.assertIn('Arrhes', corps_lien['custom_text[submit][message]'])  # nature écrite sur la page de paiement
        self.assertEqual(corps_lien['restrictions[completed_sessions][limit]'], '1')
        self.assertTrue(LienPaiement.objects.filter(rendez_vous=r, identifiant_stripe='plink_1').exists())

    def test_paiement_recu_affecte_en_lien_direct(self):
        stripe_connecte()
        r = rdv_a_payer()
        with faux_stripe():
            svc.creer_lien(r, 'acompte', '30')
        session = {'id': 'cs_1', 'payment_status': 'paid', 'payment_intent': 'pi_1', 'payment_link': 'plink_1',
                   'metadata': {}, 'amount_total': 3000}
        with mock.patch('api.services.stripe.charge_de', return_value=charge(montant=3000)), \
                mock.patch('api.services.stripe.nature_declaree', return_value=None):
            rep = self.poster(evenement(type_='checkout.session.completed', obj=session))
            taches.executer_en_attente()
        self.assertEqual(rep.status_code, 200)
        p = Paiement.objects.get(source='stripe')
        self.assertEqual(p.nature, 'acompte')
        a = Affectation.objects.get(paiement=p)
        self.assertEqual((a.rendez_vous_id, a.methode, a.validee, a.montant_affecte), (r.pk, 'lien_direct', True, D('30.00')))

    def test_refus_avec_un_message_clair(self):
        r = rdv_a_payer()
        rep = self.pro().post(f'/api/rdv/{r.pk}/lien-paiement/', {}, format='json')
        self.assertEqual(rep.status_code, 409)  # Stripe non connecté
        self.assertIn('Stripe n’est pas connecté', rep.data['detail'])
        stripe_connecte()
        for statut in ('cloture', 'annule'):
            r2 = rdv_a_payer(statut=statut)
            rep = self.pro().post(f'/api/rdv/{r2.pk}/lien-paiement/', {}, format='json')
            self.assertEqual(rep.status_code, 409, statut)
        rep = self.pro().post(f'/api/rdv/{r.pk}/lien-paiement/', {'nature': 'solde', 'montant': '500'}, format='json')
        self.assertEqual(rep.status_code, 400)
        self.assertIn('reste à payer', str(rep.data['montant']))
        sans_avance = rdv_a_payer(avance='0')
        rep = self.pro().post(f'/api/rdv/{sans_avance.pk}/lien-paiement/', {}, format='json')
        self.assertEqual(rep.status_code, 400)  # rien à payer en avance
        self.assertEqual(self.comptable().post(f'/api/rdv/{r.pk}/lien-paiement/', {}, format='json').status_code, 403)
        self.assertFalse(LienPaiement.objects.exists())

    def test_cle_en_lecture_seule(self):
        stripe_connecte()
        r = rdv_a_payer()
        with faux_stripe(status=403):
            rep = self.pro().post(f'/api/rdv/{r.pk}/lien-paiement/', {}, format='json')
        self.assertEqual(rep.status_code, 409)
        self.assertIn('Payment Links', rep.data['detail'])
        self.assertNotIn('https://api.stripe.com', rep.data['detail'])

    def test_envoi_par_email(self):
        stripe_connecte()
        r = rdv_a_payer()
        with faux_stripe():
            rep = self.pro().post(f'/api/rdv/{r.pk}/lien-paiement/', {'envoyer_email': True}, format='json')
        self.assertIsNotNone(rep.data['envoye_le'])
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('https://buy.stripe.com/test_lien', mail.outbox[0].body)
        self.assertIn(r.code_reference, mail.outbox[0].body)


class RelanceDesAvancesNonPayeesRuleTests(ApiTestCase):
    def test_avance_non_payee_dans_a_traiter_avec_le_bouton(self):
        f.profil()
        r = rdv_a_payer(heures=24)
        rdv_a_payer(heures=24 * 5)  # trop loin : pas encore
        elements = [e for e in a_traiter.elements(PRO) if e['type'] == 'avance_non_payee']
        self.assertEqual([e['action']['rdv'] for e in elements], [r.pk])
        self.assertEqual(elements[0]['action']['type'], 'renvoyer_lien_paiement')

    def test_avance_payee_n_est_plus_relancee(self):
        f.profil()
        r = rdv_a_payer(heures=24)
        f.affectation(f.paiement(montant='30.00', nature='arrhes'), r)
        self.assertFalse([e for e in a_traiter.elements(PRO) if e['type'] == 'avance_non_payee'])

    def test_renvoyer_le_lien_par_email(self):
        f.profil()
        stripe_connecte()
        r = rdv_a_payer(heures=24)
        with faux_stripe():
            lien = svc.creer_lien(r)
        rep = self.pro().post(f'/api/rdv/{r.pk}/lien-paiement/', {'renvoyer': lien['id']}, format='json')
        self.assertEqual(rep.status_code, 200, rep.data)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(LienPaiement.objects.count(), 1)  # renvoyé, pas recréé
        rep = self.pro().get(f'/api/rdv/{r.pk}/lien-paiement/')
        self.assertIsNotNone(rep.data[0]['envoye_le'])

    def test_client_sans_email_refuse(self):
        f.profil()
        stripe_connecte()
        r = rdv_a_payer(heures=24, email='')
        with faux_stripe():
            lien = svc.creer_lien(r)
        rep = self.pro().post(f'/api/rdv/{r.pk}/lien-paiement/', {'renvoyer': lien['id']}, format='json')
        self.assertEqual(rep.status_code, 400)
        self.assertIn('pas d’email', str(rep.data))
        self.assertEqual(len(mail.outbox), 0)


class AvancesNonPayeesJobTests(TestCase):
    def test_la_tache_recense_hors_de_la_requete(self):
        f.profil()
        rdv_a_payer(heures=24)
        t = taches.lancer('avances_non_payees')
        taches.executer_en_attente()
        t.refresh_from_db()
        self.assertEqual((t.statut, t.message), ('reussie', '1 avance(s) à relancer.'))
        self.assertEqual(taches.REGISTRE['avances_non_payees'].every, 86400)

    def test_un_echec_est_enregistre_et_visible(self):
        f.profil()
        t = taches.lancer('avances_non_payees')
        with mock.patch('api.services.liens_paiement.avances_a_relancer', side_effect=RuntimeError('panne')):
            taches.executer_en_attente()
        t.refresh_from_db()
        self.assertEqual(t.statut, 'echouee')
        self.assertIn('avances', t.message)
