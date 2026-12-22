"""Tests du lot 7 : connexions, agendas (Google par oauth-hub, iCal), règles d'import, traces, conflits.
Aucun appel réseau : Google, oauth-hub et le téléchargement iCal sont simulés."""
import json
import socket
from datetime import timedelta
from datetime import timezone as dt_timezone
from unittest import mock

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from api import oauth_hub_client, taches
from api.models import (ConflitAgenda, Connexion, ExecutionSynchro, Prestation, ProfilPro, RegleImport, RendezVous,
                        TacheFond, TraceAgenda, TypeConnecteur)
from api.services import a_traiter
from api.services import agenda as svc

from . import fabrique as f
from .mixins import ProAccesMixin
from .outils import AUTRE, PRO, ApiTestCase, resultats
from .test_modeles_paiements import contrainte_existe
from .test_modeles_socle import RefusMixin

URL_ICAL = 'https://agenda.exemple.fr/secret-abc123.ics'


def type_(slug):
    return TypeConnecteur.objects.get(slug=slug)


def connexion(owner=PRO, slug='ical', url=URL_ICAL, **kw):
    c = Connexion(owner_email=owner, type=type_(slug), **kw)
    if url and slug not in svc.CONNECTEURS_OAUTH:
        c.poser_secret('url_ical', url)
    c.save()
    return c


def quand(jours=1, heure=10):
    d = timezone.localtime(timezone.now() + timedelta(days=jours)).replace(hour=heure, minute=0, second=0, microsecond=0)
    return d


def vevent(uid, titre, debut, minutes=60, lieu='', description='', statut='', sequence='0'):
    fmt = lambda d: d.astimezone(dt_timezone.utc).strftime('%Y%m%dT%H%M%SZ')  # noqa: E731
    lignes = ['BEGIN:VEVENT', f'UID:{uid}', f'SUMMARY:{titre}', f'DTSTART:{fmt(debut)}',
              f'DTEND:{fmt(debut + timedelta(minutes=minutes))}', f'SEQUENCE:{sequence}']
    if lieu:
        lignes.append(f'LOCATION:{lieu}')
    if description:
        lignes.append(f'DESCRIPTION:{description}')
    if statut:
        lignes.append(f'STATUS:{statut}')
    return '\r\n'.join(lignes + ['END:VEVENT'])


def ics(*evts):
    return '\r\n'.join(['BEGIN:VCALENDAR', 'VERSION:2.0', *evts, 'END:VCALENDAR'])


def synchro(c, texte):
    with mock.patch.object(svc, 'telecharger_ical', return_value=texte):
        return svc.executer(c, 'synchro', svc.lecteur(c))


# ── Modèles ──────────────────────────────────────────────────────────────────
class ConnexionModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        c = connexion()
        self.assertEqual(c.etat, 'non_connectee')
        self.assertEqual((c.liens_stripe_declares, c.agendas_selectionnes), ({}, []))
        self.assertEqual(c.secret('url_ical'), URL_ICAL)
        self.assertNotIn('secret-abc123', c.url_ical_chiffree)  # chiffrée en base

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(Connexion(owner_email=PRO), 'type')

    def test_doublon_sur_un_champ_unique_refuse(self):
        connexion(jeton_webhook='a' * 40)
        self.assertRefuseEnBase(lambda: connexion(slug='planity', jeton_webhook='a' * 40))

    def test_jeton_webhook_au_mauvais_format_refuse(self):
        self.assertChampRequis(Connexion(owner_email=PRO, type=type_('ical'), jeton_webhook='court'), 'jeton_webhook')

    def test_suppression_du_type_protegee(self):
        c = connexion()
        from django.db.models import ProtectedError
        with self.assertRaises(ProtectedError):
            c.type.delete()

    def test_unique_owner_type(self):
        self.assertTrue(contrainte_existe('connexion_unique_par_type'))
        connexion()
        self.assertRefuseEnBase(lambda: connexion())
        connexion(owner=AUTRE)  # un autre professionnel peut relier le même connecteur


class ExecutionSynchroModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        ex = ExecutionSynchro.objects.create(connexion=connexion(), type='synchro', debut=timezone.now())
        self.assertEqual((ex.status, ex.progress, ex.nombre_importes), ('en_cours', 0, 0))

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(ExecutionSynchro(connexion=connexion(), debut=timezone.now()), 'type')
        self.assertChampRequis(ExecutionSynchro(connexion=connexion(slug='planity'), type='synchro'), 'debut')

    def test_progression_hors_bornes_refusee(self):
        self.assertTrue(contrainte_existe('execution_progress_0_100'))
        self.assertChampRequis(ExecutionSynchro(connexion=connexion(), type='synchro', debut=timezone.now(),
                                                progress=101), 'progress')

    def test_suppression_de_la_connexion_supprime_les_executions(self):
        c = connexion()
        ExecutionSynchro.objects.create(connexion=c, type='synchro', debut=timezone.now())
        c.delete()
        self.assertEqual(ExecutionSynchro.objects.count(), 0)


class RegleImportModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        r = RegleImport.objects.create(owner_email=PRO, agenda_source='ical', motif_titre='Soin', action='ignorer')
        self.assertTrue(r.active)

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(RegleImport(owner_email=PRO, agenda_source='ical', action='ignorer'), 'motif_titre')
        self.assertChampRequis(RegleImport(owner_email=PRO, agenda_source='ical', motif_titre='x'), 'action')

    def test_suppression_de_la_prestation_vide_la_regle(self):
        p = f.prestation()
        r = RegleImport.objects.create(owner_email=PRO, agenda_source='ical', motif_titre='Soin',
                                       action='qualifier_avec_prestation', prestation_defaut=p)
        Prestation.objects.filter(pk=p.pk).delete()
        r.refresh_from_db()
        self.assertIsNone(r.prestation_defaut)

    def test_unique_owner_agenda_motif(self):
        self.assertTrue(contrainte_existe('regle_import_unique'))
        RegleImport.objects.create(owner_email=PRO, agenda_source='ical', motif_titre='Soin', action='ignorer')
        self.assertRefuseEnBase(lambda: RegleImport.objects.create(owner_email=PRO, agenda_source='ical',
                                                                   motif_titre='Soin', action='ignorer'))


class TraceAgendaModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        t = TraceAgenda.objects.create(rendez_vous=f.rdv(), type='cree', date=timezone.now())
        self.assertEqual((t.avant, t.apres), ({}, {}))

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(TraceAgenda(rendez_vous=f.rdv(), date=timezone.now()), 'type')

    def test_jamais_modifiee(self):
        t = TraceAgenda.objects.create(rendez_vous=f.rdv(), type='cree', date=timezone.now())
        t.type = 'deplace'
        with self.assertRaises(ValueError):
            t.save()

    def test_suppression_du_rdv_supprime_les_traces(self):
        r = f.rdv()
        TraceAgenda.objects.create(rendez_vous=r, type='cree', date=timezone.now())
        r.delete()
        self.assertEqual(TraceAgenda.objects.count(), 0)


class ConflitAgendaModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        c = ConflitAgenda.objects.create(rendez_vous=f.rdv(), detecte_le=timezone.now(), version_app={}, version_agenda={})
        self.assertIsNone(c.resolu_le)

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(ConflitAgenda(rendez_vous=f.rdv(), version_app={}, version_agenda={}), 'detecte_le')
        self.assertRefuseEnBase(lambda: ConflitAgenda.objects.create(rendez_vous=f.rdv(), detecte_le=timezone.now(),
                                                                     version_app=None, version_agenda={}))

    def test_suppression_du_rdv_supprime_les_conflits(self):
        r = f.rdv()
        ConflitAgenda.objects.create(rendez_vous=r, detecte_le=timezone.now(), version_app={}, version_agenda={})
        r.delete()
        self.assertEqual(ConflitAgenda.objects.count(), 0)


# ── Droits ───────────────────────────────────────────────────────────────────
class ConnexionAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/connexions/'
    lisible_par_comptable = False

    def objet(self, owner=PRO):
        return connexion(owner=owner)

    def donnees_creation(self):
        return {'type': type_('treatwell').pk, 'url_ical': URL_ICAL}

    def donnees_modif(self):
        return {'url_ical': 'webcal://agenda.exemple.fr/autre.ics'}

    @mock.patch.object(taches, 'lancer_si_libre')
    def test_creation_permise_au_proprietaire(self, _):
        super().test_creation_permise_au_proprietaire()


class ExecutionSynchroAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/executions-synchro/'
    lisible_par_comptable = False
    modifiable = supprimable = False

    def objet(self, owner=PRO):
        return ExecutionSynchro.objects.create(connexion=connexion(owner=owner), type='synchro', debut=timezone.now())

    def test_creation_permise_au_proprietaire(self):
        """Une exécution naît d'une synchronisation lancée par le propriétaire, jamais d'un POST."""
        self.assertEqual(self.pro().post(self.url, {}, format='json').status_code, 405)

    def test_non_proprietaire_ne_cree_pas(self):
        self.assertIn(self.comptable().post(self.url, {}, format='json').status_code, (403, 405))


class RegleImportAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/regles-import/'
    lisible_par_comptable = False

    def objet(self, owner=PRO):
        return RegleImport.objects.create(owner_email=owner, agenda_source='ical', motif_titre='Réunion', action='ignorer')

    def donnees_creation(self):
        return {'agenda_source': 'ical', 'motif_titre': 'Soin du visage', 'action': 'qualifier_avec_prestation',
                'prestation_defaut': f.prestation().pk}

    def donnees_modif(self):
        return {'active': False}

    def test_prestation_d_un_autre_refusee(self):
        r = self.pro().post(self.url, {**self.donnees_creation(), 'prestation_defaut': f.prestation(owner=AUTRE).pk},
                            format='json')
        self.assertEqual(r.status_code, 400)


class TraceAgendaAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/traces-agenda/'
    lisible_par_comptable = False
    modifiable = supprimable = False

    def objet(self, owner=PRO):
        return TraceAgenda.objects.create(rendez_vous=f.rdv(owner=owner), type='cree', date=timezone.now())

    def test_creation_permise_au_proprietaire(self):
        """Créée pour le propriétaire par sa synchronisation (ou la résolution d'un conflit)."""
        c = connexion()
        synchro(c, ics(vevent('e1', 'Martin Julie — Soin', quand())))
        self.assertEqual(TraceAgenda.objects.filter(rendez_vous__owner_email=PRO, type='cree').count(), 1)
        self.assertEqual(self.pro().post(self.url, {}, format='json').status_code, 405)

    def test_non_proprietaire_ne_cree_pas(self):
        r = f.rdv()
        donnees = {'rendez_vous': r.pk, 'type': 'cree', 'date': timezone.now().isoformat()}
        self.assertIn(self.comptable().post(self.url, donnees, format='json').status_code, (403, 405))
        self.assertIn(self.autre().post(self.url, donnees, format='json').status_code, (403, 404, 405))
        self.assertEqual(TraceAgenda.objects.count(), 0)


class ConflitAgendaAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/conflits-agenda/'
    lisible_par_comptable = False
    supprimable = False

    def objet(self, owner=PRO):
        return ConflitAgenda.objects.create(rendez_vous=f.rdv(owner=owner), detecte_le=timezone.now(),
                                            version_app={}, version_agenda={'etag': 'x'})

    def test_creation_permise_au_proprietaire(self):
        """Créé pour le propriétaire par sa synchronisation, jamais par un POST."""
        c = connexion()
        synchro(c, ics(vevent('e1', 'Martin Julie — Soin', quand())))
        rdv = RendezVous.objects.get(identifiant_externe='e1')
        self.pro().post(f'/api/rdv/{rdv.pk}/qualifier/', {}, format='json')
        RendezVous.objects.filter(pk=rdv.pk).update(modifie_dans_app_le=timezone.now() + timedelta(seconds=5))
        synchro(c, ics(vevent('e1', 'Martin Julie — Soin', quand(2), sequence='1')))
        self.assertEqual(ConflitAgenda.objects.filter(rendez_vous=rdv).count(), 1)
        self.assertEqual(self.pro().post(self.url, {}, format='json').status_code, 405)

    def test_non_proprietaire_ne_cree_pas(self):
        self.assertIn(self.comptable().post(self.url, {}, format='json').status_code, (403, 405))
        self.assertEqual(ConflitAgenda.objects.count(), 0)

    def test_modification_permise_au_proprietaire(self):
        """Un conflit se modifie par « résoudre » seulement."""
        c = self.objet()
        r = self.pro().post(f'{self.lien(c)}resoudre/', {'choix': 'garder_app'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['choix'], 'garder_app')

    def test_non_proprietaire_ne_modifie_pas(self):
        c = self.objet()
        self.assertIn(self.comptable().post(f'{self.lien(c)}resoudre/', {'choix': 'garder_app'}, format='json').status_code,
                      (403, 404))
        self.assertEqual(self.autre().post(f'{self.lien(c)}resoudre/', {'choix': 'garder_app'}, format='json').status_code,
                         404)
        c.refresh_from_db()
        self.assertIsNone(c.resolu_le)


# ── Routes ───────────────────────────────────────────────────────────────────
class AgendaApiTests(ApiTestCase):
    def test_liste_des_regles(self):
        RegleImport.objects.create(owner_email=PRO, agenda_source='ical', motif_titre='Réunion', action='ignorer')
        self.assertEqual(len(resultats(self.verifier_route('GET', '/api/regles-import/'))), 1)

    def test_creation_de_regle(self):
        self.verifier_route('POST', '/api/regles-import/', {'agenda_source': 'ical', 'motif_titre': 'Réunion',
                                                             'action': 'ignorer'}, attendu=201)

    def test_regle_qualifier_sans_prestation_refusee(self):
        r = self.pro().post('/api/regles-import/', {'agenda_source': 'ical', 'motif_titre': 'Soin',
                                                    'action': 'qualifier_avec_prestation'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('prestation_defaut', r.data)

    def test_regle_en_double_refusee_avec_un_message(self):
        RegleImport.objects.create(owner_email=PRO, agenda_source='ical', motif_titre='Réunion', action='ignorer')
        r = self.pro().post('/api/regles-import/', {'agenda_source': 'ical', 'motif_titre': 'Réunion',
                                                    'action': 'ignorer'}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_modification_de_regle(self):
        r = RegleImport.objects.create(owner_email=PRO, agenda_source='ical', motif_titre='Réunion', action='ignorer')
        self.verifier_route('PATCH', f'/api/regles-import/{r.pk}/', {'active': False})

    def test_suppression_de_regle(self):
        r = RegleImport.objects.create(owner_email=PRO, agenda_source='ical', motif_titre='Réunion', action='ignorer')
        self.verifier_route('DELETE', f'/api/regles-import/{r.pk}/', attendu=204)

    def test_liste_des_conflits_non_resolus(self):
        rdv = f.rdv()
        ouvert = ConflitAgenda.objects.create(rendez_vous=rdv, detecte_le=timezone.now(), version_app={}, version_agenda={})
        ConflitAgenda.objects.create(rendez_vous=rdv, detecte_le=timezone.now(), version_app={}, version_agenda={},
                                     resolu_le=timezone.now(), choix='garder_app')
        self.assertEqual([c['id'] for c in resultats(self.verifier_route('GET', '/api/conflits-agenda/'))], [ouvert.pk])

    def test_resoudre(self):
        c = ConflitAgenda.objects.create(rendez_vous=f.rdv(), detecte_le=timezone.now(), version_app={},
                                         version_agenda={'etag': 'v2'})
        self.verifier_route('POST', f'/api/conflits-agenda/{c.pk}/resoudre/', {'choix': 'garder_app'})

    def test_resoudre_avec_un_choix_inconnu_refuse(self):
        c = ConflitAgenda.objects.create(rendez_vous=f.rdv(), detecte_le=timezone.now(), version_app={}, version_agenda={})
        self.assertEqual(self.pro().post(f'/api/conflits-agenda/{c.pk}/resoudre/', {'choix': 'x'}, format='json').status_code,
                         400)

    def test_synchroniser(self):
        connexion()
        with mock.patch.object(taches, 'lancer_si_libre', return_value=TacheFond(pk=7)) as lancer:
            r = self.verifier_route('POST', '/api/agenda/synchroniser/')
        self.assertEqual(r.data['job'], '7')
        lancer.assert_called_once()
        self.assertEqual(lancer.call_args.args[0], 'reprise_historique')  # première fois : 12 mois

    def test_synchroniser_sans_agenda_relie(self):
        r = self.pro().post('/api/agenda/synchroniser/', {}, format='json')
        self.assertEqual(r.status_code, 409)
        self.assertIn('Aucun agenda relié', r.data['detail'])

    def test_synchroniser_refuse_au_comptable(self):
        connexion()
        self.assertEqual(self.comptable().post('/api/agenda/synchroniser/', {}, format='json').status_code, 403)

    def test_traces_d_un_rdv(self):
        r = f.rdv()
        TraceAgenda.objects.create(rendez_vous=r, type='cree', date=timezone.now())
        TraceAgenda.objects.create(rendez_vous=f.rdv(), type='cree', date=timezone.now())
        self.assertEqual(len(resultats(self.pro().get(f'/api/traces-agenda/?rendez_vous={r.pk}'))), 1)


class ConnexionsApiTests(ApiTestCase):
    def test_get_diagnostic(self):
        c = connexion()
        r = self.verifier_route('GET', f'/api/connexions/{c.pk}/diagnostic/')
        for cle in ('guide', 'echecs', 'paiements', 'par_methode'):
            self.assertIn(cle, r.data)

    def test_liste(self):
        connexion()
        connexion(owner=AUTRE)
        r = self.verifier_route('GET', '/api/connexions/')
        self.assertEqual(len(resultats(r)), 1)

    @mock.patch.object(taches, 'lancer_si_libre')
    def test_creation(self, lancer):
        r = self.verifier_route('POST', '/api/connexions/', {'type': type_('planity').pk, 'url_ical': URL_ICAL},
                                attendu=201)
        self.assertEqual(r.data['secrets_renseignes']['url_ical'], True)
        lancer.assert_called_once_with('reprise_historique', r.data['id'], PRO)  # première connexion : 12 mois

    @mock.patch.object(taches, 'lancer_si_libre')
    def test_creation_en_double_refusee(self, _):
        connexion(slug='planity')
        r = self.pro().post('/api/connexions/', {'type': type_('planity').pk, 'url_ical': URL_ICAL}, format='json')
        self.assertEqual(r.status_code, 409)

    def test_modification(self):
        c = connexion()
        self.verifier_route('PATCH', f'/api/connexions/{c.pk}/', {'url_ical': 'https://autre.exemple.fr/a.ics'})
        c.refresh_from_db()
        self.assertEqual(c.secret('url_ical'), 'https://autre.exemple.fr/a.ics')

    def test_changer_de_connecteur_refuse(self):
        c = connexion()
        r = self.pro().patch(f'/api/connexions/{c.pk}/', {'type': type_('planity').pk}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_suppression(self):
        self.verifier_route('DELETE', f'/api/connexions/{connexion().pk}/', attendu=204)

    def test_tester_ical(self):
        c = connexion()
        with mock.patch.object(svc, 'telecharger_ical', return_value=ics()):
            r = self.verifier_route('POST', f'/api/connexions/{c.pk}/tester/')
        self.assertEqual((r.data['etat'], r.data['message']), ('connectee', svc.MSG['ok']))
        c.refresh_from_db()
        self.assertEqual(c.etat, 'connectee')

    def test_tester_ical_injoignable_message_lisible(self):
        c = connexion()
        with mock.patch.object(svc, 'telecharger_ical', side_effect=svc.ErreurAgenda('ical_injoignable')):
            r = self.pro().post(f'/api/connexions/{c.pk}/tester/', {}, format='json')
        self.assertEqual((r.data['etat'], r.data['message']), ('erreur', svc.MSG['ical_injoignable']))
        c.refresh_from_db()
        self.assertEqual(c.dernier_message_erreur, svc.MSG['ical_injoignable'])

    def test_tester_google(self):
        c = connexion(slug='google_agenda')
        with mock.patch.object(svc, 'agendas_google', return_value=[{'id': 'a', 'nom': 'Pro', 'principal': False}]):
            r = self.pro().post(f'/api/connexions/{c.pk}/tester/', {}, format='json')
        self.assertEqual(r.data['etat'], 'connectee')
        self.assertIn('1 agenda', r.data['message'])

    def test_regenerer_jeton_webhook(self):
        c = Connexion(owner_email=PRO, type=type_('stripe'), jeton_webhook='A' * 40)
        c.save()
        r = self.verifier_route('POST', f'/api/connexions/{c.pk}/regenerer-jeton-webhook/')
        self.assertIn('/api/webhooks/stripe/', r.data['adresse_webhook'])

    def test_import_de_releve_plateforme(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from api import storage_client
        canal = f.canal(nom='Wecasa', type='plateforme')
        jour = timezone.localdate().strftime('%d/%m/%Y')
        for c in (self.anonyme(), self.autre_client(), self.hors_groupe()):
            fichier = SimpleUploadedFile('r.csv', f'Date;Montant\n{jour};10\n'.encode(), content_type='text/csv')
            self.assertIn(c.post('/api/imports/releve-plateforme/', {'canal': canal.pk, 'fichier': fichier},
                                 format='multipart').status_code, (401, 403))
        fichier = SimpleUploadedFile('r.csv', f'Date;Montant\n{jour};10\n'.encode(), content_type='text/csv')
        with mock.patch.object(storage_client, 'deposer', return_value='releves/r.csv'):
            r = self.pro().post('/api/imports/releve-plateforme/', {'canal': canal.pk, 'fichier': fichier},
                                format='multipart')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['importes'], 1)

    def test_releve_plateforme_canal_non_numerique_refuse(self):
        # Un identifiant illisible est un refus (400), pas une erreur 500 (rapport de sécurité du 2026-12-09).
        r = self.pro().post('/api/imports/releve-plateforme/', {'canal': 'abc'}, format='multipart')
        self.assertEqual(r.status_code, 400)
        self.assertIn('canal', r.data)

    def test_agendas_google(self):
        c = connexion(slug='google_agenda')
        with mock.patch.object(svc, 'agendas_google', return_value=[{'id': 'a', 'nom': 'Pro', 'principal': True}]):
            r = self.pro().get(f'/api/connexions/{c.pk}/agendas/')
        self.assertEqual(r.data['agendas'][0]['id'], 'a')


# ── Règles ───────────────────────────────────────────────────────────────────
class AgendaExterneQuiFaitFoiRuleTests(ApiTestCase):
    def setUp(self):
        self.profil = f.profil()
        self.c = connexion()
        synchro(self.c, ics(vevent('e1', 'Martin Julie — Soin', quand())))
        self.rdv = RendezVous.objects.get(identifiant_externe='e1')

    def faire_foi(self, valeur):
        ProfilPro.objects.filter(pk=self.profil.pk).update(agenda_qui_fait_foi=valeur)

    def test_cas_permis_champs_de_l_app_modifiables(self):
        self.faire_foi('agenda_externe')
        r = self.pro().patch(f'/api/rdv/{self.rdv.pk}/', {'commentaire': 'Code portail 1234'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_cas_interdit_horaire_modifie_dans_l_app(self):
        self.faire_foi('agenda_externe')
        r = self.pro().patch(f'/api/rdv/{self.rdv.pk}/', {'debut': quand(3).isoformat(), 'fin': quand(3, 11).isoformat()},
                             format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('agenda externe fait foi', str(r.data))

    def test_l_app_qui_fait_foi_laisse_modifier(self):
        r = self.pro().patch(f'/api/rdv/{self.rdv.pk}/', {'debut': quand(3).isoformat(), 'fin': quand(3, 11).isoformat()},
                             format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_un_deplacement_dans_l_agenda_est_repris_meme_apres_une_action_dans_l_app(self):
        self.faire_foi('agenda_externe')
        self.pro().post(f'/api/rdv/{self.rdv.pk}/qualifier/', {}, format='json')
        synchro(self.c, ics(vevent('e1', 'Martin Julie — Soin', quand(4), sequence='1')))
        self.rdv.refresh_from_db()
        self.assertEqual(self.rdv.debut, quand(4))
        self.assertFalse(ConflitAgenda.objects.exists())


class IdentifiantExterneUniqueParSourceRuleTests(TestCase):
    def test_cas_permis_reimport_met_a_jour(self):
        c = connexion()
        synchro(c, ics(vevent('e1', 'Martin Julie — Soin', quand())))
        synchro(c, ics(vevent('e1', 'Martin Julie — Soin', quand(2), sequence='1')))
        self.assertEqual(RendezVous.objects.filter(identifiant_externe='e1').count(), 1)
        self.assertEqual(RendezVous.objects.get(identifiant_externe='e1').debut, quand(2))

    def test_cas_interdit_doublon_en_base(self):
        f.rdv(source='ical', identifiant_externe='e1')
        with self.assertRaises(IntegrityError), transaction.atomic():
            f.rdv(source='ical', identifiant_externe='e1')
        f.rdv(source='google', identifiant_externe='e1')  # autre source : permis
        f.rdv(owner=AUTRE, source='ical', identifiant_externe='e1')  # autre professionnel : permis


class SecretsDeConnexionJamaisRendusRuleTests(ApiTestCase):
    def test_cas_permis_seul_renseigne_est_rendu(self):
        c = connexion()
        r = self.pro().get(f'/api/connexions/{c.pk}/')
        self.assertEqual(r.data['secrets_renseignes'], {'cle_api': False, 'secret_webhook': False, 'url_ical': True})
        texte = json.dumps(r.data)
        self.assertNotIn('secret-abc123', texte)
        for champ in ('url_ical', 'cle_api', 'secret_webhook', 'url_ical_chiffree', 'jeton_webhook', 'jeton_synchro'):
            self.assertNotIn(champ, r.data)

    def test_cas_interdit_l_ecriture_ne_renvoie_pas_le_secret(self):
        c = connexion()
        r = self.pro().patch(f'/api/connexions/{c.pk}/', {'url_ical': 'https://x.exemple.fr/tres-secret.ics'}, format='json')
        self.assertNotIn('tres-secret', json.dumps(r.data))
        r = self.pro().get('/api/connexions/')
        self.assertNotIn('tres-secret', json.dumps(r.data))

    def test_message_d_erreur_fixe_jamais_l_exception(self):
        import requests
        c = connexion()
        with mock.patch.object(svc, 'verifier_url_publique', side_effect=lambda u: u), \
                mock.patch.object(svc.requests, 'get', side_effect=requests.ConnectionError(f'échec sur {URL_ICAL}')), \
                self.assertLogs('api', level='WARNING') as journal:
            svc.logger.warning('témoin')  # assertLogs exige au moins une ligne
            r = self.pro().post(f'/api/connexions/{c.pk}/tester/', {}, format='json')
        self.assertEqual(r.data['message'], svc.MSG['ical_injoignable'])
        self.assertNotIn('secret-abc123', json.dumps(r.data) + ' '.join(journal.output))
        c.refresh_from_db()
        self.assertIn(c.dernier_message_erreur, svc.MSG.values())


class AgendasConnectesParOauthHubRuleTests(ApiTestCase):
    def evts_google(self):
        return {'items': [{'id': 'g1', 'summary': 'Martin Julie — Soin', 'status': 'confirmed', 'etag': '"1"',
                           'start': {'dateTime': quand().isoformat()}, 'end': {'dateTime': quand(1, 11).isoformat()}}],
                'nextSyncToken': 'tok-1'}

    def test_cas_permis_jeton_demande_a_chaque_synchro_jamais_stocke(self):
        c = connexion(slug='google_agenda', agendas_selectionnes=['pro@group.calendar.google.com'])
        with mock.patch.object(oauth_hub_client, 'jeton_amont', return_value='JETON-AMONT-SECRET') as amont, \
                mock.patch.object(svc, '_google', return_value=self.evts_google()) as google:
            for _ in range(2):
                r = self.pro().post('/api/agenda/synchroniser/', {}, format='json')
                self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(amont.call_count, 2)  # demandé à chaque synchronisation
        self.assertTrue(amont.call_args.args[0])  # avec le jeton Keycloak de l'utilisateur
        self.assertEqual(google.call_args.args[0], 'JETON-AMONT-SECRET')
        c.refresh_from_db()
        valeurs = json.dumps({f.name: str(getattr(c, f.name)) for f in Connexion._meta.fields})
        self.assertNotIn('JETON-AMONT-SECRET', valeurs)
        self.assertEqual(RendezVous.objects.filter(source='google', identifiant_externe='g1').count(), 1)
        self.assertEqual(json.loads(c.jeton_synchro), {'pro@group.calendar.google.com': 'tok-1'})

    def test_cas_interdit_cle_ou_adresse_pour_google(self):
        r = self.pro().post('/api/connexions/', {'type': type_('google_agenda').pk, 'cle_api': 'abc'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('oauth-hub', str(r.data['cle_api']))
        r = self.pro().post('/api/connexions/', {'type': type_('google_agenda').pk, 'url_ical': URL_ICAL}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_compte_google_non_relie_donne_le_lien_de_connexion(self):
        c = connexion(slug='google_agenda', agendas_selectionnes=['a'])
        with mock.patch.object(oauth_hub_client, 'jeton_amont', side_effect=oauth_hub_client.PasRelie('https://hub/connect')):
            r = self.pro().post('/api/agenda/synchroniser/', {}, format='json')
        res = r.data['resultats'][0]
        self.assertEqual((res['etat'], res['message'], res['connect_url']),
                         ('a_reconnecter', svc.MSG['google_non_relie'], 'https://hub/connect'))
        c.refresh_from_db()
        self.assertEqual(c.etat, 'a_reconnecter')

    def test_connecteur_bientot_refuse(self):
        TypeConnecteur.objects.filter(slug='outlook').update(statut='bientot')
        r = self.pro().post('/api/connexions/', {'type': type_('outlook').pk}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_adresse_ical_vers_le_reseau_interne_refusee(self):
        with mock.patch.object(socket, 'getaddrinfo', return_value=[(2, 1, 6, '', ('10.0.0.5', 443))]):
            with self.assertRaises(svc.ErreurAgenda) as ctx:
                svc.verifier_url_publique('https://agenda.interne/a.ics')
        self.assertEqual(ctx.exception.cle, 'ical_invalide')
        for url in ('http://agenda.exemple.fr/a.ics', 'file:///etc/passwd', 'https://user:mdp@exemple.fr/a.ics'):
            with self.assertRaises(svc.ErreurAgenda):
                svc.verifier_url_publique(url)
        with mock.patch.object(socket, 'getaddrinfo', return_value=[(2, 1, 6, '', ('93.184.216.34', 443))]):
            self.assertEqual(svc.verifier_url_publique('webcal://exemple.fr/a.ics'), 'https://exemple.fr/a.ics')

    def test_adresse_ical_au_mauvais_format_refusee_a_la_saisie(self):
        r = self.pro().post('/api/connexions/', {'type': type_('ical').pk, 'url_ical': 'http://exemple.fr/a.ics'},
                            format='json')
        self.assertEqual(r.status_code, 400)


class EvenementsImportesAQualifierRuleTests(ApiTestCase):
    def test_cas_permis_evenement_devient_rdv_a_qualifier(self):
        c = connexion()
        f.client(nom='Martin', prenom='Julie', telephone='06 12 34 56 78')
        synchro(c, ics(vevent('e1', 'Julie Martin — Soin du visage', quand(), lieu='3 rue des Lilas, Tours',
                              description='Tél 06 12 34 56 78')))
        r = RendezVous.objects.get(identifiant_externe='e1')
        self.assertEqual((r.statut, r.source, r.titre_externe), ('a_qualifier', 'ical', 'Julie Martin — Soin du visage'))
        self.assertEqual(r.client.nom, 'Martin')  # client retrouvé, pas recréé
        self.assertEqual(r.adresse.adresse, '3 rue des Lilas, Tours')
        self.assertIn('rdv_a_qualifier', [e['type'] for e in a_traiter.elements(PRO)])

    def test_client_inconnu_cree(self):
        synchro(connexion(), ics(vevent('e1', 'Durand Paul — Massage', quand())))
        r = RendezVous.objects.get(identifiant_externe='e1')
        self.assertEqual((r.client.nom, r.client.prenom, r.client.source), ('Durand', 'Paul', 'agenda'))

    def test_regle_ignorer_appliquee(self):
        RegleImport.objects.create(owner_email=PRO, agenda_source='ical', motif_titre='réunion', action='ignorer')
        synchro(connexion(), ics(vevent('e1', 'Réunion équipe', quand())))
        self.assertEqual(RendezVous.objects.get(identifiant_externe='e1').statut, 'ignore')

    def test_regle_qualifier_appliquee(self):
        p = f.prestation(nom='Soin du visage')
        RegleImport.objects.create(owner_email=PRO, agenda_source='ical', motif_titre='Soin du visage',
                                   action='qualifier_avec_prestation', prestation_defaut=p)
        synchro(connexion(), ics(vevent('e1', 'Martin Julie — Soin du visage', quand())))
        r = RendezVous.objects.get(identifiant_externe='e1')
        self.assertEqual(r.statut, 'prevu')
        self.assertEqual([l.prestation_id for l in r.lignes.all()], [p.pk])

    def test_regle_vers_une_prestation_archivee_ne_bloque_pas_la_synchro(self):
        p = f.prestation(nom='Soin du visage')
        RegleImport.objects.create(owner_email=PRO, agenda_source='ical', motif_titre='Soin du visage',
                                   action='qualifier_avec_prestation', prestation_defaut=p)
        Prestation.objects.filter(pk=p.pk).update(archivee=True)
        synchro(connexion(), ics(vevent('e1', 'Martin Julie — Soin du visage', quand()),
                                 vevent('e2', 'Durand Paul — Massage', quand(heure=14))))
        r = RendezVous.objects.get(identifiant_externe='e1')
        self.assertEqual((r.statut, r.lignes.count()), ('a_qualifier', 0))
        self.assertTrue(RendezVous.objects.filter(identifiant_externe='e2').exists())

    def test_evenement_sans_duree_ne_bloque_pas_la_synchro(self):
        synchro(connexion(), ics(vevent('e1', 'Rappel', quand(), minutes=0),
                                 vevent('e2', 'Durand Paul — Massage', quand(heure=14))))
        r = RendezVous.objects.get(identifiant_externe='e1')
        self.assertEqual(r.fin - r.debut, timedelta(hours=1))
        self.assertTrue(RendezVous.objects.filter(identifiant_externe='e2').exists())

    def test_regle_inactive_ou_d_un_autre_agenda_ignoree(self):
        RegleImport.objects.create(owner_email=PRO, agenda_source='ical', motif_titre='Réunion', action='ignorer',
                                   active=False)
        RegleImport.objects.create(owner_email=PRO, agenda_source='planity', motif_titre='Réunion', action='ignorer')
        synchro(connexion(), ics(vevent('e1', 'Réunion', quand())))
        self.assertEqual(RendezVous.objects.get(identifiant_externe='e1').statut, 'a_qualifier')

    def test_cas_interdit_qualifier_un_rdv_deja_qualifie(self):
        synchro(connexion(), ics(vevent('e1', 'Martin Julie — Soin', quand())))
        r = RendezVous.objects.get(identifiant_externe='e1')
        self.assertEqual(self.pro().post(f'/api/rdv/{r.pk}/qualifier/', {}, format='json').status_code, 200)
        rep = self.pro().post(f'/api/rdv/{r.pk}/qualifier/', {}, format='json')
        self.assertEqual(rep.status_code, 409)
        self.assertIn('Action impossible', rep.data['detail'])

    def test_cas_interdit_identifiant_non_numerique(self):
        # Un identifiant illisible est un refus (400), pas une erreur 500 (rapport de sécurité du 2026-12-09).
        synchro(connexion(), ics(vevent('e1', 'Martin Julie — Soin', quand())))
        r = RendezVous.objects.get(identifiant_externe='e1')
        for corps in ({'prestation': 'abc'}, {'variante': 'abc'}, {'client': [1]}, {'adresse': {'id': 1}}):
            rep = self.pro().post(f'/api/rdv/{r.pk}/qualifier/', corps, format='json')
            self.assertEqual(rep.status_code, 400, corps)
            self.assertIn(next(iter(corps)), rep.data)
        self.assertEqual(RendezVous.objects.get(pk=r.pk).statut, 'a_qualifier')

    def test_journee_entiere_et_recurrence(self):
        evt_jour = 'BEGIN:VEVENT\r\nUID:j1\r\nSUMMARY:Congés\r\nDTSTART;VALUE=DATE:20261224\r\nEND:VEVENT'
        synchro(connexion(), ics(evt_jour, vevent('e2', 'Martin — Soin', quand())))
        self.assertFalse(RendezVous.objects.filter(identifiant_externe='j1').exists())
        self.assertTrue(RendezVous.objects.filter(identifiant_externe='e2').exists())


class SuppressionsEtDeplacementsRefletesAvecTraceRuleTests(TestCase):
    def setUp(self):
        self.profil = f.profil()
        ProfilPro.objects.filter(pk=self.profil.pk).update(agenda_qui_fait_foi='agenda_externe')
        self.c = connexion()
        synchro(self.c, ics(vevent('e1', 'Martin Julie — Soin', quand())))
        self.rdv = RendezVous.objects.get(identifiant_externe='e1')
        RendezVous.objects.filter(pk=self.rdv.pk).update(statut='prevu')

    def test_cas_permis_deplacement_reflete_avec_trace(self):
        synchro(self.c, ics(vevent('e1', 'Martin Julie — Soin', quand(3), sequence='1')))
        self.rdv.refresh_from_db()
        self.assertEqual(self.rdv.debut, quand(3))
        t = TraceAgenda.objects.get(rendez_vous=self.rdv, type='deplace')
        self.assertEqual((t.avant['debut'], t.apres['debut']), (quand().isoformat(), quand(3).isoformat()))

    def test_suppression_refletee_avec_trace(self):
        synchro(self.c, ics(vevent('e1', 'Martin Julie — Soin', quand(), statut='CANCELLED', sequence='1')))
        self.rdv.refresh_from_db()
        self.assertEqual(self.rdv.statut, 'annule')
        self.assertTrue(TraceAgenda.objects.filter(rendez_vous=self.rdv, type='supprime').exists())

    def test_cas_interdit_rdv_cloture_jamais_modifie(self):
        RendezVous.objects.filter(pk=self.rdv.pk).update(statut='cloture')
        synchro(self.c, ics(vevent('e1', 'Martin Julie — Soin', quand(3), sequence='1')))
        self.rdv.refresh_from_db()
        self.assertEqual((self.rdv.statut, self.rdv.debut), ('cloture', quand()))
        self.assertEqual(ConflitAgenda.objects.filter(rendez_vous=self.rdv, resolu_le__isnull=True).count(), 1)
        self.assertFalse(TraceAgenda.objects.filter(rendez_vous=self.rdv, type='deplace').exists())

    def test_rien_ne_change_si_l_evenement_est_identique(self):
        avant = TraceAgenda.objects.count()
        synchro(self.c, ics(vevent('e1', 'Martin Julie — Soin', quand())))
        self.assertEqual(TraceAgenda.objects.count(), avant)


class ConflitsDAgendaJamaisSilencieuxRuleTests(ApiTestCase):
    def setUp(self):
        self.c = connexion()
        synchro(self.c, ics(vevent('e1', 'Martin Julie — Soin', quand())))
        self.rdv = RendezVous.objects.get(identifiant_externe='e1')
        self.pro().post(f'/api/rdv/{self.rdv.pk}/qualifier/', {}, format='json')
        RendezVous.objects.filter(pk=self.rdv.pk).update(synchronise_le=timezone.now() - timedelta(minutes=5))
        # Modifié dans l'app (l'app fait foi) puis déplacé dans l'agenda.
        self.pro().patch(f'/api/rdv/{self.rdv.pk}/', {'debut': quand(2).isoformat(), 'fin': quand(2, 11).isoformat()},
                         format='json')
        synchro(self.c, ics(vevent('e1', 'Martin Julie — Soin', quand(5), sequence='1')))
        self.rdv.refresh_from_db()

    def test_cas_interdit_rien_n_est_ecrase_sans_choix(self):
        self.assertEqual(self.rdv.debut, quand(2))  # version de l'app gardée
        conflit = ConflitAgenda.objects.get(rendez_vous=self.rdv)
        self.assertEqual(conflit.version_agenda['debut'], quand(5).isoformat())
        self.assertIn('conflit_agenda', [e['type'] for e in a_traiter.elements(PRO)])

    def test_cas_permis_garder_l_agenda(self):
        conflit = ConflitAgenda.objects.get(rendez_vous=self.rdv)
        r = self.pro().post(f'/api/conflits-agenda/{conflit.pk}/resoudre/', {'choix': 'garder_agenda'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.rdv.refresh_from_db()
        self.assertEqual(self.rdv.debut, quand(5))
        self.assertTrue(TraceAgenda.objects.filter(rendez_vous=self.rdv, type='conflit_resolu').exists())

    def test_garder_l_app_n_ecrase_rien_et_ne_revient_pas(self):
        conflit = ConflitAgenda.objects.get(rendez_vous=self.rdv)
        self.pro().post(f'/api/conflits-agenda/{conflit.pk}/resoudre/', {'choix': 'garder_app'}, format='json')
        self.rdv.refresh_from_db()
        self.assertEqual(self.rdv.debut, quand(2))
        synchro(self.c, ics(vevent('e1', 'Martin Julie — Soin', quand(5), sequence='1')))  # même version de l'agenda
        self.assertEqual(ConflitAgenda.objects.filter(resolu_le__isnull=True).count(), 0)

    def test_deja_resolu_refuse(self):
        conflit = ConflitAgenda.objects.get(rendez_vous=self.rdv)
        self.pro().post(f'/api/conflits-agenda/{conflit.pk}/resoudre/', {'choix': 'garder_app'}, format='json')
        r = self.pro().post(f'/api/conflits-agenda/{conflit.pk}/resoudre/', {'choix': 'garder_agenda'}, format='json')
        self.assertEqual(r.status_code, 409)


class ConnexionDUnConnecteurDisponibleRuleTests(ApiTestCase):
    def test_cas_permis_connecteur_disponible(self):
        with mock.patch.object(taches, 'lancer_si_libre'):
            r = self.pro().post('/api/connexions/', {'type': type_('ical').pk, 'url_ical': URL_ICAL}, format='json')
        self.assertEqual(r.status_code, 201, r.data)

    def test_cas_interdit_connecteur_bientot(self):
        t = type_('ical')
        TypeConnecteur.objects.filter(pk=t.pk).update(statut='bientot')
        r = self.pro().post('/api/connexions/', {'type': t.pk, 'url_ical': URL_ICAL}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('pas encore disponible', str(r.data['type']))

    def test_champ_hors_configuration_refuse(self):
        r = self.pro().post('/api/connexions/', {'type': type_('ical').pk, 'cle_api': 'x'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('ne demande pas ce réglage', str(r.data['cle_api']))

    def test_guides_publies_et_connecteurs_disponibles(self):
        from api.services.aide import defauts_guide
        for slug in ('google_agenda', 'zen_agenda', 'planity', 'treatwell', 'ical'):
            t = type_(slug)
            self.assertEqual(t.statut, 'disponible', slug)
            self.assertTrue(t.guide.publie, slug)
            self.assertEqual(defauts_guide(t.guide), [], slug)


# ── Tâches de fond ───────────────────────────────────────────────────────────
class RepriseHistoriqueJobTests(TestCase):
    def test_la_tache_reprend_12_mois_hors_de_la_requete(self):
        c = connexion()
        vieux = timezone.now() - timedelta(days=300)
        trop_vieux = timezone.now() - timedelta(days=400)
        taches.lancer('reprise_historique', c.pk, PRO)
        with mock.patch.object(svc, 'telecharger_ical', return_value=ics(vevent('v1', 'A — Soin', vieux),
                                                                         vevent('v2', 'B — Soin', trop_vieux))):
            self.assertEqual(taches.executer_en_attente(), 1)
        self.assertTrue(RendezVous.objects.filter(identifiant_externe='v1').exists())
        self.assertFalse(RendezVous.objects.filter(identifiant_externe='v2').exists())
        ex = ExecutionSynchro.objects.get(connexion=c)
        self.assertEqual((ex.type, ex.status, ex.progress, ex.nombre_importes), ('reprise_historique', 'reussie', 100, 1))
        c.refresh_from_db()
        self.assertIsNotNone(c.historique_importe_le)

    def test_echec_enregistre_et_visible(self):
        c = connexion()
        taches.lancer('reprise_historique', c.pk, PRO)
        with mock.patch.object(svc, 'telecharger_ical', side_effect=svc.ErreurAgenda('ical_injoignable')):
            taches.executer_en_attente()
        t = TacheFond.objects.get(nom='reprise_historique')
        self.assertEqual((t.statut, t.message), ('echouee', svc.MSG['ical_injoignable']))
        ex = ExecutionSynchro.objects.get(connexion=c)
        self.assertEqual((ex.status, ex.message), ('echouee', svc.MSG['ical_injoignable']))
        c.refresh_from_db()
        self.assertEqual(c.etat, 'erreur')
        self.assertIn('connexion_en_erreur', [e['type'] for e in a_traiter.elements(PRO)])

    def test_second_lancement_concurrent_refuse(self):
        c = connexion()
        taches.lancer('reprise_historique', c.pk, PRO)
        with self.assertRaises(taches.TacheDejaEnCours):
            taches.lancer('reprise_historique', c.pk, PRO)


class SyncAgendasJobTests(TestCase):
    def test_la_planification_lance_une_synchro_par_connexion_ical(self):
        a, b = connexion(), connexion(slug='planity')
        connexion(slug='google_agenda')  # Google : dans la requête de l'utilisateur seulement
        connexion(owner=AUTRE, slug='treatwell', url='')  # sans adresse : rien à lire
        self.assertIn('sync_agendas', taches.planifier())
        taches.executer(TacheFond.objects.get(nom='sync_agendas', objet_id__isnull=True))
        self.assertEqual(set(TacheFond.objects.filter(nom='sync_agendas', objet_id__isnull=False)
                             .values_list('objet_id', flat=True)), {a.pk, b.pk})

    def test_la_tache_importe_hors_de_la_requete(self):
        c = connexion()
        taches.lancer('sync_agendas', c.pk, PRO)
        with mock.patch.object(svc, 'telecharger_ical', return_value=ics(vevent('e1', 'Martin — Soin', quand()))):
            taches.executer_en_attente()
        ex = ExecutionSynchro.objects.get(connexion=c)
        self.assertEqual((ex.type, ex.status, ex.progress, ex.nombre_importes), ('synchro', 'reussie', 100, 1))
        c.refresh_from_db()
        self.assertEqual(c.etat, 'connectee')
        self.assertIsNotNone(c.derniere_synchro)

    def test_echec_enregistre_et_visible(self):
        c = connexion()
        taches.lancer('sync_agendas', c.pk, PRO)
        with mock.patch.object(svc, 'telecharger_ical', side_effect=RuntimeError('boum ' + URL_ICAL)):
            taches.executer_en_attente()
        t = TacheFond.objects.get(nom='sync_agendas')
        self.assertEqual(t.statut, 'echouee')
        self.assertNotIn('secret', t.message)
        ex = ExecutionSynchro.objects.get(connexion=c)
        self.assertEqual((ex.status, ex.message), ('echouee', svc.MSG['interne']))

    def test_second_lancement_concurrent_refuse(self):
        c = connexion()
        taches.lancer('sync_agendas', c.pk, PRO)
        with self.assertRaises(taches.TacheDejaEnCours):
            taches.lancer('sync_agendas', c.pk, PRO)
