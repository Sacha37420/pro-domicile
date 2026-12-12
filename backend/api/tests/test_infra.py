"""Tests de l'outillage commun : file des tâches de fond (DECISIONS.md, D2) et client storage."""
from datetime import timedelta
from unittest import mock

import requests
from django.test import TestCase, override_settings
from django.utils import timezone

from api import storage_client, taches
from api.models import TacheFond

from .outils import PRO


class TachesFondInfraTests(TestCase):
    def setUp(self):
        self.appels = []
        taches.REGISTRE['_test_ok'] = taches.Definition('_test_ok', lambda t: self.appels.append(t.objet_id),
                                                        one_per='Objet')
        taches.REGISTRE['_test_ko'] = taches.Definition('_test_ko', self._echoue)
        taches.REGISTRE['_test_plan'] = taches.Definition('_test_plan', lambda t: None, every=3600)

    def tearDown(self):
        for nom in ('_test_ok', '_test_ko', '_test_plan'):
            taches.REGISTRE.pop(nom, None)

    @staticmethod
    def _echoue(t):
        raise requests.ConnectionError('https://secret.exemple/?cle=abc')

    def test_la_tache_tourne_hors_de_la_requete(self):
        t = taches.lancer('_test_ok', 7, PRO)
        self.assertEqual(self.appels, [])
        self.assertEqual(taches.executer_en_attente(), 1)
        self.assertEqual(self.appels, [7])
        t.refresh_from_db()
        self.assertEqual(t.statut, 'reussie')

    def test_un_second_lancement_concurrent_est_refuse(self):
        taches.lancer('_test_ok', 7, PRO)
        with self.assertRaises(taches.TacheDejaEnCours):
            taches.lancer('_test_ok', 7, PRO)
        taches.lancer('_test_ok', 8, PRO)  # un autre objet passe
        self.assertIsNone(taches.lancer_si_libre('_test_ok', 7, PRO))

    def test_un_echec_est_enregistre_avec_un_message_fixe(self):
        t = taches.lancer('_test_ko')
        taches.executer_en_attente()
        t.refresh_from_db()
        self.assertEqual(t.statut, 'echouee')
        self.assertEqual(t.message, taches.MSG_ECHEC)
        self.assertNotIn('secret', t.message)

    def test_planification(self):
        self.assertIn('_test_plan', taches.planifier())
        self.assertNotIn('_test_plan', taches.planifier())
        TacheFond.objects.filter(nom='_test_plan').update(cree_le=timezone.now() - timedelta(hours=2))
        self.assertIn('_test_plan', taches.planifier())


@override_settings(KEYCLOAK_ADMIN_CLIENT_SECRET='', KEYCLOAK_ISSUER_URI='http://keycloak:8080/realms/ssolab')
class StorageClientTests(TestCase):
    def test_non_configure_rend_un_message_lisible(self):
        storage_client._jeton.update(valeur='', expire=0)
        with self.assertRaises(storage_client.StorageIndisponible) as ctx:
            storage_client.deposer(PRO, 'x.pdf', b'x', 'application/pdf')
        self.assertEqual(str(ctx.exception), storage_client.MSG_NON_CONFIGURE)

    def test_une_erreur_reseau_ne_laisse_pas_passer_l_url(self):
        with mock.patch('api.storage_client._token', return_value='j'), \
                mock.patch('api.storage_client.requests.get', side_effect=requests.ConnectionError('http://interne/?k=1')):
            with self.assertRaises(storage_client.StorageIndisponible) as ctx:
                storage_client.lire(PRO, 'x.pdf')
        self.assertEqual(str(ctx.exception), storage_client.MSG_INDISPONIBLE)

    def test_espace_par_professionnel(self):
        e = storage_client.espace(PRO)
        self.assertTrue(e.startswith('pro-domicile-'))
        self.assertEqual(e, storage_client.espace(PRO.upper()))
        self.assertNotIn('@', e)


class EnTetesSecuriteTests(TestCase):
    def test_security_middleware_en_tete(self):
        from django.conf import settings
        self.assertEqual(
            settings.MIDDLEWARE[0], 'django.middleware.security.SecurityMiddleware')

    def test_nosniff_sur_une_reponse(self):
        r = self.client.get('/api/me/')
        self.assertEqual(r.headers.get('X-Content-Type-Options'), 'nosniff')
