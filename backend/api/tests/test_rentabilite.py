"""Tests du lot 13 : charges fixes, rentabilité par axe, taux horaire réel, seuil de rentabilité,
simulateur de prix, explications de chaque chiffre, risques hors TVA et hors charges."""
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from api.models import ChargeFixe, Incident, PeriodeTVA, Risque
from api.services import explications
from api.services import rentabilite as svc
from api.services import tva as svc_tva

from . import fabrique as f
from .mixins import ProAccesMixin
from .outils import AUTRE, PRO, ApiTestCase
from .test_deplacements import trajet
from .test_modeles_paiements import contrainte_existe
from .test_modeles_socle import RefusMixin

D = Decimal
NOV = date(2026, 11, 1)


def le(jour, mois=11, heure=10, annee=2026):
    return timezone.make_aware(datetime(annee, mois, jour, heure))


def profil(regime='reel_normal', owner=PRO, **kw):
    p = f.profil(owner=owner)
    p.regime_fiscal = regime
    for k, v in kw.items():
        setattr(p, k, v)
    p.save()
    return p


def charge(owner=PRO, libelle='Assurance RC Pro', categorie='assurance', montant='120.00', **kw):
    return ChargeFixe.objects.create(owner_email=owner, libelle=libelle, categorie=categorie,
                                     montant=D(montant) if montant is not None else None, **kw)


def rdv_cloture(jour=10, prix='120.00', taux='20', duree=60, owner=PRO, **kw):
    r = f.rdv(owner=owner, debut=le(jour), duree=duree, statut='cloture', **kw)
    f.ligne(r, f.prestation(owner=owner, nom=f'Soin {prix}', prix=prix, taux_tva=taux))
    return r


def mensuel(c, mois=NOV, ca=D('0'), franchise=False):
    return svc.montant_mensuel(c, mois, ca, franchise)[0].quantize(D('0.01'))



class CommissionDuVersementTests(TestCase):
    """Coût de revient : commission du canal + frais de paiement affectés. Les frais d'un versement de
    plateforme (sa commission) ne s'ajoutent pas une seconde fois à la commission du canal."""

    def test_commission_d_un_versement_comptee_une_fois(self):
        profil()
        c = f.canal(nom='Plateforme test', type='plateforme', commission_pourcentage=D('20'))
        r = rdv_cloture(prix='120.00', canal=c)
        ctx = svc.Contexte(PRO)
        avant = svc.variables_rdv(r, ctx)
        p = f.paiement(montant='120.00', nature='versement_plateforme', moyen='virement', frais_prestataire=D('24.00'))
        f.affectation(p, r, frais_affectes=D('24.00'))
        apres = svc.variables_rdv(r, ctx)
        self.assertGreater(avant['commission'], D('0'))
        self.assertEqual((apres['commission'], apres['frais']), (avant['commission'], D('0')))

    def test_frais_d_un_paiement_par_carte_toujours_comptes(self):
        profil()
        c = f.canal(nom='Direct test', commission_pourcentage=D('0'))
        r = rdv_cloture(prix='120.00', canal=c)
        p = f.paiement(montant='120.00', moyen='carte_en_ligne', source='stripe', frais_prestataire=D('1.95'))
        f.affectation(p, r, frais_affectes=D('1.95'))
        self.assertEqual(svc.variables_rdv(r, svc.Contexte(PRO))['frais'], D('1.95'))

# ── Modèle ───────────────────────────────────────────────────────────────────
class ChargeFixeModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        c = ChargeFixe(owner_email=PRO, libelle='Logiciel de caisse', categorie='logiciel', montant=D('29.00'))
        c.full_clean()
        c.save()
        self.assertEqual((c.periodicite, c.taux_tva, c.active), ('mensuelle', '20', True))

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(ChargeFixe(owner_email=PRO, categorie='logiciel'), 'libelle')
        self.assertChampRequis(ChargeFixe(owner_email=PRO, libelle='X'), 'categorie')

    def test_check_amortissement(self):
        self.assertTrue(contrainte_existe('charge_amortissement_duree'))
        self.assertRefuseEnBase(lambda: charge(libelle='Table de massage', categorie='materiel_amorti'))
        charge(libelle='Table de massage', categorie='materiel_amorti', duree_amortissement_annees=3)


class ChargeFixeAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/charges-fixes/'

    def objet(self, owner=PRO):
        return charge(owner=owner)

    def donnees_creation(self):
        return {'libelle': 'Téléphone', 'categorie': 'telephone', 'montant': '19.99'}

    def donnees_modif(self):
        return {'montant': '130.00'}


# ── API ──────────────────────────────────────────────────────────────────────
class RentabiliteApiTests(ApiTestCase):
    def setUp(self):
        profil()
        self.c = charge()
        self.r = rdv_cloture()

    def test_get_charges_fixes(self):
        r = self.verifier_route('GET', '/api/charges-fixes/')
        self.assertEqual(r.data['count'], 1)

    def test_post_charges_fixes(self):
        self.verifier_route('POST', '/api/charges-fixes/', {'libelle': 'Téléphone', 'categorie': 'telephone',
                                                            'montant': '19.99'}, 201)

    def test_patch_charge_fixe(self):
        r = self.verifier_route('PATCH', f'/api/charges-fixes/{self.c.pk}/', {'active': False})
        self.assertFalse(r.data['active'])

    def test_delete_charge_fixe(self):
        self.verifier_route('DELETE', f'/api/charges-fixes/{self.c.pk}/', attendu=204)

    def test_get_rentabilite(self):
        r = self.verifier_route('GET', '/api/rentabilite/?axe=prestation&du=2026-11-01&au=2026-11-30')
        self.assertEqual(set(r.data) >= {'lignes', 'totaux'}, True)
        self.assertEqual(self.pro().get('/api/rentabilite/').status_code, 400)  # axe requis
        self.assertEqual(self.pro().get('/api/rentabilite/?axe=couleur').status_code, 400)

    def test_post_simulation_prix(self):
        p = self.r.lignes.first().prestation
        r = self.verifier_route('POST', '/api/rentabilite/simulation-prix/',
                                {'prestation': p.pk, 'nouveau_prix': '144.00', 'du': '2026-11-01', 'au': '2026-11-30'})
        self.assertEqual(set(r.data) >= {'marge_simulee', 'marge_actuelle'}, True)

    def test_get_explication(self):
        r = self.verifier_route('GET', f'/api/explications/marge_rdv/{self.r.pk}/')
        self.assertEqual(set(r.data) >= {'total', 'termes', 'formule'}, True)

    def test_rentabilite_par_axe(self):
        rdv_cloture(jour=12, prix='60.00', taux='20')  # jeudi
        for axe in svc.AXES:
            r = self.pro().get(f'/api/rentabilite/?axe={axe}&du=2026-11-01&au=2026-11-30')
            self.assertEqual(r.status_code, 200, axe)
            self.assertEqual(sum(l['ca'] for l in r.data['lignes']), D('150.00'), axe)
        r = self.pro().get('/api/rentabilite/?axe=jour_semaine&du=2026-11-01&au=2026-11-30')
        self.assertEqual([l['libelle'] for l in r.data['lignes']], ['Mardi', 'Jeudi'])

    def test_rentabilite_et_seuil(self):
        # 1 RDV de 60 min, CA 100 HT ; charges 100 HT : marge nette 0, seuil = 100 ÷ 100 % = 100.
        r = self.pro().get('/api/rentabilite/?axe=mois&du=2026-11-01&au=2026-11-30')
        t = r.data['totaux']
        self.assertEqual((t['ca'], t['charges_fixes'], t['marge_nette'], t['taux_horaire_reel']),
                         (D('100.00'), D('100.00'), D('0.00'), D('0.00')))
        self.assertEqual((t['seuil_de_rentabilite_mensuel'], t['seuil_en_rdv_par_mois']), (D('100.00'), 1))
        self.assertEqual(r.data['lignes'][0]['marge'], D('0.00'))

    def test_simulateur_n_ecrit_rien(self):
        p = self.r.lignes.first().prestation
        r = self.pro().post('/api/rentabilite/simulation-prix/',
                            {'prestation': p.pk, 'nouveau_prix': '144.00', 'du': '2026-11-01', 'au': '2026-11-30'},
                            format='json')
        self.assertEqual((r.data['marge_actuelle'], r.data['marge_simulee'], r.data['rdv']), (D('0.00'), D('20.00'), 1))
        p.refresh_from_db()
        self.assertEqual(p.prix_ttc, D('120.00'))
        self.assertEqual(self.r.lignes.first().prix_unitaire_ttc, D('120.00'))

    def test_prestation_d_un_autre_introuvable(self):
        autre = f.prestation(owner=AUTRE)
        r = self.pro().post('/api/rentabilite/simulation-prix/', {'prestation': autre.pk, 'nouveau_prix': '1'}, format='json')
        self.assertEqual(r.status_code, 404)

    def test_marge_de_la_fiche_client(self):
        r = self.pro().get(f'/api/clients/{self.r.client_id}/synthese/')
        self.assertEqual(r.data['marge'], D('0.00'))  # 100 HT − 100 de charges fixes


# ── Règles ───────────────────────────────────────────────────────────────────
class ChargesFixesRameneesAuMoisRuleTests(ApiTestCase):
    def test_periodicites(self):
        self.assertEqual(mensuel(charge(montant='120.00')), D('100.00'))  # HT au réel
        self.assertEqual(mensuel(charge(libelle='b', montant='120.00'), franchise=True), D('120.00'))  # TTC en franchise
        self.assertEqual(mensuel(charge(libelle='c', montant='300.00', taux_tva='0', periodicite='trimestrielle')), D('100.00'))
        self.assertEqual(mensuel(charge(libelle='d', montant='1200.00', taux_tva='0', periodicite='annuelle')), D('100.00'))
        self.assertEqual(mensuel(charge(libelle='e', active=False)), D('0.00'))
        self.assertEqual(mensuel(charge(libelle='f', date_debut=date(2026, 12, 1))), D('0.00'))

    def test_amortissement_et_ponctuelle(self):
        table = charge(libelle='Table', categorie='materiel_amorti', montant='3600.00', taux_tva='0',
                       duree_amortissement_annees=3, date_debut=date(2026, 1, 15))
        self.assertEqual(mensuel(table), D('100.00'))
        self.assertEqual(mensuel(table, date(2028, 12, 1)), D('100.00'))
        self.assertEqual(mensuel(table, date(2029, 1, 1)), D('0.00'))  # amortissement terminé
        formation = charge(libelle='Formation', categorie='formation', montant='500.00', taux_tva='0',
                           periodicite='ponctuelle', date_debut=date(2026, 11, 3))
        self.assertEqual((mensuel(formation), mensuel(formation, date(2026, 12, 1))), (D('500.00'), D('0.00')))

    def test_cotisations_a_taux_du_ca(self):
        urssaf = charge(libelle='URSSAF', categorie='cotisations', montant=None, taux_ca_pct=D('21.20'))
        self.assertEqual(mensuel(urssaf, ca=D('1000')), D('212.00'))

    def test_saisies_refusees_avec_un_message_clair(self):
        profil()
        cas = [
            ({'libelle': 'Amende de stationnement', 'categorie': 'autre', 'montant': '35'}, 'libelle', 'incident'),
            ({'libelle': 'Fourrière', 'categorie': 'autre', 'montant': '150'}, 'libelle', 'jamais une charge'),
            ({'libelle': 'Table', 'categorie': 'materiel_amorti', 'montant': '900'}, 'duree_amortissement_annees', 'durée'),
            ({'libelle': 'Loyer', 'categorie': 'loyer', 'taux_ca_pct': '10'}, 'taux_ca_pct', 'cotisations'),
            ({'libelle': 'Logiciel', 'categorie': 'logiciel'}, 'montant', 'montant'),
            ({'libelle': 'Formation', 'categorie': 'formation', 'montant': '500', 'periodicite': 'ponctuelle'},
             'date_debut', 'date'),
        ]
        for corps, champ, mot in cas:
            r = self.pro().post('/api/charges-fixes/', corps, format='json')
            self.assertEqual(r.status_code, 400, corps)
            self.assertIn(mot, str(r.data[champ]), corps)
        self.assertFalse(ChargeFixe.objects.exists())

    def test_charges_reparties_au_prorata_du_temps(self):
        profil()
        charge()  # 100 HT par mois
        r1 = rdv_cloture(jour=10, duree=90)
        r2 = rdv_cloture(jour=11, duree=30)
        ctx = svc.Contexte(PRO)
        self.assertEqual(svc.bilan_rdv(r1, ctx)['charges_fixes'].quantize(D('0.01')), D('75.00'))
        self.assertEqual(svc.bilan_rdv(r2, ctx)['charges_fixes'].quantize(D('0.01')), D('25.00'))


class RisquesHorsTVAEtHorsChargesRuleTests(ApiTestCase):
    def setUp(self):
        profil()
        self.r = rdv_cloture()
        trajet(date=date(2026, 11, 10), depart_le=le(10, heure=9), rdv_arrivee=self.r, km=D('10'), duree_minutes=20,
               cout_certain=D('6.00'), cout_risque_attendu=D('2.50'))
        self.risque = Risque.objects.create(owner_email=PRO, libelle='PV', categorie='stationnement',
                                            unite_exposition='par_trajet', probabilite=D('0.1'), montant_moyen=D('35'))
        Incident.objects.create(owner_email=PRO, risque=self.risque, date=le(10, heure=12), montant_reel=D('135'))

    def test_risque_dans_la_rentabilite_du_professionnel_seulement(self):
        b = svc.bilan_rdv(self.r, svc.Contexte(PRO))
        self.assertEqual((b['trajet'], b['risque']), (D('6.00'), D('2.50')))
        sans = svc.bilan_rdv(self.r, svc.Contexte(PRO, avec_risque=False))
        self.assertEqual(sans['risque'], D('0'))
        r = self.comptable().get('/api/rentabilite/?axe=mois&du=2026-11-01&au=2026-11-30')
        self.assertFalse(r.data['avec_risque'])
        t = self.r.__class__.objects.get(pk=self.r.pk)
        from api.models import Trajet
        tr = Trajet.objects.get(rdv_arrivee=t)
        self.assertEqual(self.comptable().get(f'/api/explications/cout_risque_trajet/{tr.pk}/').status_code, 404)
        self.assertEqual(self.pro().get(f'/api/explications/cout_risque_trajet/{tr.pk}/').status_code, 200)

    def test_jamais_dans_la_tva_ni_dans_les_charges(self):
        p = PeriodeTVA.objects.create(owner_email=PRO, debut=date(2026, 11, 1), fin=date(2026, 11, 30), formulaire='CA3')
        svc_tva.calculer(p)
        p.refresh_from_db()
        self.assertTrue(all(not k.startswith(('incident', 'risque')) for k in p.instantane_calcul['elements']))
        self.assertEqual(p.tva_deductible_biens_services, D('0.00'))
        self.assertEqual(svc.charges_du_mois(PRO, NOV, D('0'))['total'], D('0.00'))  # l'incident n'est pas une charge

    def test_une_amende_en_charge_est_refusee(self):
        r = self.pro().post('/api/charges-fixes/', {'libelle': 'PV autoroute', 'categorie': 'autre', 'montant': '90'},
                            format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('incident', str(r.data['libelle']))


class ChaqueChiffreEstExplicableRuleTests(ApiTestCase):
    ATTENDUS = {'cout_de_revient_rdv', 'marge_rdv', 'cout_trajet', 'cout_risque_trajet', 'tva_periode',
                'cout_matiere_prestation', 'taux_horaire_reel', 'seuil_de_rentabilite', 'charges_fixes_mensuelles',
                'cout_de_revient', 'reste_a_payer', 'cump_ht', 'quantite_en_stock', 'solde_restant_bon',
                'risque_mensuel', 'ca_annuel_vs_seuil'}

    def setUp(self):
        profil()
        charge()
        self.r = rdv_cloture()
        self.t = trajet(date=date(2026, 11, 10), depart_le=le(10, heure=9), rdv_arrivee=self.r, cout_certain=D('6.00'))

    def test_chaque_calcul_affiche_a_son_explication(self):
        self.assertEqual(self.ATTENDUS - set(explications.EXPLICATIONS), set())
        ids = {'cout_de_revient_rdv': self.r.pk, 'marge_rdv': self.r.pk, 'reste_a_payer': self.r.pk,
               'cout_trajet': self.t.pk, 'cout_risque_trajet': self.t.pk, 'taux_horaire_reel': '202611',
               'seuil_de_rentabilite': '202611', 'charges_fixes_mensuelles': '2026-11', 'risque_mensuel': '202611',
               'ca_annuel_vs_seuil': 2026, 'cout_matiere_prestation': self.r.lignes.first().prestation_id,
               'cout_de_revient': self.r.lignes.first().prestation_id}
        for calcul, ident in ids.items():
            r = self.pro().get(f'/api/explications/{calcul}/{ident}/')
            self.assertEqual(r.status_code, 200, (calcul, r.data))
            self.assertTrue(r.data['formule'], calcul)
            self.assertIn('termes', r.data)

    def test_la_decomposition_retombe_sur_le_total(self):
        r = self.pro().get(f'/api/explications/marge_rdv/{self.r.pk}/')
        self.assertEqual(sum(t['valeur'] for t in r.data['termes']), r.data['total'])
        r = self.pro().get(f'/api/explications/cout_de_revient_rdv/{self.r.pk}/')
        self.assertEqual(sum(t['valeur'] for t in r.data['termes']), r.data['total'])

    def test_calcul_inconnu_ou_objet_d_un_autre_refuse(self):
        r = self.pro().get('/api/explications/age_du_capitaine/1/')
        self.assertEqual(r.status_code, 404)
        self.assertIn('Calculs expliqués', r.data['detail'])
        self.assertEqual(self.autre().get(f'/api/explications/marge_rdv/{self.r.pk}/').status_code, 404)
        self.assertEqual(self.comptable().get(f'/api/explications/cout_risque_trajet/{self.t.pk}/').status_code, 404)
        self.assertEqual(self.comptable().get(f'/api/explications/marge_rdv/{self.r.pk}/').status_code, 200)
