"""Tests du lot 12 : TVA — périodes (calcul, déclaration, paiement, figées), seuils de franchise,
module masqué en franchise, ouverture quotidienne des périodes."""
from datetime import date, datetime
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from api import taches
from api.models import Annulation, PeriodeTVA, ProfilPro, SeuilTVA, TacheFond, UtilisationBon
from api.services import a_traiter
from api.services import stock as svc_stock
from api.services import tva as svc

from . import fabrique as f
from .mixins import ProAccesMixin, ReferentielAccesMixin
from .outils import AUTRE, PRO, ApiTestCase, resultats
from .test_bons_stripe import bon
from .test_modeles_paiements import contrainte_existe
from .test_modeles_socle import RefusMixin
from .test_stock import achat, article, fournisseur, ligne_achat

D = Decimal


def le(jour, mois, annee=2026, heure=10):
    return timezone.make_aware(datetime(annee, mois, jour, heure))


def profil_reel(owner=PRO, periodicite='mensuelle', regime='reel_normal', **kw):
    p = f.profil(owner=owner)
    p.regime_fiscal, p.periodicite_declaration = regime, periodicite
    for k, v in kw.items():
        setattr(p, k, v)
    p.save()
    return p


def periode(mois=1, owner=PRO, annee=2026, **kw):
    debut, fin = svc.bornes(ProfilPro(periodicite_declaration='mensuelle', regime_fiscal='reel_normal'),
                            date(annee, mois, 1))
    kw.setdefault('formulaire', 'CA3')
    return PeriodeTVA.objects.create(owner_email=owner, debut=debut, fin=fin, **kw)


def rdv_avec(*lignes, owner=PRO, **kw):
    """RDV avec des lignes (prix TTC, taux)."""
    r = f.rdv(owner=owner, **kw)
    for prix, taux in lignes:
        p = f.prestation(owner=owner, nom=f'Soin {prix} {taux}', prix=prix, taux_tva=taux)
        f.ligne(r, p)
    return r


def paye(r, montant, quand, nature='solde', **kw):
    p = f.paiement(owner=r.owner_email, montant=montant, nature=nature, quand=quand, **kw)
    f.affectation(p, r, montant=montant)
    return p


def contribution(p: PeriodeTVA, cle: str) -> dict:
    return p.instantane_calcul['elements'][cle]['contribution']


def case(p, num, libelle_debut=''):
    return next(D(c['montant']) for c in p.instantane_calcul['cases']
                if c['case'] == num and c['libelle'].startswith(libelle_debut))


def achat_valide(fourn=None, quand=date(2026, 1, 20), recup='100', quantite='2', prix='12.50'):
    a = achat(fourn=fourn, date=quand)
    ligne_achat(a, article(nom=f'Article {a.pk}'), quantite=quantite, prix=prix, tva_recuperable_pct=D(recup))
    svc_stock.valider(a)
    return a


# ── Modèles ──────────────────────────────────────────────────────────────────
class PeriodeTVAModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        p = PeriodeTVA(owner_email=PRO, debut=date(2026, 1, 1), fin=date(2026, 1, 31), formulaire='CA3')
        p.full_clean()
        p.save()
        self.assertEqual((p.statut, p.montant_du, p.tva_collectee_par_taux, p.instantane_calcul), ('ouverte', 0, {}, {}))

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(PeriodeTVA(owner_email=PRO, fin=date(2026, 1, 31), formulaire='CA3'), 'debut')
        self.assertChampRequis(PeriodeTVA(owner_email=PRO, debut=date(2026, 1, 1), fin=date(2026, 1, 31)), 'formulaire')

    def test_unique_owner_debut(self):
        self.assertTrue(contrainte_existe('periode_tva_unique'))
        periode(1)
        self.assertRefuseEnBase(lambda: PeriodeTVA.objects.create(owner_email=PRO, debut=date(2026, 1, 1),
                                                                  fin=date(2026, 3, 31), formulaire='CA3'))
        periode(1, owner=AUTRE)  # un autre professionnel peut avoir la même date

    def test_check_dates(self):
        self.assertTrue(contrainte_existe('periode_tva_dates'))
        self.assertRefuseEnBase(lambda: PeriodeTVA.objects.create(owner_email=PRO, debut=date(2026, 2, 1),
                                                                  fin=date(2026, 1, 31), formulaire='CA3'))


class SeuilTVAModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        s = SeuilTVA(annee=2031, seuil_franchise=D('40000'), source='https://exemple.gouv.fr/seuils')
        s.full_clean()
        s.save()
        self.assertEqual(s.nature_activite, 'prestations_services')

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(SeuilTVA(annee=2031, source='https://exemple.gouv.fr'), 'seuil_franchise')
        self.assertChampRequis(SeuilTVA(annee=2031, seuil_franchise=D('1')), 'source')
        self.assertChampRequis(SeuilTVA(annee=1999, seuil_franchise=D('1'), source='https://exemple.gouv.fr'), 'annee')

    def test_unique_annee_nature(self):
        self.assertTrue(contrainte_existe('seuil_tva_unique'))
        SeuilTVA.objects.create(annee=2031, seuil_franchise=D('1'), source='https://exemple.gouv.fr')
        self.assertRefuseEnBase(lambda: SeuilTVA.objects.create(annee=2031, seuil_franchise=D('2'),
                                                                source='https://exemple.gouv.fr'))
        SeuilTVA.objects.create(annee=2031, nature_activite='ventes', seuil_franchise=D('1'), source='https://exemple.gouv.fr')


# ── Accès ────────────────────────────────────────────────────────────────────
class PeriodeTVAAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/periodes-tva/'

    def setUp(self):
        profil_reel()
        profil_reel(owner=AUTRE)

    def objet(self, owner=PRO):
        return periode(1, owner=owner)

    def donnees_creation(self):
        return {'debut': '2026-03-01', 'fin': '2026-03-31'}

    def donnees_modif(self):
        return {'fin': '2026-01-30'}

    def test_creation_prend_le_formulaire_du_profil(self):
        r = self.pro().post(self.url, self.donnees_creation(), format='json')
        self.assertEqual((r.data['formulaire'], r.data['statut']), ('CA3', 'ouverte'))
        r = self.pro().post(self.url, {'debut': '2026-03-15', 'fin': '2026-04-15'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('chevauche', str(r.data))


class SeuilTVAAccessTests(ReferentielAccesMixin, ApiTestCase):
    url = '/api/seuils-tva/'

    def objet(self):
        return SeuilTVA.objects.create(annee=2031, seuil_franchise=D('40000'), source='https://exemple.gouv.fr/s')

    def donnees_creation(self):
        return {'annee': 2032, 'seuil_franchise': '41000', 'source': 'https://exemple.gouv.fr/s'}

    donnees_modif = {'seuil_majore': '45000'}


# ── Cycle de vie ─────────────────────────────────────────────────────────────
class PeriodeTVAStateTests(ApiTestCase):
    def setUp(self):
        profil_reel()

    def test_periode_creee_ouverte(self):
        r = self.pro().post('/api/periodes-tva/', {'debut': '2026-01-01', 'fin': '2026-01-31', 'statut': 'payee'},
                            format='json')
        self.assertEqual(r.status_code, 400)
        r = self.pro().post('/api/periodes-tva/', {'debut': '2026-01-01', 'fin': '2026-01-31'}, format='json')
        self.assertEqual(r.data['statut'], 'ouverte')

    def test_calculer_par_le_proprietaire(self):
        p = periode(1)
        for _ in range(2):  # ouverte → calculee, puis calculee → calculee
            r = self.pro().post(f'/api/periodes-tva/{p.pk}/calculer/')
            self.assertEqual(r.status_code, 200, r.data)
            p.refresh_from_db()
            self.assertEqual(p.statut, 'calculee')

    def test_calculer_refuse_au_non_proprietaire(self):
        p = periode(1)
        self.assertEqual(self.comptable().post(f'/api/periodes-tva/{p.pk}/calculer/').status_code, 403)
        profil_reel(owner=AUTRE)
        self.assertEqual(self.autre().post(f'/api/periodes-tva/{p.pk}/calculer/').status_code, 404)
        p.refresh_from_db()
        self.assertEqual(p.statut, 'ouverte')

    def test_declarer_par_le_proprietaire(self):
        p = periode(1)
        svc.calculer(p)
        r = self.pro().post(f'/api/periodes-tva/{p.pk}/declarer/')
        self.assertEqual(r.status_code, 200, r.data)
        p.refresh_from_db()
        self.assertEqual(p.statut, 'declaree')
        self.assertIsNotNone(p.declaree_le)

    def test_declarer_refuse_au_non_proprietaire(self):
        p = periode(1)
        svc.calculer(p)
        self.assertEqual(self.comptable().post(f'/api/periodes-tva/{p.pk}/declarer/').status_code, 403)
        profil_reel(owner=AUTRE)
        self.assertEqual(self.autre().post(f'/api/periodes-tva/{p.pk}/declarer/').status_code, 404)
        p.refresh_from_db()
        self.assertEqual(p.statut, 'calculee')

    def test_payer_par_le_proprietaire(self):
        p = periode(1)
        svc.calculer(p)
        svc.declarer(p)
        r = self.pro().post(f'/api/periodes-tva/{p.pk}/payer/', {'payee_le': '2026-02-19'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        p.refresh_from_db()
        self.assertEqual((p.statut, p.payee_le), ('payee', date(2026, 2, 19)))

    def test_payer_refuse_au_non_proprietaire(self):
        p = periode(1)
        svc.calculer(p)
        svc.declarer(p)
        self.assertEqual(self.comptable().post(f'/api/periodes-tva/{p.pk}/payer/', {}, format='json').status_code, 403)
        p.refresh_from_db()
        self.assertEqual(p.statut, 'declaree')

    def test_transition_non_declaree_refusee(self):
        p = periode(1)
        self.assertEqual(self.pro().post(f'/api/periodes-tva/{p.pk}/declarer/').status_code, 409)  # ouverte → declaree
        self.assertEqual(self.pro().post(f'/api/periodes-tva/{p.pk}/payer/').status_code, 409)  # ouverte → payee
        r = self.pro().patch(f'/api/periodes-tva/{p.pk}/', {'statut': 'declaree'}, format='json')
        self.assertEqual(r.status_code, 400)
        svc.calculer(p)
        self.assertEqual(self.pro().post(f'/api/periodes-tva/{p.pk}/payer/').status_code, 409)  # calculee → payee
        p.refresh_from_db()
        self.assertEqual(p.statut, 'calculee')

    def test_periode_declaree_n_est_plus_modifiable(self):
        p = periode(1)
        svc.calculer(p)
        svc.declarer(p)
        self.assertEqual(self.pro().patch(f'/api/periodes-tva/{p.pk}/', {'fin': '2026-01-30'}, format='json').status_code,
                         409)
        self.assertEqual(self.pro().delete(f'/api/periodes-tva/{p.pk}/').status_code, 409)
        self.assertEqual(self.pro().post(f'/api/periodes-tva/{p.pk}/calculer/').status_code, 409)

    def test_periode_payee_n_est_plus_modifiable(self):
        p = periode(1)
        svc.calculer(p)
        svc.declarer(p)
        svc.payer(p)
        self.assertEqual(self.pro().patch(f'/api/periodes-tva/{p.pk}/', {'fin': '2026-01-30'}, format='json').status_code,
                         409)
        self.assertEqual(self.pro().delete(f'/api/periodes-tva/{p.pk}/').status_code, 409)
        self.assertEqual(self.pro().post(f'/api/periodes-tva/{p.pk}/calculer/').status_code, 409)
        self.assertTrue(PeriodeTVA.objects.filter(pk=p.pk).exists())

    def test_periode_calculee_recalee_redevient_ouverte(self):
        p = periode(1)
        svc.calculer(p)
        r = self.pro().patch(f'/api/periodes-tva/{p.pk}/', {'fin': '2026-01-30'}, format='json')
        self.assertEqual((r.status_code, r.data['statut']), (200, 'ouverte'))


# ── API ──────────────────────────────────────────────────────────────────────
class TvaApiTests(ApiTestCase):
    def setUp(self):
        profil_reel()
        self.p = periode(1)

    def test_get_periodes(self):
        r = self.verifier_route('GET', '/api/periodes-tva/')
        self.assertEqual([x['id'] for x in resultats(r)], [self.p.pk])

    def test_get_periode(self):
        svc.calculer(self.p)
        r = self.verifier_route('GET', f'/api/periodes-tva/{self.p.pk}/')
        self.assertIn('instantane_calcul', r.data)
        self.assertTrue(r.data['cases'])

    def test_post_calculer(self):
        r = self.verifier_route('POST', f'/api/periodes-tva/{self.p.pk}/calculer/')
        self.assertEqual(set(r.data), {'cases', 'instantane', 'montant_du'})

    def test_post_declarer(self):
        svc.calculer(self.p)
        r = self.verifier_route('POST', f'/api/periodes-tva/{self.p.pk}/declarer/')
        self.assertEqual(r.data['statut'], 'declaree')

    def test_post_payer(self):
        svc.calculer(self.p)
        svc.declarer(self.p)
        r = self.verifier_route('POST', f'/api/periodes-tva/{self.p.pk}/payer/', {'payee_le': '2026-02-20'})
        self.assertEqual((r.data['statut'], r.data['payee_le']), ('payee', '2026-02-20'))

    def test_get_seuil_franchise(self):
        r = self.verifier_route('GET', '/api/tva/seuil-franchise/?annee=2026')
        self.assertEqual(set(r.data) >= {'seuil', 'alerte', 'ca_annee', 'pourcentage'}, True)

    def test_comptable_lit_sans_ecrire(self):
        self.assertEqual(self.comptable().get(f'/api/periodes-tva/{self.p.pk}/').status_code, 200)
        self.assertEqual(self.comptable().get('/api/tva/seuil-franchise/').status_code, 200)


# ── Règles ───────────────────────────────────────────────────────────────────
class AvanceEtTVACompteeUneFoisRuleTests(TestCase):
    def setUp(self):
        profil_reel()

    def test_avance_a_l_encaissement_puis_solde_sans_double_compte(self):
        r = rdv_avec(('120.00', '20'), debut=le(5, 2))
        paye(r, '30.00', le(15, 1), nature='arrhes')
        paye(r, '90.00', le(5, 2))
        jan, fev = periode(1), periode(2)
        svc.calculer(jan)
        svc.calculer(fev)
        jan.refresh_from_db()
        fev.refresh_from_db()
        self.assertEqual(jan.tva_collectee_par_taux['20']['tva'], '5.00')  # TVA de l'avance à son encaissement
        self.assertEqual(fev.tva_collectee_par_taux['20']['tva'], '15.00')  # le solde seulement
        self.assertEqual(D('5.00') + D('15.00'), D('20.00'))  # = TVA des 120 € TTC, comptée une fois

    def test_l_avance_n_est_jamais_recomptee(self):
        r = rdv_avec(('120.00', '20'), debut=le(5, 2))
        paye(r, '30.00', le(15, 1), nature='arrhes')
        jan, fev = periode(1), periode(2)
        svc.calculer(jan)
        svc.declarer(jan)
        paye(r, '90.00', le(5, 2))
        svc.calculer(fev)
        fev.refresh_from_db()
        self.assertEqual(fev.tva_collectee_par_taux['20']['tva'], '15.00')
        self.assertFalse(any(e['correction'] for e in fev.instantane_calcul['elements'].values()))


class TVADeLAvanceConserveeParametrableRuleTests(TestCase):
    def avance_conservee(self):
        r = rdv_avec(('120.00', '20'), debut=le(20, 1), statut='annule')
        Annulation.objects.create(rendez_vous=r, date=le(18, 1), initiative='client', issue_avance='conservee',
                                  montant_concerne=D('30'))
        paye(r, '30.00', le(10, 1), nature='arrhes')

    def test_avance_conservee_soumise(self):
        profil_reel(traitement_tva_avance_conservee='soumise_tva')
        self.avance_conservee()
        p = periode(1)
        svc.calculer(p)
        p.refresh_from_db()
        self.assertEqual(p.tva_collectee_par_taux['20']['tva'], '5.00')

    def test_avance_conservee_hors_champ(self):
        profil_reel(traitement_tva_avance_conservee='hors_champ_tva')
        self.avance_conservee()
        p = periode(1)
        svc.calculer(p)
        p.refresh_from_db()
        self.assertEqual(p.tva_collectee_par_taux, {})
        notes = [e['note'] for e in p.instantane_calcul['elements'].values()]
        self.assertTrue(any('hors champ' in n for n in notes))

    def test_bon_expire_selon_le_profil(self):
        profil_reel(traitement_tva_bon_expire='soumise_tva')
        bon(montant='60.00', vendu_le=date(2025, 1, 10), valable_jusqu_au=date(2026, 1, 9), statut='expire')
        p = periode(1)
        svc.calculer(p)
        p.refresh_from_db()
        self.assertEqual(p.tva_collectee_par_taux['20']['tva'], '10.00')
        p2 = periode(1, owner=AUTRE)
        profil_reel(owner=AUTRE, traitement_tva_bon_expire='hors_champ_tva')
        bon(owner=AUTRE, montant='60.00', vendu_le=date(2025, 1, 10), valable_jusqu_au=date(2026, 1, 9), statut='expire')
        svc.calculer(p2)
        p2.refresh_from_db()
        self.assertEqual(p2.tva_collectee_par_taux, {})


class AutoliquidationSurAchatEtrangerRuleTests(TestCase):
    def setUp(self):
        profil_reel()

    def test_fournisseur_etranger_autoliquide(self):
        achat_valide(fourn=fournisseur(nom='Kosmetik GmbH', pays='DE'))
        p = periode(1)
        svc.calculer(p)
        p.refresh_from_db()
        self.assertEqual((p.tva_autoliquidee, p.tva_deductible_biens_services, p.montant_du),
                         (D('5.00'), D('5.00'), D('0.00')))
        self.assertEqual(case(p, 'A3/B2'), D('25.00'))

    def test_fournisseur_francais_n_est_pas_autoliquide(self):
        achat_valide(fourn=fournisseur())
        p = periode(1)
        svc.calculer(p)
        p.refresh_from_db()
        self.assertEqual((p.tva_autoliquidee, p.tva_deductible_biens_services), (D('0.00'), D('5.00')))


class TVACollecteeDepuisLesPaiementsRuleTests(TestCase):
    def setUp(self):
        profil_reel()

    def test_ventilation_par_taux_au_prorata_des_lignes(self):
        r = rdv_avec(('100.00', '20'), ('50.00', '10'), debut=le(10, 1))
        paye(r, '150.00', le(10, 1))
        p = periode(1)
        svc.calculer(p)
        p.refresh_from_db()
        self.assertEqual(p.tva_collectee_par_taux, {'20': {'base': '83.33', 'tva': '16.67'},
                                                    '10': {'base': '45.45', 'tva': '4.55'}})

    def test_seuls_les_paiements_affectes_et_encaisses_comptent(self):
        r = rdv_avec(('100.00', '20'), debut=le(10, 1))
        f.paiement(montant='100.00', quand=le(10, 1))  # non affecté
        en_attente = f.paiement(montant='100.00', quand=le(11, 1), statut='en_attente')
        f.affectation(en_attente, r)
        non_validee = f.paiement(montant='100.00', quand=le(12, 1))
        f.affectation(non_validee, r, validee=False)
        pourboire = f.paiement(montant='10.00', quand=le(12, 1), nature='pourboire')
        f.affectation(pourboire, r)
        paye(r, '100.00', le(13, 2))  # février : hors période
        p = periode(1)
        svc.calculer(p)
        p.refresh_from_db()
        self.assertEqual(p.tva_collectee_par_taux, {})

    def test_bons_cadeaux_selon_leur_nature(self):
        unique = bon(montant='60.00', nature_tva='usage_unique', vendu_le=date(2026, 1, 5))
        multiple = bon(montant='60.00', nature_tva='usages_multiples', vendu_le=date(2026, 1, 5))
        r = rdv_avec(('60.00', '20'), debut=le(20, 1))
        UtilisationBon.objects.create(bon=multiple, rendez_vous=r, montant_utilise=D('60.00'), date=date(2026, 1, 20))
        UtilisationBon.objects.create(bon=unique, rendez_vous=r, montant_utilise=D('0.01'), date=date(2026, 1, 20))
        p = periode(1)
        svc.calculer(p)
        p.refresh_from_db()
        cles = set(p.instantane_calcul['elements'])
        self.assertIn(f'bon:{unique.pk}', cles)  # usage unique : à la vente
        self.assertNotIn(f'bon:{multiple.pk}', cles)  # usages multiples : pas à la vente…
        self.assertEqual(len([c for c in cles if c.startswith('util:')]), 1)  # …mais à l'utilisation
        self.assertEqual(p.tva_collectee_par_taux['20']['tva'], '20.00')


class TVADeductibleEtAutoliquidationRuleTests(TestCase):
    def setUp(self):
        profil_reel()

    def test_part_recuperable_et_frais_de_prestataire(self):
        achat_valide(recup='50')  # TVA 5,00 récupérable à 50 %
        r = rdv_avec(('120.00', '20'), debut=le(10, 1))
        paye(r, '120.00', le(10, 1), source='stripe', moyen='carte_en_ligne', frais_prestataire=D('1.50'))
        p = periode(1)
        svc.calculer(p)
        p.refresh_from_db()
        self.assertEqual(p.tva_autoliquidee, D('0.30'))
        self.assertEqual(p.tva_deductible_biens_services, D('2.80'))  # 2,50 + 0,30
        self.assertEqual(p.montant_du, D('20.00') + D('0.30') - D('2.80'))

    def test_credit_reporte_sur_la_periode_suivante(self):
        achat_valide()
        brouillon = achat(date=date(2026, 1, 25))  # non validé : ne compte pas
        ligne_achat(brouillon, article(nom='Autre'))
        jan, fev = periode(1), periode(2)
        svc.calculer(jan)
        jan.refresh_from_db()
        self.assertEqual((jan.montant_du, jan.instantane_calcul['credit']), (D('0.00'), '5.00'))
        svc.calculer(fev)
        fev.refresh_from_db()
        self.assertEqual((fev.credit_reporte, case(fev, '22')), (D('5.00'), D('5.00')))


class PeriodeDeclareeJamaisRecalculeeRuleTests(TestCase):
    def setUp(self):
        profil_reel()

    def test_correction_imputee_sur_la_periode_suivante(self):
        jan, fev = periode(1), periode(2)
        svc.calculer(jan)
        svc.declarer(jan)
        instantane = PeriodeTVA.objects.get(pk=jan.pk).instantane_calcul
        r = rdv_avec(('120.00', '20'), debut=le(12, 1))
        paye(r, '120.00', le(12, 1))  # paiement de janvier affecté après la déclaration
        svc.calculer(fev)
        fev.refresh_from_db()
        self.assertEqual(fev.tva_collectee_par_taux['20']['tva'], '20.00')
        self.assertEqual(fev.instantane_calcul['corrections'], 1)
        self.assertIn('correction', fev.instantane_calcul['mention'])
        self.assertEqual(PeriodeTVA.objects.get(pk=jan.pk).instantane_calcul, instantane)

    def test_periode_declaree_refuse_le_recalcul(self):
        jan = periode(1)
        svc.calculer(jan)
        svc.declarer(jan)
        with self.assertRaises(svc.Conflit) as ctx:
            svc.calculer(jan)
        self.assertIn('figée', ctx.exception.message)

    def test_element_retire_apres_declaration_corrige_en_negatif(self):
        jan, fev = periode(1), periode(2)
        r = rdv_avec(('120.00', '20'), debut=le(12, 1))
        p = paye(r, '120.00', le(12, 1))
        svc.calculer(jan)
        svc.declarer(jan)
        type(p).objects.filter(pk=p.pk).update(statut='rembourse')
        svc.calculer(fev)
        fev.refresh_from_db()
        self.assertEqual(fev.tva_collectee_par_taux['20']['tva'], '-20.00')


class MontantsAReporterSansDepotRuleTests(ApiTestCase):
    def setUp(self):
        profil_reel()

    def test_cases_a_reporter_sans_rien_deposer(self):
        r = rdv_avec(('120.00', '20'), debut=le(10, 1))
        paye(r, '120.00', le(10, 1))
        p = periode(1)
        with mock.patch('requests.post') as post, mock.patch('requests.get') as get:
            self.pro().post(f'/api/periodes-tva/{p.pk}/calculer/')
            rep = self.pro().get(f'/api/periodes-tva/{p.pk}/')
            self.pro().post(f'/api/periodes-tva/{p.pk}/declarer/')
        post.assert_not_called()
        get.assert_not_called()
        cases = {(c['case'], c['libelle']): c['montant'] for c in rep.data['cases']}
        self.assertEqual(cases[('08', 'Taux normal 20 % — taxe due')], '20.00')
        self.assertEqual(cases[('28', 'TVA nette due')], '20.00')
        self.assertIn('ne dépose rien', rep.data['instantane_calcul']['avertissement'])

    def test_ca12_sans_numeros_de_case(self):
        profil_reel(periodicite='annuelle', regime='reel_simplifie')
        p = PeriodeTVA.objects.create(owner_email=PRO, debut=date(2026, 1, 1), fin=date(2026, 12, 31), formulaire='CA12')
        svc.calculer(p)
        p.refresh_from_db()
        self.assertTrue(all(c['case'] is None for c in p.instantane_calcul['cases']))

    def test_declarer_une_periode_non_calculee_est_refuse(self):
        p = periode(1)
        r = self.pro().post(f'/api/periodes-tva/{p.pk}/declarer/')
        self.assertEqual(r.status_code, 409)
        self.assertIn('calculez', r.data['detail'])


class SeuilsDeFranchiseJamaisCodesEnDurRuleTests(ApiTestCase):
    def test_seuil_lu_dans_la_base(self):
        f.profil()
        s = SeuilTVA.objects.get(annee=2026, nature_activite='prestations_services')
        self.assertEqual((s.seuil_franchise, s.seuil_majore), (D('37500.00'), D('41250.00')))
        self.assertIn('service-public', s.source)
        f.paiement(montant='34000.00', quand=le(10, 3))
        r = self.pro().get('/api/tva/seuil-franchise/?annee=2026')
        self.assertEqual((r.data['seuil'], r.data['ca_annee'], r.data['alerte']), (D('37500.00'), D('34000.00'), True))
        s.seuil_franchise = D('50000')
        s.save()
        r = self.pro().get('/api/tva/seuil-franchise/?annee=2026')
        self.assertEqual((r.data['seuil'], r.data['alerte']), (D('50000.00'), False))

    def test_remboursement_total_ne_deduit_pas_deux_fois(self):
        # Comme services/stripe.ecrire_remboursements : paiement de signe inverse qui corrige
        # l'origine, puis origine passée à « rembourse ». Voir le rapport de la relecture métier.
        f.profil()
        origine = f.paiement(montant='100.00', source='stripe', moyen='carte_en_ligne', quand=le(10, 3),
                             identifiant_externe='pi_t1')
        f.paiement(montant='-100.00', source='stripe', moyen='carte_en_ligne', nature='remboursement',
                   quand=le(12, 3), identifiant_externe='refund-re_t1', corrige=origine)
        type(origine).objects.filter(pk=origine.pk).update(statut='rembourse')
        f.paiement(montant='50.00', quand=le(15, 3))
        self.assertEqual(svc.ca_annee(PRO, 2026), D('50.00'))

    def test_seuil_de_l_annee_absent(self):
        f.profil()
        r = self.pro().get('/api/tva/seuil-franchise/?annee=2040')
        self.assertTrue(r.data['absent'])
        self.assertIn('absent', r.data['message'])
        with mock.patch('django.utils.timezone.localdate', return_value=date(2040, 3, 1)):
            types = [e['type'] for e in a_traiter.elements(PRO)]
        self.assertIn('seuil_franchise', types)

    def test_commande_idempotente(self):
        s = SeuilTVA.objects.get(annee=2026, nature_activite='ventes')
        s.seuil_franchise = D('85001')
        s.save()
        n = SeuilTVA.objects.count()
        for _ in range(2):
            call_command('charger_seuils_tva', stdout=StringIO())
        self.assertEqual(SeuilTVA.objects.count(), n)
        s.refresh_from_db()
        self.assertEqual(s.seuil_franchise, D('85001.00'))  # la correction d'un administrateur reste


class ModuleTVAMasqueEnFranchiseRuleTests(ApiTestCase):
    def test_en_franchise_les_periodes_sont_refusees(self):
        f.profil()  # franchise par défaut
        p = periode(1)
        r = self.pro().get('/api/periodes-tva/')
        self.assertEqual(r.status_code, 403)
        self.assertIn('franchise', r.data['detail'])
        self.assertEqual(self.pro().post(f'/api/periodes-tva/{p.pk}/calculer/').status_code, 403)
        self.assertEqual(self.pro().get('/api/tva/seuil-franchise/').status_code, 200)  # le suivi reste

    def test_au_reel_les_periodes_sont_ouvertes(self):
        profil_reel()
        self.assertEqual(self.pro().get('/api/periodes-tva/').status_code, 200)

    def test_module_desactive(self):
        p = profil_reel()
        p.modules_actives = {**p.modules_actives, 'tva': False}
        p.save()
        r = self.pro().get('/api/periodes-tva/')
        self.assertEqual(r.status_code, 403)
        self.assertIn('désactivé', r.data['detail'])


class OuvrirPeriodesTvaJobTests(TestCase):
    def test_la_tache_ouvre_la_periode_hors_de_la_requete(self):
        profil_reel()
        f.profil(owner=AUTRE)  # franchise : aucune période
        t = taches.lancer('ouvrir_periodes_tva')
        self.assertFalse(PeriodeTVA.objects.exists())
        taches.executer_en_attente()
        t.refresh_from_db()
        self.assertEqual(t.statut, 'reussie')
        jour = timezone.localdate()
        self.assertTrue(PeriodeTVA.objects.filter(owner_email=PRO, debut__lte=jour, fin__gte=jour).exists())
        self.assertFalse(PeriodeTVA.objects.filter(owner_email=AUTRE).exists())
        self.assertEqual(taches.REGISTRE['ouvrir_periodes_tva'].every, 86400)

    def test_les_periodes_manquantes_sont_creees(self):
        p = profil_reel(periodicite='trimestrielle')
        periode(1)
        PeriodeTVA.objects.filter(owner_email=PRO).update(fin=date(2026, 3, 31))
        crees = svc.ouvrir_periodes(p, date(2026, 8, 10))
        self.assertEqual([(c.debut, c.fin) for c in crees],
                         [(date(2026, 4, 1), date(2026, 6, 30)), (date(2026, 7, 1), date(2026, 9, 30))])
        self.assertEqual(svc.ouvrir_periodes(p, date(2026, 8, 10)), [])  # idempotente

    def test_periode_echue_signalee(self):
        profil_reel()
        periode(1)
        types = [e['type'] for e in a_traiter.elements(PRO)]
        self.assertIn('periode_tva', types)

    def test_un_echec_est_enregistre_et_visible(self):
        profil_reel()
        t = taches.lancer('ouvrir_periodes_tva')
        with mock.patch('api.services.tva.ouvrir_periodes', side_effect=RuntimeError('panne')):
            taches.executer_en_attente()
        t.refresh_from_db()
        self.assertEqual(t.statut, 'echouee')
        self.assertIn('TVA', t.message)
