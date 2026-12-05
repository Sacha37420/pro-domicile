"""Tests du lot 11 : risques, incidents, soirées ; coût de risque attendu, risque mensuel, recalibrage,
risques modèles, lendemain de soirée. storage et IGN simulés."""
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import ProtectedError
from django.test import TestCase
from django.utils import timezone

from api import storage_client
from api.models import Incident, Risque, SoireeDeclaree, Trajet
from api.services import deplacements as svc_dep
from api.services import risques as svc

from . import fabrique as f
from .mixins import ProAccesMixin
from .outils import AUTRE, PRO, ApiTestCase
from .test_deplacements import faux_itineraire, profil_depart, rdv_a, trajet
from .test_imports import StorageSimule
from .test_modeles_paiements import contrainte_existe
from .test_modeles_socle import RefusMixin

D = Decimal
TZ = timezone.get_current_timezone


def risque(owner=PRO, libelle='PV', **kw):
    kw.setdefault('categorie', 'stationnement')
    kw.setdefault('unite_exposition', 'par_trajet')
    kw.setdefault('probabilite', D('0.1'))
    kw.setdefault('montant_moyen', D('35'))
    kw.setdefault('actif', True)
    return Risque.objects.create(owner_email=owner, libelle=libelle, **kw)


def a(jour, h, m=0):
    return timezone.make_aware(datetime.combine(jour, time(h, m)), TZ())


# ── Modèles ──────────────────────────────────────────────────────────────────
class RisqueModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        r = risque(actif=False)
        r.full_clean()
        self.assertEqual((r.conditions, r.jours_immobilisation, r.actif), ({}, D('0'), False))

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(Risque(owner_email=PRO, categorie='autre', unite_exposition='par_trajet', probabilite=0),
                               'libelle')
        self.assertChampRequis(Risque(owner_email=PRO, libelle='x', categorie='autre', probabilite=0), 'unite_exposition')

    def test_check_probabilite_0_1(self):
        self.assertTrue(contrainte_existe('risque_probabilite_0_1'))
        self.assertRefuseEnBase(lambda: risque(probabilite=D('1.5')))

    def test_unique_owner_libelle(self):
        self.assertTrue(contrainte_existe('risque_libelle_unique'))
        risque()
        self.assertRefuseEnBase(lambda: risque())
        risque(owner=AUTRE)


class IncidentModelTests(StorageSimule, RefusMixin, TestCase):
    def test_creation_valide(self):
        i = Incident.objects.create(owner_email=PRO, risque=risque(), date=timezone.now(), montant_reel=D('35'))
        i.full_clean()

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(Incident(owner_email=PRO, risque=risque()), 'date')

    def test_suppression_des_relations(self):
        rq, t = risque(), trajet()
        i = Incident.objects.create(owner_email=PRO, risque=rq, trajet=t, date=timezone.now())
        t.delete()
        i.refresh_from_db()
        self.assertIsNone(i.trajet_id)  # SET_NULL
        with self.assertRaises(ProtectedError):
            rq.delete()  # PROTECT

    def test_piece_deposee_et_relue_par_storage(self):
        i = Incident.objects.create(owner_email=PRO, risque=risque(), date=timezone.now())
        i.piece = storage_client.deposer(PRO, f'incidents/{i.pk}.jpg', b'\xff\xd8photo', 'image/jpeg')
        i.save()
        self.assertEqual(storage_client.lire(PRO, i.piece), (b'\xff\xd8photo', 'image/jpeg'))


class SoireeDeclareeModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        s = SoireeDeclaree.objects.create(owner_email=PRO, fin_le=timezone.now())
        s.full_clean()

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(SoireeDeclaree(owner_email=PRO), 'fin_le')


# ── Accès ────────────────────────────────────────────────────────────────────
class RisqueAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/risques/'
    lisible_par_comptable = False

    def objet(self, owner=PRO):
        return risque(owner=owner, actif=False)

    def donnees_creation(self):
        return {'libelle': 'Rayure', 'categorie': 'sinistre', 'unite_exposition': 'par_1000_km', 'probabilite': '0.05'}

    def donnees_modif(self):
        return {'montant_moyen': '80'}


class IncidentAccessTests(StorageSimule, ProAccesMixin, ApiTestCase):
    url = '/api/incidents/'
    lisible_par_comptable = False
    modifiable = False
    supprimable = False

    def objet(self, owner=PRO):
        return Incident.objects.create(owner_email=owner, risque=risque(owner=owner), date=timezone.now())

    def donnees_creation(self):
        return {'date': timezone.now().isoformat(), 'risque': risque(libelle='Fourrière').pk, 'montant_reel': '150'}

    def test_jamais_modifie_ni_supprime(self):
        i = self.objet()
        self.assertEqual(self.pro().patch(self.lien(i), {'montant_reel': '1'}, format='json').status_code, 405)
        self.assertEqual(self.pro().delete(self.lien(i)).status_code, 405)

    def test_piece_jointe(self):
        rq = risque()
        fichier = SimpleUploadedFile('pv.pdf', b'%PDF-1.4 pv', content_type='application/pdf')
        r = self.pro().post('/api/incidents/', {'date': timezone.now().isoformat(), 'risque': rq.pk, 'piece': fichier},
                            format='multipart')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(r.data['a_une_piece'])
        self.assertEqual(self.pro().get(f'/api/incidents/{r.data["id"]}/piece/').content, b'%PDF-1.4 pv')


class SoireeDeclareeAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/soirees/'
    lisible_par_comptable = False

    def objet(self, owner=PRO):
        return SoireeDeclaree.objects.create(owner_email=owner, fin_le=timezone.now())

    def donnees_creation(self):
        return {'fin_le': timezone.now().isoformat()}

    def donnees_modif(self):
        return {'fin_le': (timezone.now() - timedelta(hours=1)).isoformat()}


# ── Règles ───────────────────────────────────────────────────────────────────
class CoutDeRisqueAttenduRuleTests(TestCase):
    def test_somme_des_risques_actifs_applicables(self):
        p = f.profil()
        p.ca_journalier_moyen = D('200')
        p.save()
        t = trajet(km=D('50'))
        risque(libelle='Par trajet', probabilite=D('0.1'), montant_moyen=D('35'))  # 0,1 × 1 × 35 = 3,5
        risque(libelle='Par 100 km', unite_exposition='par_100_km', probabilite=D('0.02'), montant_moyen=D('100'),
               jours_immobilisation=D('1'))  # 0,02 × 0,5 × (100 + 200) = 3
        risque(libelle='Inactif', probabilite=D('0.9'), actif=False)
        risque(libelle='De nuit', unite_exposition='par_trajet_de_nuit')  # trajet de jour : exposition 0
        self.assertEqual(svc.cout_attendu(t), D('6.5'))

    def test_hausse_assurance_repartie_sur_les_trajets_annuels(self):
        f.profil()
        jour = timezone.localdate() - timedelta(days=60)
        for i in range(10):
            trajet(date=jour + timedelta(days=i * 6))  # 10 trajets sur 55 j → 66,4 par an
        t = trajet()
        risque(probabilite=D('1'), montant_moyen=D('0'), hausse_assurance_annuelle=D('365'))
        annuels = svc.trajets_annuels(PRO)
        self.assertEqual(svc.cout_attendu(t).quantize(D('0.01')), (D('365') / annuels).quantize(D('0.01')))

    def test_conditions_jours_heures_zones(self):
        f.profil()
        jour = timezone.localdate()
        t = trajet(depart_le=a(jour, 22))
        rq = risque(conditions={'heures': [20, 6]})
        self.assertTrue(svc.applicable(rq, t))
        rq.conditions = {'heures': [8, 18]}
        self.assertFalse(svc.applicable(rq, t))
        rq.conditions = {'jours': [(jour.weekday() + 1) % 7]}
        self.assertFalse(svc.applicable(rq, t))
        rq.conditions = {'zones': ['urbaine']}
        self.assertFalse(svc.applicable(rq, t))  # retour ou RDV sans zone

    def test_conditions_invalides_refusees(self):
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            svc.valider_conditions({'heures': [25, 3]})
        with self.assertRaises(ValidationError):
            svc.valider_conditions({'inconnu': 1})

    def test_module_risques_desactive_cout_nul(self):
        p = f.profil()
        p.modules_actives = {**p.modules_actives, 'risques': False}
        p.save()
        risque()
        self.assertEqual(svc.cout_attendu(trajet()), D('0'))

    def test_porte_par_la_tournee(self):
        profil_depart()
        risque(probabilite=D('0.1'), montant_moyen=D('35'))
        r = rdv_a(9)
        with faux_itineraire():
            svc_dep.calculer_journee(PRO, timezone.localdate(r.debut))
        self.assertEqual(set(Trajet.objects.values_list('cout_risque_attendu', flat=True)), {D('3.50')})


class RisqueMensuelRuleTests(ApiTestCase):
    def test_un_moins_produit(self):
        f.profil()
        jour = timezone.localdate().replace(day=1)
        for i in range(3):
            trajet(date=jour + timedelta(days=i))
        risque(libelle='A', probabilite=D('0.1'))
        risque(libelle='B', probabilite=D('0.2'))
        res = svc.mensuel(PRO, f'{jour:%Y-%m}')
        a_, b_ = (x['probabilite'] for x in res['par_risque'])
        self.assertEqual(a_, D('0.271000'))  # 1 − 0,9³
        self.assertEqual(b_, D('0.488000'))  # 1 − 0,8³
        self.assertEqual(res['total'], D('0.626752'))  # 1 − 0,9³ × 0,8³

    def test_mois_invalide_refuse(self):
        r = self.pro().get('/api/risques/mensuel/?mois=décembre')
        self.assertEqual(r.status_code, 400)
        self.assertIn('AAAA-MM', str(r.data))
        self.assertEqual(self.pro().get('/api/risques/mensuel/').status_code, 400)

    def test_simulateur_n_ecrit_rien(self):
        f.profil()
        trajet(date=timezone.localdate())
        rq = risque(probabilite=D('0.1'))
        res = svc.simuler(PRO, f'{timezone.localdate():%Y-%m}', [{'id': rq.pk, 'probabilite': '0.5'},
                                                                  {'probabilite': '0.2', 'montant_moyen': '10'}])
        self.assertEqual(res['probabilite_mensuelle'], D('0.600000'))  # 1 − 0,5 × 0,8
        self.assertEqual(res['cout_mensuel'], D('19.50'))  # 0,5 × 35 + 0,2 × 10
        rq.refresh_from_db()
        self.assertEqual(rq.probabilite, D('0.1'))


class RecalibrageDUnRisqueRuleTests(ApiTestCase):
    def test_proposition_sans_application(self):
        f.profil()
        debut = timezone.now() - timedelta(days=100)
        for i in range(100):
            trajet(depart_le=debut + timedelta(days=i), date=(debut + timedelta(days=i)).date())
        rq = risque(probabilite=D('0.01'))
        r = self.pro().post('/api/incidents/', {'date': timezone.now().isoformat(), 'risque': rq.pk}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        # E = 100 expositions sur 100 jours ; b = 365 ; a = 0,01 × 365 = 3,65 ; p' = (1 + 3,65) / 465
        self.assertEqual(D(str(r.data['probabilite_proposee'])), (D('4.65') / D('465')).quantize(D('0.000001')))
        rq.refresh_from_db()
        self.assertEqual(rq.probabilite, D('0.01'))  # jamais appliqué sans accord

    def test_application_sur_accord(self):
        rq = risque()
        r = self.pro().post(f'/api/risques/{rq.pk}/recalibrer/', {'probabilite': '0.012'}, format='json')
        self.assertEqual(r.status_code, 200)
        rq.refresh_from_db()
        self.assertEqual(rq.probabilite, D('0.012'))

    def test_probabilite_hors_bornes_refusee(self):
        rq = risque()
        r = self.pro().post(f'/api/risques/{rq.pk}/recalibrer/', {'probabilite': '1.2'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('entre 0 et 1', str(r.data))
        self.assertEqual(self.pro().post(f'/api/risques/{rq.pk}/recalibrer/', {}, format='json').status_code, 400)


class RisquesModelesDesactivesRuleTests(ApiTestCase):
    def test_crees_desactives_a_la_creation_du_profil(self):
        f.profil()
        modeles = Risque.objects.filter(owner_email=PRO)
        self.assertEqual(modeles.count(), 5)
        self.assertFalse(modeles.filter(actif=True).exists())
        self.assertEqual(set(modeles.values_list('categorie', flat=True)),
                         {'stationnement', 'vitesse', 'fourriere', 'sinistre', 'comportement'})
        self.assertEqual(set(modeles.values_list('probabilite', flat=True)), {D('0')})  # à confirmer

    def test_activation_refusee_sans_confirmation(self):
        f.profil()
        rq = Risque.objects.get(owner_email=PRO, categorie='vitesse')
        r = self.pro().patch(f'/api/risques/{rq.pk}/', {'actif': True}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('probabilite', r.data)
        r = self.pro().patch(f'/api/risques/{rq.pk}/', {'actif': True, 'probabilite': '0.01'}, format='json')
        self.assertIn('montant_moyen', r.data)
        r = self.pro().patch(f'/api/risques/{rq.pk}/', {'actif': True, 'probabilite': '0.01', 'montant_moyen': '135'},
                             format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_idempotent(self):
        p = f.profil()
        svc.creer_modeles(p)
        self.assertEqual(Risque.objects.filter(owner_email=PRO).count(), 5)


class TrajetDeNuitEtLendemainDeSoireeRuleTests(ApiTestCase):
    def test_de_nuit_selon_le_profil(self):
        p = f.profil()
        jour = timezone.localdate()
        self.assertTrue(svc_dep.de_nuit(a(jour, 22), p))
        self.assertTrue(svc_dep.de_nuit(a(jour, 5), p))
        self.assertFalse(svc_dep.de_nuit(a(jour, 9), p))

    def test_lendemain_avant_midi_seulement(self):
        jour = timezone.localdate()
        SoireeDeclaree.objects.create(owner_email=PRO, fin_le=a(jour, 23, 30))
        lendemain = jour + timedelta(days=1)
        self.assertTrue(svc.lendemain_de_soiree(trajet(depart_le=a(lendemain, 8), date=lendemain)))
        self.assertFalse(svc.lendemain_de_soiree(trajet(depart_le=a(lendemain, 13), date=lendemain)))
        self.assertFalse(svc.lendemain_de_soiree(trajet(depart_le=a(jour, 20), date=jour)))  # avant la fin

    def test_soiree_declaree_recalcule_les_trajets(self):
        f.profil()
        demain = timezone.localdate() + timedelta(days=1)
        t = trajet(depart_le=a(demain, 9), date=demain)
        risque(libelle='Soirée', categorie='comportement', unite_exposition='par_trajet_lendemain_de_soiree',
               probabilite=D('0.05'), montant_moyen=D('750'))
        fin = a(timezone.localdate(), 23)
        r = self.pro().post('/api/soirees/', {'fin_le': fin.isoformat()}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        t.refresh_from_db()
        self.assertTrue(t.lendemain_de_soiree)
        self.assertEqual(t.cout_risque_attendu, D('37.50'))
        self.assertEqual(self.pro().get('/api/aujourdhui/').status_code, 200)

    def test_soiree_par_defaut_maintenant(self):
        avant = timezone.now()
        r = self.pro().post('/api/soirees/', {}, format='json')
        s = SoireeDeclaree.objects.get(pk=r.data['id'])
        self.assertGreaterEqual(s.fin_le, avant)

    def test_comptable_ne_voit_aucune_soiree(self):
        SoireeDeclaree.objects.create(owner_email=PRO, fin_le=timezone.now())
        r = self.comptable().get('/api/soirees/')
        self.assertEqual(r.data['count'] if isinstance(r.data, dict) else len(r.data), 0)
