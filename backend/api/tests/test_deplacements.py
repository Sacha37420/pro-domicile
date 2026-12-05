"""Tests du lot 10 : véhicules, barème kilométrique, trajets, tournée du jour, coût certain, tâches de
calcul et de géocodage. L'IGN est simulé : aucun appel réseau."""
from datetime import datetime, time, timedelta
from decimal import Decimal
from unittest import mock

import requests
from django.test import TestCase
from django.utils import timezone

from api import taches
from api.models import BaremeKm, ProfilPro, RendezVous, TacheFond, Trajet, Vehicule
from api.services import a_traiter
from api.services import deplacements as svc

from . import fabrique as f
from .outils import PRO, ApiTestCase, resultats
from .mixins import ProAccesMixin, ReferentielAccesMixin
from .test_modeles_paiements import contrainte_existe
from .test_modeles_socle import RefusMixin

D = Decimal
SOURCE = 'https://bofip.impots.gouv.fr/bofip/2185-PGP.html/identifiant=BOI-BAREME-000001-20230720'
DOMICILE = (D('48.856600'), D('2.352200'))


def vehicule(owner=PRO, nom='Clio', **kw):
    kw.setdefault('energie', 'essence')
    kw.setdefault('puissance_fiscale', 4)
    return Vehicule.objects.create(owner_email=owner, nom=nom, **kw)


def profil_depart(owner=PRO, **kw):
    p = f.profil(owner=owner)
    p.adresse_depart, (p.latitude_depart, p.longitude_depart) = '1 place de l’Hôtel de Ville, Paris', DOMICILE
    for k, v in kw.items():
        setattr(p, k, v)
    p.save()
    return p


def jour_a(h, m=0, jour=None):
    jour = jour or timezone.localdate() + timedelta(days=1)
    return timezone.make_aware(datetime.combine(jour, time(h, m)))


def rdv_a(h, lat='48.860000', lon='2.340000', owner=PRO, jour=None, **kw):
    cl = f.client(owner=owner, nom=f'Client {h}')
    a = f.adresse(cl, latitude=D(lat), longitude=D(lon))
    return f.rdv(owner=owner, cl=cl, debut=jour_a(h, jour=jour), adresse=a, **kw)


def faux_itineraire(km='10', minutes=20):
    return mock.patch('api.services.deplacements.itineraire', return_value=(D(km), minutes))


def trajet(owner=PRO, **kw):
    kw.setdefault('date', timezone.localdate())
    kw.setdefault('depart_le', timezone.now())
    return Trajet.objects.create(owner_email=owner, origine_latitude=DOMICILE[0], origine_longitude=DOMICILE[1],
                                 destination_latitude=D('48.86'), destination_longitude=D('2.34'),
                                 km=kw.pop('km', D('10')), duree_minutes=kw.pop('duree_minutes', 20), **kw)


# ── Modèles ──────────────────────────────────────────────────────────────────
class VehiculeModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        v = vehicule()
        v.full_clean()
        self.assertEqual((v.methode_cout, v.km_annuels_estimes, v.part_usage_pro_pct, v.tva_recuperable_energie_pct,
                          v.par_defaut), ('bareme_fiscal', 15000, D('100'), D('80'), False))

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(Vehicule(owner_email=PRO, energie='essence', puissance_fiscale=4), 'nom')
        self.assertChampRequis(Vehicule(owner_email=PRO, nom='x', energie='essence'), 'puissance_fiscale')

    def test_check_part_pro_0_100(self):
        self.assertTrue(contrainte_existe('vehicule_part_pro_0_100'))
        self.assertRefuseEnBase(lambda: vehicule(part_usage_pro_pct=D('101')))

    def test_check_tva_energie_0_100(self):
        self.assertTrue(contrainte_existe('vehicule_tva_energie_0_100'))
        self.assertRefuseEnBase(lambda: vehicule(tva_recuperable_energie_pct=D('-1')))


class BaremeKmModelTests(RefusMixin, TestCase):
    def ligne(self, **kw):
        kw.setdefault('annee', 2030)
        return BaremeKm.objects.create(genre='voiture', puissance_min=4, km_min=0, coefficient_a=D('0.5'),
                                       source=SOURCE, **kw)

    def test_creation_valide(self):
        b = self.ligne()
        b.full_clean()

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(BaremeKm(annee=2030, genre='voiture', puissance_min=4, km_min=0, coefficient_a=1),
                               'source')

    def test_unique_annee_genre_puissance_km(self):
        self.assertTrue(contrainte_existe('bareme_ligne_unique'))
        self.ligne()
        self.assertRefuseEnBase(lambda: self.ligne())


class TrajetModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        t = trajet()
        t.full_clean()
        self.assertEqual((t.methode, t.cout_certain, t.retour), ('itineraire_api', D('0'), False))

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(Trajet(owner_email=PRO, date=timezone.localdate(), depart_le=timezone.now(),
                                      origine_latitude=1, origine_longitude=1, destination_latitude=1,
                                      destination_longitude=1, duree_minutes=1), 'km')

    def test_suppression_des_relations(self):
        r, v = f.rdv(), vehicule()
        t = trajet(rdv_arrivee=r, vehicule=v)
        RendezVous.objects.filter(pk=r.pk).delete()
        v.delete()
        t.refresh_from_db()
        self.assertEqual((t.rdv_arrivee_id, t.vehicule_id, t.retour), (None, None, False))  # SET_NULL, pas un retour

    def test_check_km_positif(self):
        self.assertTrue(contrainte_existe('trajet_km_positif'))
        self.assertRefuseEnBase(lambda: trajet(km=D('-1')))


# ── Accès ────────────────────────────────────────────────────────────────────
class VehiculeAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/vehicules/'

    def objet(self, owner=PRO):
        return vehicule(owner=owner)

    def donnees_creation(self):
        return {'nom': 'Zoé', 'energie': 'electrique', 'puissance_fiscale': 1}

    def donnees_modif(self):
        return {'km_annuels_estimes': 12000}


class BaremeKmAccessTests(ReferentielAccesMixin, ApiTestCase):
    url = '/api/bareme-km/'
    donnees_modif = {'coefficient_a': '0.6'}

    def donnees_creation(self):
        return {'annee': 2031, 'genre': 'voiture', 'puissance_min': 4, 'km_min': 0, 'coefficient_a': '0.5',
                'source': SOURCE}

    def objet(self):
        return BaremeKm.objects.create(annee=2032, genre='voiture', puissance_min=4, km_min=0, coefficient_a=D('0.5'),
                                       source=SOURCE)


class TrajetAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/trajets/'

    def objet(self, owner=PRO):
        return trajet(owner=owner)

    def donnees_creation(self):
        return {'date': '2026-11-10', 'depart_le': '2026-11-10T09:00:00+01:00', 'origine_latitude': '48.85',
                'origine_longitude': '2.35', 'destination_latitude': '48.86', 'destination_longitude': '2.34',
                'km': '7.5', 'duree_minutes': 15}

    def donnees_modif(self):
        return {'km': '12.0'}


# ── API ──────────────────────────────────────────────────────────────────────
class DeplacementsApiTests(ApiTestCase):
    def test_recalculer(self):
        r = self.verifier_route('POST', '/api/trajets/recalculer/', {'date': '2026-11-10'}, attendu=202)
        t = TacheFond.objects.get(pk=int(r.data['job']))
        self.assertEqual((t.nom, t.parametres['dates']), ('calculer_trajets', ['2026-11-10']))
        self.assertEqual(self.pro().post('/api/trajets/recalculer/', {'date': 'hier'}, format='json').status_code, 400)

    def test_vehicules(self):
        self.verifier_route('GET', '/api/vehicules/')
        r = self.verifier_route('POST', '/api/vehicules/', {'nom': 'Kangoo', 'energie': 'gazole', 'genre': 'utilitaire',
                                                            'puissance_fiscale': 6}, attendu=201)
        self.verifier_route('PATCH', f'/api/vehicules/{r.data["id"]}/', {'km_annuels_estimes': 9000})
        self.verifier_route('DELETE', f'/api/vehicules/{r.data["id"]}/', attendu=204)

    def test_trajets(self):
        trajet(date=timezone.localdate() - timedelta(days=10))
        t = trajet()
        r = self.verifier_route('GET', f'/api/trajets/?du={timezone.localdate().isoformat()}')
        self.assertEqual([x['id'] for x in resultats(r)], [t.pk])
        r = self.verifier_route('PATCH', f'/api/trajets/{t.pk}/', {'km': '25.4'})
        self.assertEqual((r.data['km'], r.data['methode']), ('25.40', 'saisie'))

    def test_bareme_km(self):
        r = self.verifier_route('GET', '/api/bareme-km/?annee=2022')
        self.assertEqual(r.data['count'] if isinstance(r.data, dict) else len(r.data), 27)
        i = resultats(r)[0]['id']
        self.verifier_route('GET', f'/api/bareme-km/{i}/')
        self.verifier_route('POST', '/api/bareme-km/', {'annee': 2033, 'genre': 'voiture', 'puissance_min': 4,
                                                        'km_min': 0, 'coefficient_a': '0.5', 'source': SOURCE},
                            attendu=201, client=self.admin())
        self.verifier_route('PATCH', f'/api/bareme-km/{i}/', {'publie_le': '2023-07-20'}, client=self.admin())
        n = BaremeKm.objects.get(annee=2033).pk
        self.verifier_route('DELETE', f'/api/bareme-km/{n}/', attendu=204, client=self.admin())
        self.assertEqual(self.pro().post('/api/bareme-km/', {}, format='json').status_code, 403)

    def test_module_desactive(self):
        p = f.profil()
        p.modules_actives = {**p.modules_actives, 'deplacements': False}
        p.save()
        for url in ('/api/vehicules/', '/api/trajets/'):
            r = self.pro().get(url)
            self.assertEqual(r.status_code, 403, url)
            self.assertIn('déplacements', r.data['detail'])
        self.assertEqual(self.pro().post('/api/trajets/recalculer/', {'date': '2026-11-10'}, format='json').status_code,
                         403)
        self.assertEqual(self.pro().get('/api/bareme-km/').status_code, 200)  # liste commune

    # ── Routes des risques (lot 11) ──
    def risque(self, **kw):
        from api.models import Risque
        kw.setdefault('libelle', 'PV test')
        kw.setdefault('categorie', 'stationnement')
        kw.setdefault('unite_exposition', 'par_trajet')
        kw.setdefault('probabilite', D('0.01'))
        kw.setdefault('montant_moyen', D('35'))
        return Risque.objects.create(owner_email=PRO, **kw)

    def test_risques_mensuel(self):
        r = self.verifier_route('GET', f'/api/risques/mensuel/?mois={timezone.localdate():%Y-%m}')
        self.assertIn('total', r.data)
        self.assertIn('par_risque', r.data)

    def test_incidents(self):
        rq = self.risque()
        r = self.verifier_route('POST', '/api/incidents/', {'date': timezone.now().isoformat(), 'risque': rq.pk,
                                                            'montant_reel': '35'}, attendu=201)
        self.assertIn('probabilite_proposee', r.data)
        self.verifier_route('GET', '/api/incidents/')

    def test_risques_recalibrer(self):
        rq = self.risque()
        r = self.verifier_route('POST', f'/api/risques/{rq.pk}/recalibrer/', {'probabilite': '0.02'})
        self.assertEqual(D(r.data['probabilite']), D('0.02'))

    def test_soirees(self):
        r = self.verifier_route('POST', '/api/soirees/', {}, attendu=201)
        self.assertIn('id', r.data)

    def test_risques_crud(self):
        self.verifier_route('GET', '/api/risques/')
        r = self.verifier_route('POST', '/api/risques/', {'libelle': 'Rayure', 'categorie': 'sinistre',
                                                          'unite_exposition': 'par_1000_km', 'probabilite': '0.05'},
                                attendu=201)
        self.verifier_route('PATCH', f'/api/risques/{r.data["id"]}/', {'montant_moyen': '150'})
        self.verifier_route('DELETE', f'/api/risques/{r.data["id"]}/', attendu=204)

    def test_risques_simuler(self):
        rq = self.risque()
        r = self.verifier_route('POST', '/api/risques/simuler/', {'mois': f'{timezone.localdate():%Y-%m}',
                                                                  'risques': [{'id': rq.pk, 'probabilite': '0.5'}]})
        self.assertIn('cout_mensuel', r.data)
        self.assertIn('probabilite_mensuelle', r.data)
        rq.refresh_from_db()
        self.assertEqual(rq.probabilite, D('0.01'))  # rien n'est écrit

    def test_trajet_d_un_rdv_cloture_fige(self):
        r = f.rdv(statut='cloture')
        t = trajet(rdv_arrivee=r)
        self.assertEqual(self.pro().patch(f'/api/trajets/{t.pk}/', {'km': '3'}, format='json').status_code, 409)


# ── Règles ───────────────────────────────────────────────────────────────────
class TourneeEtAttributionDesTrajetsRuleTests(TestCase):
    def test_chaine_domicile_rdv_domicile_attribuee(self):
        profil_depart()
        r1, r2 = rdv_a(9, '48.86', '2.34'), rdv_a(14, '48.87', '2.30')
        rdv_a(11, statut='annule')  # exclu
        with faux_itineraire('10', 20):
            res = svc.calculer_journee(PRO, timezone.localdate(r1.debut))
        self.assertEqual(res['trajets'], 3)
        ts = list(Trajet.objects.order_by('depart_le'))
        self.assertEqual([(t.rdv_arrivee_id, t.retour) for t in ts], [(r1.pk, False), (r2.pk, False), (None, True)])
        self.assertEqual((ts[0].origine_latitude, ts[1].origine_latitude), (DOMICILE[0], D('48.860000')))
        self.assertEqual(ts[0].depart_le, r1.debut - timedelta(minutes=20))  # arrivée à l'heure
        self.assertEqual(ts[2].depart_le, r2.fin)  # retour après le dernier RDV

    def test_retour_reparti_au_prorata_ou_au_dernier_rdv(self):
        p = profil_depart()
        r1, r2 = rdv_a(9), rdv_a(14, '48.87', '2.30')
        jour = timezone.localdate(r1.debut)
        trajet(date=jour, rdv_arrivee=r1, km=D('10'), cout_certain=D('10'))
        trajet(date=jour, rdv_arrivee=r2, km=D('30'), cout_certain=D('30'))
        trajet(date=jour, retour=True, km=D('20'), cout_certain=D('20'))
        self.assertEqual(svc.deplacement_du_rdv(r1)['km'], D('15.00'))  # 10 + 20 × 10/40
        p.methode_repartition_retour = 'dernier_rdv'
        p.save()
        self.assertEqual(svc.deplacement_du_rdv(r1)['km'], D('10.00'))
        self.assertEqual(svc.deplacement_du_rdv(r2)['cout_certain'], D('50.00'))

    def test_trajets_d_un_rdv_cloture_non_touches(self):
        profil_depart()
        r1 = rdv_a(9)
        jour = timezone.localdate(r1.debut)
        with faux_itineraire('10', 20):
            svc.calculer_journee(PRO, jour)
        RendezVous.objects.filter(pk=r1.pk).update(statut='cloture')
        Trajet.objects.filter(rdv_arrivee=r1).update(km=D('99'))
        with faux_itineraire('5', 10):
            svc.calculer_journee(PRO, jour)
        self.assertEqual(Trajet.objects.get(rdv_arrivee=r1).km, D('99'))

    def test_km_saisi_garde_tant_que_le_segment_ne_change_pas(self):
        profil_depart()
        r1 = rdv_a(9)
        jour = timezone.localdate(r1.debut)
        with faux_itineraire('10', 20):
            svc.calculer_journee(PRO, jour)
        t = Trajet.objects.get(rdv_arrivee=r1)
        t.km = D('12')
        svc.recalculer_trajet(t)
        with faux_itineraire('10', 20):
            svc.calculer_journee(PRO, jour)
        self.assertEqual((Trajet.objects.get(rdv_arrivee=r1).km, Trajet.objects.get(rdv_arrivee=r1).methode),
                         (D('12.00'), 'saisie'))

    def test_sans_adresse_de_depart_refus_lisible(self):
        f.profil()
        with self.assertRaises(svc.ErreurGeo) as ctx:
            svc.calculer_journee(PRO, timezone.localdate())
        self.assertIn('Réglages', str(ctx.exception))

    def test_rdv_annule_retire_de_la_tournee(self):
        profil_depart()
        r1, r2 = rdv_a(9), rdv_a(14, '48.87', '2.30')
        jour = timezone.localdate(r1.debut)
        with faux_itineraire():
            svc.calculer_journee(PRO, jour)
        RendezVous.objects.filter(pk=r2.pk).update(statut='annule')
        with faux_itineraire():
            svc.calculer_journee(PRO, jour)
        self.assertFalse(Trajet.objects.filter(rdv_arrivee=r2).exists())
        self.assertEqual(Trajet.objects.filter(date=jour).count(), 2)


class CoutCertainBaremeOUCoutReelRuleTests(ApiTestCase):
    def test_bareme_fiscal(self):
        v = vehicule(puissance_fiscale=4, km_annuels_estimes=10000)  # 2022 : (0,340 × d + 1 330) ÷ d
        self.assertEqual(svc.cout_par_km(v, 2026).quantize(D('0.0001')), D('0.4730'))
        cout, manquant = svc.cout_certain(D('10'), 0, v, None, 2026)
        self.assertEqual((cout, manquant), (D('4.73'), False))

    def test_majoration_electrique(self):
        v = vehicule(energie='electrique', puissance_fiscale=4, km_annuels_estimes=3000)  # 0,606 × 1,20
        self.assertEqual(svc.cout_par_km(v, 2026).quantize(D('0.0001')), D('0.7272'))

    def test_cout_reel(self):
        v = vehicule(methode_cout='cout_reel', consommation_100km=D('6'), prix_energie=D('1.80'),
                     entretien_par_km=D('0.05'), pneus_par_km=D('0.02'), assurance_annuelle=D('600'),
                     amortissement_annuel=D('2400'), km_annuels_estimes=15000)
        # 6 × 1,80 ÷ 100 + 0,05 + 0,02 + (600 + 2 400) ÷ 15 000 = 0,108 + 0,07 + 0,20
        self.assertEqual(svc.cout_par_km(v, 2026), D('0.378'))

    def test_temps_au_cout_horaire_du_profil(self):
        p = f.profil()
        p.cout_horaire_temps = D('30')
        p.save()
        cout, _ = svc.cout_certain(D('0'), 20, None, p, 2026)
        self.assertEqual(cout, D('10.00'))

    def test_cout_reel_sans_consommation_refuse(self):
        r = self.pro().post('/api/vehicules/', {'nom': 'X', 'energie': 'essence', 'puissance_fiscale': 5,
                                                'methode_cout': 'cout_reel'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('consommation_100km', r.data)


class BaremeJamaisCodeEnDurRuleTests(TestCase):
    def test_valeurs_lues_dans_bareme_km(self):
        v = vehicule(puissance_fiscale=5, km_annuels_estimes=3000)
        BaremeKm.objects.create(annee=2026, genre='voiture', puissance_min=5, puissance_max=5, km_min=0, km_max=5000,
                                coefficient_a=D('1.0000'), source=SOURCE)
        self.assertEqual(svc.cout_par_km(v, 2026), D('1'))  # la ligne 2026 prime sur 2022
        self.assertEqual(svc.cout_par_km(v, 2025).quantize(D('0.001')), D('0.636'))  # 2022 en vigueur en 2025

    def test_sans_ligne_pas_de_cout_et_alerte(self):
        BaremeKm.objects.all().delete()
        f.profil()
        v = vehicule()
        cout, manquant = svc.cout_certain(D('10'), 0, v, None, 2026)
        self.assertEqual((cout, manquant), (D('0.00'), True))
        types = [e['type'] for e in a_traiter.elements(PRO)]
        self.assertIn('bareme_km_manquant', types)

    def test_aucune_valeur_dans_le_code(self):
        import inspect
        source = inspect.getsource(svc)
        for valeur in ('0.529', '0.606', '0.316', '1065', '1330', '0.395', '0.315'):
            self.assertNotIn(valeur, source)


class UnSeulVehiculeParDefautRuleTests(ApiTestCase):
    def test_marquer_par_defaut_retire_les_autres(self):
        a = self.pro().post('/api/vehicules/', {'nom': 'A', 'energie': 'essence', 'puissance_fiscale': 4}, format='json')
        self.assertTrue(a.data['par_defaut'] or Vehicule.objects.get(pk=a.data['id']).par_defaut)  # premier : par défaut
        b = self.pro().post('/api/vehicules/', {'nom': 'B', 'energie': 'gazole', 'puissance_fiscale': 5,
                                                'par_defaut': True}, format='json')
        self.assertEqual(list(Vehicule.objects.filter(par_defaut=True).values_list('pk', flat=True)), [b.data['id']])
        self.pro().patch(f'/api/vehicules/{a.data["id"]}/', {'par_defaut': True}, format='json')
        self.assertEqual(list(Vehicule.objects.filter(par_defaut=True).values_list('pk', flat=True)), [a.data['id']])
        self.assertEqual(svc.vehicule_par_defaut(PRO).pk, a.data['id'])

    def test_les_trajets_utilisent_le_vehicule_par_defaut(self):
        profil_depart()
        vehicule(nom='A')
        b = vehicule(nom='B', par_defaut=True)
        r = rdv_a(9)
        with faux_itineraire():
            svc.calculer_journee(PRO, timezone.localdate(r.debut))
        self.assertEqual(set(Trajet.objects.values_list('vehicule', flat=True)), {b.pk})


class BaremeOfficielChargeAuDemarrageRuleTests(TestCase):
    def test_toutes_les_tranches_et_puissances_presentes(self):
        lignes = BaremeKm.objects.filter(annee=2022)
        attendu = {
            'voiture': ({0, 4, 5, 6, 7}, {0, 5001, 20001}),
            'deux_roues_moto': ({1, 3, 6}, {0, 3001, 6001}),
            'cyclomoteur': ({0}, {0, 3001, 6001}),
        }
        for genre, (puissances, tranches) in attendu.items():
            qs = lignes.filter(genre=genre)
            self.assertEqual(set(qs.values_list('puissance_min', flat=True)), puissances, genre)
            self.assertEqual(set(qs.values_list('km_min', flat=True)), tranches, genre)
            self.assertEqual(qs.count(), len(puissances) * len(tranches), genre)
        self.assertTrue(all(b.source.startswith('https://bofip.impots.gouv.fr/') and b.publie_le for b in lignes))
        self.assertTrue(all(b.majoration_electrique_pct == D('20') for b in lignes))

    def test_idempotente_ne_remplace_pas_une_ligne_corrigee(self):
        from importlib import import_module
        from django.apps import apps
        b = BaremeKm.objects.get(annee=2022, genre='voiture', puissance_min=4, km_min=0)
        b.coefficient_a = D('0.6100')
        b.save()
        import_module('api.migrations.0015_bareme_km_officiel').charger(apps, None)
        b.refresh_from_db()
        self.assertEqual(b.coefficient_a, D('0.6100'))
        self.assertEqual(BaremeKm.objects.filter(annee=2022).count(), 27)


# ── Tâches ───────────────────────────────────────────────────────────────────
class CalculerTrajetsJobTests(TestCase):
    def test_la_tache_calcule_hors_de_la_requete(self):
        profil_depart()
        with self.captureOnCommitCallbacks(execute=True):
            r = rdv_a(9)  # création d'un RDV → tâche en file, rien de calculé dans la requête
        t = TacheFond.objects.get(nom='calculer_trajets', objet_id=r.pk)
        self.assertFalse(Trajet.objects.exists())
        with faux_itineraire():
            taches.executer_en_attente()
        t.refresh_from_db()
        self.assertEqual(t.statut, 'reussie')
        self.assertEqual(Trajet.objects.count(), 2)

    def test_deplacement_recalcule_les_deux_jours(self):
        profil_depart()
        r = rdv_a(9)
        nouveau = r.debut + timedelta(days=2)
        with self.captureOnCommitCallbacks(execute=True):
            r.debut, r.fin = nouveau, nouveau + timedelta(hours=1)
            r.save()
        t = TacheFond.objects.filter(nom='calculer_trajets', objet_id=r.pk).latest('id')
        self.assertEqual(len(t.parametres['dates']), 2)

    def test_un_echec_est_enregistre_et_visible(self):
        profil_depart()
        r = rdv_a(9)
        t = taches.lancer('calculer_trajets', r.pk, PRO)
        with mock.patch('api.services.deplacements.itineraire', side_effect=svc.ErreurGeo(svc.MSG_ITI_INDISPONIBLE)):
            taches.executer_en_attente()
        t.refresh_from_db()
        self.assertEqual((t.statut, t.message), ('echouee', svc.MSG_ITI_INDISPONIBLE))

    def test_un_second_lancement_concurrent_est_refuse(self):
        r = f.rdv()
        TacheFond.objects.filter(nom='calculer_trajets').delete()
        taches.lancer('calculer_trajets', r.pk, PRO)
        with self.assertRaises(taches.TacheDejaEnCours):
            taches.lancer('calculer_trajets', r.pk, PRO)


class CalculerTrajetsDuJourJobTests(TestCase):
    def test_la_tache_calcule_les_tournees_du_jour(self):
        profil_depart()
        rdv_a(15, jour=timezone.localdate())
        t = taches.lancer('calculer_trajets_du_jour')
        with faux_itineraire():
            taches.executer_en_attente()
        t.refresh_from_db()
        self.assertEqual(t.statut, 'reussie')
        self.assertEqual(Trajet.objects.filter(date=timezone.localdate()).count(), 2)
        self.assertIn('calculer_trajets_du_jour', taches.REGISTRE)
        self.assertEqual(taches.REGISTRE['calculer_trajets_du_jour'].every, 86400)

    def test_un_echec_est_enregistre_et_visible(self):
        profil_depart()
        rdv_a(15, jour=timezone.localdate())
        t = taches.lancer('calculer_trajets_du_jour')
        with mock.patch('api.services.deplacements.itineraire', side_effect=svc.ErreurGeo(svc.MSG_ITI_INDISPONIBLE)):
            taches.executer_en_attente()
        t.refresh_from_db()
        self.assertEqual(t.statut, 'echouee')
        self.assertIn('IGN', t.message)


class GeocoderAdresseJobTests(ApiTestCase):
    def reponse(self, lon=2.3522, lat=48.8566, score=0.9):
        rep = mock.Mock()
        rep.raise_for_status.return_value = None
        rep.json.return_value = {'features': [{'geometry': {'coordinates': [lon, lat]}, 'properties': {'score': score}}]}
        return rep

    def test_la_tache_geocode_hors_de_la_requete(self):
        cl = f.client()
        a = f.adresse(cl)
        t = taches.lancer('geocoder_adresse', a.pk, PRO)
        with mock.patch('api.services.deplacements.requests.get', return_value=self.reponse()) as get:
            taches.executer_en_attente()
        a.refresh_from_db()
        t.refresh_from_db()
        self.assertEqual((t.statut, a.latitude, a.longitude, a.geocodage_message),
                         ('reussie', D('48.856600'), D('2.352200'), ''))
        self.assertEqual(get.call_args.args[0], svc.URL_GEOCODAGE)

    def test_un_echec_est_enregistre_et_visible(self):
        a = f.adresse(f.client())
        t = taches.lancer('geocoder_adresse', a.pk, PRO)
        with mock.patch('api.services.deplacements.requests.get', side_effect=requests.ConnectionError('https://x?q=1 rue')):
            taches.executer_en_attente()
        t.refresh_from_db()
        a.refresh_from_db()
        self.assertEqual((t.statut, t.message), ('echouee', svc.MSG_GEO_INDISPONIBLE))
        self.assertEqual(a.geocodage_message, svc.MSG_GEO_INDISPONIBLE)  # lisible, sans l'URL
        self.assertIsNone(a.latitude)  # saisie manuelle possible

    def test_adresse_introuvable(self):
        a = f.adresse(f.client())
        taches.lancer('geocoder_adresse', a.pk, PRO)
        with mock.patch('api.services.deplacements.requests.get', return_value=self.reponse(score=0.2)):
            taches.executer_en_attente()
        a.refresh_from_db()
        self.assertEqual(a.geocodage_message, svc.MSG_GEO_INTROUVABLE)

    def test_un_second_lancement_concurrent_est_refuse(self):
        a = f.adresse(f.client())
        TacheFond.objects.filter(nom='geocoder_adresse').delete()
        taches.lancer('geocoder_adresse', a.pk, PRO)
        with self.assertRaises(taches.TacheDejaEnCours):
            taches.lancer('geocoder_adresse', a.pk, PRO)

    def test_adresse_de_depart_du_profil(self):
        f.profil()
        with self.captureOnCommitCallbacks(execute=True):
            r = self.pro().put('/api/profil/', {'adresse_depart': '1 place de l’Hôtel de Ville, Paris'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        with mock.patch('api.services.deplacements.requests.get', return_value=self.reponse()):
            taches.executer_en_attente()
        p = ProfilPro.objects.get(owner_email=PRO)
        self.assertEqual((p.latitude_depart, p.longitude_depart), (D('48.856600'), D('2.352200')))


class ItineraireIgnTests(TestCase):
    def test_lecture_de_la_reponse(self):
        rep = mock.Mock()
        rep.raise_for_status.return_value = None
        rep.json.return_value = {'distance': 12.345, 'duration': 18.6}
        with mock.patch('api.services.deplacements.requests.get', return_value=rep) as get:
            self.assertEqual(svc.itineraire((D('48.85'), D('2.35')), (D('48.86'), D('2.34'))), (D('12.35'), 19))
        params = get.call_args.kwargs['params']
        self.assertEqual((params['start'], params['end']), ('2.35,48.85', '2.34,48.86'))  # lon,lat

    def test_meme_point_sans_appel(self):
        with mock.patch('api.services.deplacements.requests.get') as get:
            self.assertEqual(svc.itineraire(DOMICILE, DOMICILE), (D('0'), 0))
        get.assert_not_called()
