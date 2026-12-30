"""Tests du lot 16 : écriture des RDV dans l'agenda quand l'app fait foi (Google, Outlook), tâche
ecrire_agenda (file simulée, jeton de l'utilisateur), lecture Outlook. Aucun appel réseau."""
import json
from datetime import timedelta
from datetime import timezone as dt_timezone
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from api import oauth_hub_client, taches
from api.models import ArticleAide, Connexion, ProfilPro, RendezVous, TacheFond, TypeConnecteur
from api.services import a_traiter
from api.services import agenda as ag
from api.services import ecriture_agenda as ecr

from . import fabrique as f
from .outils import AUTRE, PRO, ApiTestCase

AGENDA = 'pro@group.calendar.google.com'


class Reponse:
    def __init__(self, code=200, data=None):
        self.status_code, self._data = code, data
        self.content = b'' if data is None else json.dumps(data).encode()

    def json(self):
        return self._data


def connexion(slug='google_agenda', owner=PRO, ecriture=AGENDA, **kw):
    kw.setdefault('agendas_selectionnes', [ecriture] if ecriture else [])
    return Connexion.objects.create(owner_email=owner, type=TypeConnecteur.objects.get(slug=slug),
                                    agenda_ecriture=ecriture, etat='connectee', **kw)


def fait_foi(qui, owner=PRO):
    p = f.profil(owner=owner)
    ProfilPro.objects.filter(pk=p.pk).update(agenda_qui_fait_foi=qui)


def ecritures(owner=PRO):
    return TacheFond.objects.filter(nom=ecr.NOM, owner_email=owner)


class EnvoisMixin:
    """Simule oauth-hub et les API d'agenda ; garde les appels faits."""

    def executer(self, reponses=None, owner=PRO, jeton='JETON-KEYCLOAK'):
        self.appels = []
        reponses = list(reponses or [Reponse(200, {'id': 'evt-1', 'etag': '"e1"'})])

        def requete(methode, url, json=None, timeout=None, headers=None):
            self.appels.append((methode, url, json, headers))
            return reponses.pop(0) if len(reponses) > 1 else reponses[0]
        with mock.patch.object(oauth_hub_client, 'jeton_amont', return_value='JETON-AMONT') as amont, \
                mock.patch('api.services.ecriture_agenda.requests.request', side_effect=requete):
            compte = ecr.executer_ecritures(owner, jeton)
        self.amont = amont
        return compte


class EcritureVersLAgendaQuandLAppFaitFoiRuleTests(EnvoisMixin, ApiTestCase):
    def setUp(self):
        self.cl = f.client()
        self.p = f.prestation()

    def creer(self):
        r = self.pro().post('/api/rdv/', {'client': self.cl.pk, 'debut': (timezone.now() + timedelta(days=2)).isoformat(),
                                          'prestations': [{'prestation': self.p.pk}]}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        return RendezVous.objects.get(pk=r.data['id'])

    def test_cas_permis_creation_deplacement_annulation_ecrits_quand_l_app_fait_foi(self):
        fait_foi('app')
        connexion()
        rdv = self.creer()
        self.assertEqual(ecritures().filter(objet_id=rdv.pk, statut='en_attente').count(), 1)
        self.assertEqual(self.executer(), {'reussies': 1, 'echouees': 0})
        methode, url, corps, entetes = self.appels[0]
        self.assertEqual((methode, url), ('POST', f'{ag.GOOGLE}/calendars/pro%40group.calendar.google.com/events'))
        self.assertEqual(corps['summary'], f'Martin Julie — {self.p.nom}')
        self.assertIn(rdv.code_reference, corps['description'])
        self.assertEqual(entetes['Authorization'], 'Bearer JETON-AMONT')
        rdv.refresh_from_db()
        self.assertEqual((rdv.identifiant_externe, rdv.agenda_externe, rdv.etag_externe, rdv.source),
                         ('evt-1', AGENDA, '"e1"', 'app'))
        # Déplacement : PATCH du même événement.
        nouveau = (rdv.debut + timedelta(hours=2)).isoformat()
        self.assertEqual(self.pro().patch(f'/api/rdv/{rdv.pk}/', {'debut': nouveau, 'fin': (rdv.fin + timedelta(hours=2)).isoformat()},
                                          format='json').status_code, 200)
        self.executer([Reponse(200, {'id': 'evt-1', 'etag': '"e2"'})])
        self.assertEqual(self.appels[0][:2], ('PATCH', f'{ag.GOOGLE}/calendars/pro%40group.calendar.google.com/events/evt-1'))
        rdv.refresh_from_db()
        self.assertEqual(rdv.etag_externe, '"e2"')
        # Annulation : l'événement est retiré.
        self.pro().post(f'/api/rdv/{rdv.pk}/qualifier/', {}, format='json')
        self.executer([Reponse(200, {'id': 'evt-1', 'etag': '"e3"'})])
        self.assertEqual(self.pro().post(f'/api/rdv/{rdv.pk}/annuler/', {}, format='json').status_code, 200)
        self.executer([Reponse(204)])
        self.assertEqual(self.appels[0][0], 'DELETE')

    def test_cas_interdit_l_agenda_externe_fait_foi_rien_n_est_jamais_ecrit(self):
        fait_foi('agenda_externe')
        connexion()
        rdv = self.creer()
        self.pro().patch(f'/api/rdv/{rdv.pk}/', {'commentaire': 'x'}, format='json')
        self.assertFalse(ecritures().exists())
        self.assertEqual(self.executer(), {'reussies': 0, 'echouees': 0})
        self.assertEqual(self.appels, [])
        self.assertIsNone(ecr.signaler(rdv))

    def test_ical_jamais_ecrit(self):
        fait_foi('app')
        c = Connexion(owner_email=PRO, type=TypeConnecteur.objects.get(slug='ical'), agenda_ecriture='x')
        c.poser_secret('url_ical', 'https://agenda.exemple.fr/a.ics')
        c.save()
        self.creer()
        self.assertFalse(ecritures().exists())

    def test_sans_agenda_d_ecriture_rien_n_est_mis_en_file(self):
        fait_foi('app')
        connexion(ecriture='')
        self.creer()
        self.assertFalse(ecritures().exists())

    def test_rdv_importe_d_un_autre_agenda_jamais_recopie(self):
        fait_foi('app')
        connexion()
        rdv = f.rdv(source='ical', identifiant_externe='uid-1', agenda_externe='ical')
        self.assertIsNone(ecr.signaler(rdv))

    def test_rdv_importe_de_l_agenda_d_ecriture_seules_les_heures_sont_reecrites(self):
        fait_foi('app')
        connexion()
        rdv = f.rdv(source='google', identifiant_externe='g9', agenda_externe=AGENDA)
        ecr.signaler(rdv)
        self.executer([Reponse(200, {'id': 'g9', 'etag': '"z"'})])
        methode, url, corps, _ = self.appels[0]
        self.assertEqual((methode, sorted(corps)), ('PATCH', ['end', 'start']))
        rdv.refresh_from_db()
        self.assertEqual((rdv.source, rdv.identifiant_externe, rdv.etag_externe), ('google', 'g9', '"z"'))

    def test_conflit_resolu_en_gardant_l_app_reecrit_l_agenda(self):
        fait_foi('app')
        connexion()
        rdv = f.rdv(identifiant_externe='evt-1', agenda_externe=AGENDA)
        from api.models import ConflitAgenda
        c = ConflitAgenda.objects.create(rendez_vous=rdv, detecte_le=timezone.now(), version_app={},
                                         version_agenda={'etag': '"v2"'})
        self.assertEqual(self.pro().post(f'/api/conflits-agenda/{c.pk}/resoudre/', {'choix': 'garder_app'},
                                         format='json').status_code, 200)
        self.assertEqual(ecritures().filter(objet_id=rdv.pk).count(), 1)

    def test_suppression_d_un_rdv_ecrit_retire_l_evenement(self):
        fait_foi('app')
        connexion()
        rdv = f.rdv(identifiant_externe='evt-7', agenda_externe=AGENDA)
        self.assertEqual(self.pro().delete(f'/api/rdv/{rdv.pk}/').status_code, 204)
        self.executer([Reponse(204)])
        self.assertEqual(self.appels[0][:2], ('DELETE', f'{ag.GOOGLE}/calendars/pro%40group.calendar.google.com/events/evt-7'))

    def test_annuler_un_rdv_a_qualifier_importe_retire_l_evenement(self):
        fait_foi('app')
        connexion()
        rdv = f.rdv(statut='a_qualifier', source='google', identifiant_externe='g8', agenda_externe=AGENDA)
        rep = self.pro().post(f'/api/rdv/{rdv.pk}/annuler/', {'initiative': 'client'}, format='json')
        self.assertEqual((rep.status_code, rep.data['statut']), (200, 'annule'))
        self.assertEqual(rep.data['annulation']['initiative'], 'client')
        self.executer([Reponse(204)])
        self.assertEqual(self.appels[0][:2], ('DELETE', f'{ag.GOOGLE}/calendars/pro%40group.calendar.google.com/events/g8'))

    def test_outlook_ecrit_par_microsoft_graph(self):
        fait_foi('app')
        connexion(slug='outlook', ecriture='CAL-1')
        rdv = self.creer()
        with self.settings(OAUTH_HUB_SLUG_MICROSOFT='microsoft'):
            self.executer([Reponse(201, {'id': 'AAMk', '@odata.etag': 'W/"x"'})])
        methode, url, corps, _ = self.appels[0]
        self.assertEqual((methode, url), ('POST', f'{ag.GRAPH}/me/calendars/CAL-1/events'))
        self.assertEqual(corps['start']['timeZone'], 'UTC')
        self.assertEqual(self.amont.call_args.args, ('JETON-KEYCLOAK', 'microsoft'))
        rdv.refresh_from_db()
        self.assertEqual((rdv.identifiant_externe, rdv.etag_externe), ('AAMk', 'W/"x"'))

    def test_evenement_ecrit_par_l_app_jamais_reimporte_en_double(self):
        fait_foi('app')
        c = connexion()
        rdv = self.creer()
        self.executer()
        rdv.refresh_from_db()
        e = ag.Evenement(id='evt-1', agenda=AGENDA, titre='Martin Julie — Soin', debut=rdv.debut, fin=rdv.fin, etag='"e1"')
        self.assertEqual(ag.importer_evenement(c, e), 'inchange')
        self.assertEqual(RendezVous.objects.filter(owner_email=PRO).count(), 1)


class EcrireAgendaJobTests(EnvoisMixin, ApiTestCase):
    def setUp(self):
        fait_foi('app')
        self.c = connexion()
        self.rdv = f.rdv(statut='prevu')
        f.ligne(self.rdv)

    def test_la_tache_fait_son_travail_hors_de_la_requete(self):
        t = ecr.signaler(self.rdv)
        self.assertEqual(t.statut, 'en_attente')  # la requête ne fait que mettre en file
        self.executer()
        t.refresh_from_db()
        self.assertEqual((t.statut, t.message), ('reussie', 'Événement créé dans l’agenda.'))

    def test_le_worker_ne_prend_pas_l_ecriture_sans_session(self):
        t = ecr.signaler(self.rdv)
        self.assertEqual(taches.executer_en_attente(), 0)
        t.refresh_from_db()
        self.assertEqual(t.statut, 'en_attente')

    def test_le_jeton_amont_n_est_jamais_garde(self):
        ecr.signaler(self.rdv)
        self.executer()
        valeurs = json.dumps([list(TacheFond.objects.values()), list(Connexion.objects.values()),
                              list(RendezVous.objects.values())], default=str)
        self.assertNotIn('JETON-AMONT', valeurs)
        self.assertNotIn('JETON-KEYCLOAK', valeurs)

    def test_echec_enregistre_et_visible_jamais_silencieux(self):
        t = ecr.signaler(self.rdv)
        self.executer([Reponse(403, {'error': 'forbidden'})])
        t.refresh_from_db()
        self.assertEqual((t.statut, t.message), ('echouee', ag.MSG['ecriture_refusee']))
        self.c.refresh_from_db()
        self.assertEqual((self.c.etat, self.c.dernier_message_erreur), ('erreur', ag.MSG['ecriture_refusee']))
        types = [e['type'] for e in a_traiter.elements(PRO)]
        self.assertIn('ecriture_agenda_echouee', types)
        self.assertIn('connexion_en_erreur', types)

    def test_echec_reseau_message_fixe_sans_url(self):
        import requests
        t = ecr.signaler(self.rdv)
        with mock.patch.object(oauth_hub_client, 'jeton_amont', return_value='A'), \
                mock.patch('api.services.ecriture_agenda.requests.request',
                           side_effect=requests.ConnectionError('https://www.googleapis.com/secret?x=1')):
            ecr.executer_ecritures(PRO, 'J')
        t.refresh_from_db()
        self.assertEqual(t.message, ag.MSG['google_indisponible'])

    def test_echec_retente_a_la_session_suivante(self):
        t = ecr.signaler(self.rdv)
        self.executer([Reponse(500)])
        t.refresh_from_db()
        self.assertEqual(t.statut, 'echouee')
        self.executer()
        t.refresh_from_db()
        self.assertEqual(t.statut, 'reussie')
        self.assertNotIn('ecriture_agenda_echouee', [e['type'] for e in a_traiter.elements(PRO)])

    def test_second_lancement_concurrent_refuse(self):
        ecr.signaler(self.rdv)
        with self.assertRaises(taches.TacheDejaEnCours):
            taches.lancer(ecr.NOM, self.rdv.pk, PRO)
        self.assertIsNone(ecr.signaler(self.rdv))  # l'écriture en attente écrira le dernier état
        self.assertEqual(ecritures().count(), 1)

    def test_compte_google_non_relie_connexion_a_reconnecter(self):
        t = ecr.signaler(self.rdv)
        with mock.patch.object(oauth_hub_client, 'jeton_amont', side_effect=oauth_hub_client.PasRelie('https://hub/c')):
            ecr.executer_ecritures(PRO, 'J')
        t.refresh_from_db()
        self.c.refresh_from_db()
        self.assertEqual((t.statut, self.c.etat), ('echouee', 'a_reconnecter'))

    def test_les_ecritures_d_un_autre_professionnel_ne_sont_pas_executees(self):
        fait_foi('app', owner=AUTRE)
        connexion(owner=AUTRE)
        r = f.rdv(owner=AUTRE)
        t = ecr.signaler(r)
        self.executer(owner=PRO)
        t.refresh_from_db()
        self.assertEqual(t.statut, 'en_attente')

    def test_evenement_supprime_dans_l_agenda_recree(self):
        RendezVous.objects.filter(pk=self.rdv.pk).update(identifiant_externe='old', agenda_externe=AGENDA)
        ecr.signaler(self.rdv)
        self.executer([Reponse(404), Reponse(200, {'id': 'neuf', 'etag': '"n"'})])
        self.assertEqual([a[0] for a in self.appels], ['PATCH', 'POST'])
        self.rdv.refresh_from_db()
        self.assertEqual(self.rdv.identifiant_externe, 'neuf')


class AgendaEcrireApiTests(EnvoisMixin, ApiTestCase):
    def test_post_agenda_ecrire(self):
        fait_foi('app')
        connexion()
        r = f.rdv()
        ecr.signaler(r)
        with mock.patch.object(oauth_hub_client, 'jeton_amont', return_value='A'), \
                mock.patch('api.services.ecriture_agenda.requests.request',
                           return_value=Reponse(200, {'id': 'e', 'etag': '"1"'})):
            rep = self.verifier_route('POST', '/api/agenda/ecrire/')
        self.assertEqual(rep.data, {'reussies': 1, 'echouees': 0})

    def test_refuse_au_comptable(self):
        self.assertEqual(self.comptable().post('/api/agenda/ecrire/', {}, format='json').status_code, 403)

    def test_synchroniser_termine_d_abord_les_ecritures(self):
        fait_foi('app')
        connexion()
        r = f.rdv()
        t = ecr.signaler(r)
        with mock.patch.object(oauth_hub_client, 'jeton_amont', return_value='A'), \
                mock.patch('api.services.ecriture_agenda.requests.request',
                           return_value=Reponse(200, {'id': 'e', 'etag': '"1"'})), \
                mock.patch.object(ag, '_google', return_value={'items': []}):
            self.assertEqual(self.pro().post('/api/agenda/synchroniser/', {}, format='json').status_code, 200)
        t.refresh_from_db()
        self.assertEqual(t.statut, 'reussie')


class OutlookLectureTests(ApiTestCase):
    def page(self, debut):
        fin = debut + timedelta(hours=1)
        fmt = '%Y-%m-%dT%H:%M:%S.0000000'
        return {'value': [
            {'id': 'o1', 'subject': 'Martin Julie — Soin', '@odata.etag': 'W/"1"', 'isCancelled': False,
             'start': {'dateTime': debut.astimezone(dt_timezone.utc).strftime(fmt), 'timeZone': 'UTC'},
             'end': {'dateTime': fin.astimezone(dt_timezone.utc).strftime(fmt), 'timeZone': 'UTC'},
             'location': {'displayName': '1 rue de la Paix'}, 'bodyPreview': '06 12 34 56 78'},
            {'id': 'o2', 'isAllDay': True, 'start': {'dateTime': '2026-01-01T00:00:00.0000000'}},
        ], '@odata.deltaLink': f'{ag.GRAPH}/me/calendars/CAL/calendarView/delta?$deltatoken=t1'}

    def test_connecteur_outlook_disponible_et_guide_publie(self):
        t = TypeConnecteur.objects.get(slug='outlook')
        self.assertEqual(t.statut, 'disponible')
        for slug in ('guide-outlook', 'guide-ical'):
            g = ArticleAide.objects.get(slug=slug)
            self.assertTrue(g.publie)
            self.assertTrue(all(s['contenu'] for s in g.sections), slug)
        self.assertIn('Lecture seule', ' '.join(s['contenu'] for s in ArticleAide.objects.get(slug='guide-ical').sections))

    def test_outlook_se_relie_par_oauth_hub_sans_cle(self):
        r = self.pro().post('/api/connexions/', {'type': TypeConnecteur.objects.get(slug='outlook').pk, 'cle_api': 'x'},
                            format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('oauth-hub', str(r.data['cle_api']))
        self.assertEqual(self.pro().post('/api/connexions/', {'type': TypeConnecteur.objects.get(slug='outlook').pk},
                                         format='json').status_code, 201)

    def test_lecture_incrementale_puis_suppression(self):
        c = connexion(slug='outlook', ecriture='', agendas_selectionnes=['CAL'])
        debut = (timezone.now() + timedelta(days=1)).replace(microsecond=0)
        with mock.patch.object(oauth_hub_client, 'jeton_amont', return_value='A') as amont, \
                mock.patch.object(ag, '_graph', return_value=self.page(debut)) as graph:
            ex = ag.executer(c, 'synchro', ag.lecteur(c, 'J'))
        self.assertEqual(ex.status, 'reussie')
        self.assertEqual(amont.call_args.args[1], 'microsoft')
        self.assertIn('/me/calendars/CAL/calendarView/delta', graph.call_args.args[1])
        rdv = RendezVous.objects.get(source='outlook', identifiant_externe='o1')
        self.assertEqual((rdv.debut, rdv.statut), (debut, 'a_qualifier'))
        self.assertEqual(RendezVous.objects.filter(source='outlook').count(), 1)  # journée entière ignorée
        c.refresh_from_db()
        self.assertEqual(json.loads(c.jeton_synchro)['CAL'], self.page(debut)['@odata.deltaLink'])
        # Deuxième lecture : le deltaLink est suivi ; l'événement supprimé est repris.
        with mock.patch.object(oauth_hub_client, 'jeton_amont', return_value='A'), \
                mock.patch.object(ag, '_graph', return_value={'value': [{'id': 'o1', '@removed': {'reason': 'deleted'}}],
                                                              '@odata.deltaLink': 'x'}) as graph:
            ag.executer(c, 'synchro', ag.lecteur(c, 'J'))
        self.assertTrue(graph.call_args.args[1].startswith(f'{ag.GRAPH}/me/calendars/CAL/calendarView/delta?'))
        rdv.refresh_from_db()
        self.assertEqual(rdv.statut, 'ignore')

    def test_lien_de_page_hors_graph_jamais_suivi_avec_le_jeton(self):
        with mock.patch('api.services.agenda.requests.get', return_value=Reponse(200, {'value': []})) as get:
            with self.assertRaises(ag.ErreurAgenda):
                ag._graph('A', 'https://ailleurs.exemple/vol')
        get.assert_not_called()

    def test_liste_des_agendas_outlook(self):
        c = connexion(slug='outlook', ecriture='')
        with mock.patch.object(oauth_hub_client, 'jeton_amont', return_value='A'), \
                mock.patch.object(ag, '_graph', return_value={'value': [{'id': 'C1', 'name': 'Pro', 'isDefaultCalendar': True}]}):
            rep = self.verifier_route('GET', f'/api/connexions/{c.pk}/agendas/')
        self.assertEqual(rep.data['agendas'], [{'id': 'C1', 'nom': 'Pro', 'principal': True}])

    def test_microsoft_non_relie(self):
        c = connexion(slug='outlook', ecriture='', agendas_selectionnes=['CAL'])
        with mock.patch.object(oauth_hub_client, 'jeton_amont', side_effect=oauth_hub_client.PasRelie('https://hub/ms')):
            r = self.pro().post('/api/agenda/synchroniser/', {}, format='json')
        res = r.data['resultats'][0]
        self.assertEqual((res['etat'], res['message'], res['connect_url']),
                         ('a_reconnecter', ag.MSG['microsoft_non_relie'], 'https://hub/ms'))
        c.refresh_from_db()
        self.assertEqual(c.etat, 'a_reconnecter')
