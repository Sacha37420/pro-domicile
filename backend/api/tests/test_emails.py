"""Emails au client par oauth-hub (DECISIONS.md, D27) : compte de la personne connectée, nom affiché,
adresse de réponse, et surtout échec d'envoi qui n'annule ni ne masque rien. oauth-hub est simulé."""
from unittest import mock

import requests
from django.db import connection
from django.test import override_settings
from django.utils import timezone

from api import storage_client
from api.models import Facture, LienPaiement
from api.services import liens_paiement as svc_liens

from . import fabrique as f
from .outils import PRO, ApiTestCase
from .test_liens_paiement import faux_stripe, rdv_a_payer, reponse, stripe_connecte

KC, HUB = 'http://faux-keycloak/token', 'http://faux-hub/api/mail/send'
PANNE = (409, {'code': 'no_smtp', 'detail': "Aucun compte d'envoi.", 'manage_url': '/oauth-hub/email'})
AVIS = {'message': "Aucun compte d'envoi.", 'manage_url': '/oauth-hub/email', 'manage_label': "Régler l'envoi d'emails"}


@override_settings(EMAIL_BACKEND='api.lab_mail.LabMailBackend', LAB_AI_OAUTH_HUB_URL='http://faux-hub',
                   LAB_AI_SERVICE_CLIENT_ID='pro-domicile-admin', LAB_AI_SERVICE_CLIENT_SECRET='svc-secret',
                   LAB_AI_KEYCLOAK_TOKEN_URL=KC)
class EmailsTestCase(ApiTestCase):
    def setUp(self):
        self.hub = (200, {'sent': True, 'source': 'user', 'refused': []})
        self.envois = []
        self.transactions = []  # profondeur de transaction (au-delà de celle du test) à chaque effet externe
        base = len(connection.savepoint_ids)

        def poster(url, **kw):
            if url == KC:
                return reponse(data={'access_token': 'jeton-service'})
            self.assertEqual(url, HUB)
            self.envois.append(kw)
            self.transactions.append(('email', len(connection.savepoint_ids) - base))
            if isinstance(self.hub, Exception):
                raise self.hub
            return reponse(*self.hub)

        def deposer(owner, chemin, contenu, ct):
            self.transactions.append(('pdf', len(connection.savepoint_ids) - base))
            return chemin

        self.depot = mock.Mock(side_effect=deposer)
        # `requests` est un module partagé : seul le nom vu par lab_mail est remplacé, pas `requests.post`.
        faux = mock.Mock(wraps=requests, post=mock.Mock(side_effect=poster), ReadTimeout=requests.ReadTimeout,
                         RequestException=requests.RequestException)
        for p in (mock.patch('api.lab_mail.requests', faux), mock.patch.object(storage_client, 'deposer', self.depot)):
            p.start()
            self.addCleanup(p.stop)

    def verifier_personne(self, client):
        """Le jeton transmis est celui, exact, de la requête ; les réponses vont au professionnel."""
        attendu = client._credentials['HTTP_AUTHORIZATION'].removeprefix('Bearer ')
        self.assertEqual(self.envois[-1]['headers']['X-Lab-User-Token'], attendu)
        self.assertEqual(self.envois[-1]['headers']['Authorization'], 'Bearer jeton-service')
        self.assertEqual(self.envois[-1]['json']['reply_to'], PRO)


class FactureEmailTests(EmailsTestCase):
    def setUp(self):
        super().setUp()
        self.profil = f.profil_factures()
        self.r = f.rdv(cl=f.client(email='julie@exemple.fr'))
        f.ligne(self.r)
        self.fa = f.facture(r=self.r)

    def emettre(self, email=True, client=None):
        return (client or self.pro()).post(f'/api/factures/{self.fa.pk}/emettre/', {'envoyer_email': email}, format='json')

    def test_part_avec_le_compte_de_la_personne_connectee(self):
        c = self.pro()
        rep = self.emettre(client=c)
        self.assertEqual((rep.status_code, rep.data['statut'], rep.data['message']), (200, 'envoyee', ''))
        self.assertNotIn('manage_url', rep.data)
        self.verifier_personne(c)
        # Le numéro est validé avant le PDF, le PDF avant l'email ; l'email garde le seul verrou anti-double envoi.
        self.assertEqual(self.transactions, [('pdf', 0), ('email', 1)])
        self.assertEqual(self.envois[0]['json']['to'], ['julie@exemple.fr'])
        self.assertEqual(self.envois[0]['json']['from_name'], 'Pro Domicile')  # raison sociale inconnue

    def test_raison_sociale_lisible_comme_nom_affiche(self):
        for nom in ('Beauté à domicile', 'Durand, Élodie "Léa" (Lyon) & Fils', 'L’Atelier \\ d’Anaïs <3', 'a@b.fr, c; d:'):
            with self.subTest(nom):
                self.profil.raison_sociale = nom
                self.profil.save()
                self.fa = f.facture(r=self.r)
                self.assertEqual(self.emettre().data['statut'], 'envoyee')
                self.assertEqual(self.envois[-1]['json']['from_name'], nom)

    def test_echec_laisse_la_facture_emise_puis_nouvel_essai(self):
        self.hub = PANNE
        rep = self.emettre()
        self.assertEqual(rep.status_code, 200, rep.data)
        self.fa.refresh_from_db()
        numero = self.fa.numero
        self.assertTrue(numero)
        self.assertEqual(dict(rep.data), {'numero': numero, 'statut': 'emise', 'pdf': f'factures/{numero}.pdf', **AVIS})
        self.assertEqual((self.fa.statut, self.fa.pdf), ('emise', f'factures/{numero}.pdf'))
        rep = self.emettre()  # toujours en panne : toujours émise, même numéro
        self.assertEqual((rep.data['statut'], rep.data['numero']), ('emise', numero))
        self.hub = (200, {'sent': True})
        rep = self.emettre()
        self.assertEqual((rep.data['statut'], rep.data['numero'], rep.data['message']), ('envoyee', numero, ''))
        self.assertEqual(self.depot.call_count, 1)
        nb = len(self.envois)
        self.assertEqual(self.emettre().status_code, 409)  # déjà envoyée : rien ne repart
        self.assertEqual(len(self.envois), nb)

    def test_oauth_hub_trop_lent(self):
        self.hub = requests.ReadTimeout('http://faux-hub')
        rep = self.emettre()
        self.assertEqual((rep.status_code, rep.data['statut']), (200, 'emise'))
        self.assertIn('peut-être parti', rep.data['message'])
        self.assertNotIn('manage_url', rep.data)

    def test_pdf_et_email_en_echec_les_deux_raisons(self):
        self.hub = PANNE
        self.depot.side_effect = storage_client.StorageIndisponible('PDF non déposé.')
        rep = self.emettre()
        self.assertEqual((rep.data['statut'], rep.data['pdf'], rep.data['message']),
                         ('emise', None, "PDF non déposé. Aucun compte d'envoi."))

    def test_client_sans_email_refuse_avant_tout_effet(self):
        self.r.client.email = ''
        self.r.client.save()
        self.assertEqual(self.emettre().status_code, 400)
        self.fa.refresh_from_db()
        self.assertEqual((self.fa.statut, self.fa.numero), ('brouillon', None))
        self.depot.assert_not_called()
        self.assertEqual(self.envois, [])


class ClotureQuiFactureTests(EmailsTestCase):
    def setUp(self):
        super().setUp()
        f.profil_factures()
        self.r = f.rdv(cl=f.client(email='julie@exemple.fr'), debut=timezone.now(), statut='confirme')
        f.ligne(self.r)

    def cloturer(self, **corps):
        with self.captureOnCommitCallbacks(execute=True):
            return self.pro().post(f'/api/rdv/{self.r.pk}/cloturer/', {'facturer': True, **corps}, format='json')

    def test_pdf_depose_une_fois_la_cloture_validee(self):
        rep = self.cloturer()
        self.assertEqual(rep.status_code, 200, rep.data)
        fa = Facture.objects.get(pk=rep.data['facture'])
        self.assertEqual((fa.statut, fa.pdf), ('emise', f'factures/{fa.numero}.pdf'))
        self.assertEqual(self.envois, [])  # la clôture n'envoie rien d'elle-même

    def test_cloture_refusee_ne_depose_rien(self):
        from api.erreurs import Conflit
        from api.services import crochets

        def refuse(*a):
            raise Conflit('Effet suivant refusé.')
        with mock.patch.object(crochets, 'CLOTURE_EFFETS', [*crochets.CLOTURE_EFFETS, refuse]):
            self.assertEqual(self.cloturer().status_code, 409)
        self.assertFalse(Facture.objects.exists())
        self.depot.assert_not_called()

    def test_storage_en_panne_n_annule_pas_la_cloture(self):
        self.depot.side_effect = storage_client.StorageIndisponible('panne')
        self.assertEqual(self.cloturer().status_code, 200)
        self.r.refresh_from_db()
        self.assertEqual((self.r.statut, Facture.objects.get().statut), ('cloture', 'emise'))


class LienPaiementEmailTests(EmailsTestCase):
    def setUp(self):
        super().setUp()
        f.profil()
        stripe_connecte()
        self.r = rdv_a_payer()

    def poster(self, corps, client=None):
        with faux_stripe():
            return (client or self.pro()).post(f'/api/rdv/{self.r.pk}/lien-paiement/', corps, format='json')

    def test_lien_cree_et_envoye_avec_le_compte_de_la_personne(self):
        c = self.pro()
        rep = self.poster({'envoyer_email': True}, c)
        self.assertEqual((rep.status_code, rep.data['message']), (201, ''))
        self.assertIsNotNone(rep.data['envoye_le'])
        self.verifier_personne(c)
        self.assertEqual(self.transactions, [('email', 0)])  # lien déjà validé en base

    def test_echec_a_la_creation_le_lien_reste(self):
        self.hub = PANNE
        rep = self.poster({'envoyer_email': True})
        self.assertEqual(rep.status_code, 201, rep.data)
        self.assertEqual({k: rep.data[k] for k in AVIS}, AVIS)
        self.assertEqual((rep.data['url'], rep.data['envoye_le']), ('https://buy.stripe.com/test_lien', None))
        self.assertIsNone(LienPaiement.objects.get(pk=rep.data['id']).envoye_le)

    def test_echec_au_renvoi_puis_nouvel_essai(self):
        with faux_stripe():
            lien = svc_liens.creer_lien(self.r)
        self.hub = PANNE
        rep = self.poster({'renvoyer': lien['id']})
        self.assertEqual(rep.status_code, 502)
        self.assertEqual(rep.data, {'code': 'mail_error', 'detail': AVIS['message'], 'manage_url': AVIS['manage_url'],
                                    'manage_label': AVIS['manage_label']})
        self.assertIsNone(LienPaiement.objects.get().envoye_le)
        self.hub = requests.ReadTimeout('http://faux-hub')
        self.assertEqual(self.poster({'renvoyer': lien['id']}).status_code, 504)
        self.hub = (200, {'sent': True})
        c = self.pro()
        rep = self.poster({'renvoyer': lien['id']}, c)
        self.assertEqual(rep.status_code, 200, rep.data)
        self.assertIsNotNone(LienPaiement.objects.get().envoye_le)  # un seul lien, envoyé
        self.verifier_personne(c)
