"""Tests des règles métier du lot 5 : le cas permis passe, le cas interdit est refusé avec un message clair."""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from api import storage_client, taches
from api.models import Affectation, Paiement, PaiementImmuable, TacheFond
from api.services import paiements as svc

from . import fabrique as f
from .outils import PRO, ApiTestCase


class UneSeuleFormeDePaiementRuleTests(ApiTestCase):
    def test_toute_source_ecrit_dans_paiement(self):
        for source, moyen in (('stripe', 'carte_en_ligne'), ('sumup', 'terminal'), ('wecasa_releve', 'virement'),
                              ('manuel', 'especes')):
            p = f.paiement(source=source, moyen=moyen)
            self.assertIsInstance(p, Paiement)
        self.assertEqual(Paiement.objects.filter(owner_email=PRO).count(), 4)
        # L'affectation et le reste à payer ne lisent que Paiement et Affectation, jamais la source.
        r = f.rdv()
        f.ligne(r)
        f.affectation(Paiement.objects.get(source='stripe'), r)
        from api.services.rdv import reste_a_payer
        self.assertEqual(reste_a_payer(r), Decimal('0.00'))

    def test_source_inconnue_refusee(self):
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError) as ctx:
            f.paiement(source='banque_x')
        self.assertIn('source', ctx.exception.message_dict)

    def test_moyen_hors_saisie_manuelle_refuse_par_l_api(self):
        rep = self.pro().post('/api/paiements/manuel/', {'moyen': 'carte_en_ligne', 'montant_brut': '10',
                                                         'date_encaissement': timezone.now().isoformat()}, format='json')
        self.assertEqual(rep.status_code, 400)
        self.assertIn('moyen', rep.data)


class PaiementImmuableEtChaineRuleTests(ApiTestCase):
    def test_correction_permise(self):
        p = f.paiement(montant='50.00')
        c = f.paiement(montant='-50.00', corrige=p)
        self.assertEqual(c.corrige_id, p.pk)
        p.statut = 'rembourse'
        p.save(update_fields=['statut'])  # seul le statut évolue
        self.assertTrue(svc.verifier_chaine(PRO)['intacte'])

    def test_modification_et_suppression_refusees(self):
        p = f.paiement()
        p.montant_brut = Decimal('1.00')
        with self.assertRaisesMessage(PaiementImmuable, 'ne se modifie jamais'):
            p.save()
        with self.assertRaisesMessage(PaiementImmuable, 'ne se supprime jamais'):
            Paiement.objects.get(pk=p.pk).delete()
        with self.assertRaisesMessage(PaiementImmuable, 'Seul le statut'):
            Paiement.objects.filter(pk=p.pk).update(libelle='x')

    def test_rupture_de_chaine_signalee(self):
        p1, p2, p3 = f.paiement(), f.paiement(), f.paiement()
        # Altération directe en base (contourne l'application) : la vérification la voit.
        from django.db import connection
        with connection.cursor() as c:
            c.execute(f'UPDATE {Paiement._meta.db_table} SET montant_brut = 1, net = 1 WHERE id = %s', [p2.pk])
        rep = self.pro().get('/api/paiements/verifier-chaine/')
        self.assertEqual(rep.data, {'intacte': False, 'rupture_apres': p1.pk, 'paiement_en_cause': p2.pk})
        _ = p3

    def test_chaine_par_professionnel(self):
        a = f.paiement()
        b = f.paiement(owner='autre.pro@exemple.fr')
        self.assertEqual(b.empreinte_chainage, b.calculer_empreinte(''))
        self.assertEqual(a.empreinte_chainage, a.calculer_empreinte(''))


class SeuilDAffectationAutomatiqueRuleTests(TestCase):
    def setUp(self):
        self.cl = f.client(nom='Durand', prenom='Léa')
        self.r = f.rdv(cl=self.cl, debut=timezone.now() - timedelta(hours=2), statut='effectue')
        f.ligne(self.r)

    def test_un_seul_candidat_fort_affecte_automatiquement(self):
        p = f.paiement(montant='60.00', moyen='virement', payeur_nom='Léa Durand', quand=timezone.now())
        res = svc.rapprocher(p)
        self.assertEqual(res['methode'], 'score_auto')
        a = Affectation.objects.get(pk=res['affectation'])
        self.assertTrue(a.validee)
        self.assertGreaterEqual(a.score, svc.SEUIL_AUTO)

    def test_plusieurs_candidats_restent_des_suggestions(self):
        r2 = f.rdv(cl=self.cl, debut=timezone.now() - timedelta(minutes=90), statut='effectue')
        f.ligne(r2)
        p = f.paiement(montant='60.00', moyen='virement', payeur_nom='Léa Durand')
        res = svc.rapprocher(p)
        self.assertIsNone(res['methode'])
        self.assertTrue(res['suggestions'])
        self.assertFalse(Affectation.objects.filter(paiement=p, validee=True).exists())

    def test_seul_l_utilisateur_valide_une_suggestion(self):
        a = f.affectation(f.paiement(), self.r, validee=False, score=Decimal('0.6'), methode='score_auto')
        svc.valider(a)
        a.refresh_from_db()
        self.assertTrue(a.validee)
        b = f.affectation(f.paiement(), self.r, validee=False, score=Decimal('0.6'), methode='score_auto')
        svc.rejeter(b)
        b.refresh_from_db()
        self.assertFalse(b.validee)
        self.assertIsNotNone(b.rejetee_le)
        # Un RDV rejeté n'est plus reproposé pour ce paiement.
        self.assertNotIn(self.r.pk, [c[0].pk for c in svc.candidats_par_score(b.paiement)])


class SommeAffecteeBorneeRuleTests(ApiTestCase):
    def setUp(self):
        self.r = f.rdv()
        f.ligne(self.r)
        self.p = f.paiement(montant='60.00')

    def test_affectation_dans_la_borne(self):
        rep = self.pro().post('/api/affectations/', {'paiement': self.p.pk, 'rendez_vous': self.r.pk,
                                                     'montant_affecte': '60.00'}, format='json')
        self.assertEqual(rep.status_code, 201)

    def test_depassement_refuse(self):
        r2 = f.rdv(cl=self.r.client)
        f.affectation(self.p, self.r, montant='50.00')
        a = f.affectation(self.p, r2, montant='20.00', validee=False)
        rep = self.pro().post(f'/api/affectations/{a.pk}/valider/')
        self.assertEqual(rep.status_code, 409)
        self.assertIn('il reste 10.00 €', rep.data['detail'])

    def test_rdv_cloture_refuse(self):
        clos = f.rdv(statut='cloture')
        rep = self.pro().post('/api/affectations/', {'paiement': self.p.pk, 'rendez_vous': clos.pk}, format='json')
        self.assertEqual(rep.status_code, 409)
        self.assertIn('clôturé', rep.data['detail'])
        rep = self.pro().post('/api/paiements/manuel/', {
            'moyen': 'especes', 'montant_brut': '10', 'date_encaissement': timezone.now().isoformat(),
            'rendez_vous': clos.pk}, format='json')
        self.assertEqual(rep.status_code, 409)


@mock.patch.object(storage_client, 'deposer', side_effect=lambda o, c, b, t: c)
class NatureDeLAvanceAfficheeRuleTests(ApiTestCase):
    def setUp(self):
        f.profil_factures()

    def emettre(self, r):
        fa = f.facture(r=r)
        self.pro().post(f'/api/factures/{fa.pk}/emettre/', {}, format='json')
        fa.refresh_from_db()
        return fa

    def test_acompte_choisi_ecrit_sur_la_facture(self, _):
        r = f.rdv(avance_demandee=Decimal('20.00'), nature_avance='acompte')
        f.ligne(r)
        self.assertEqual(self.emettre(r).mentions['avance']['libelle'], 'Acompte')

    def test_sans_choix_ce_sont_des_arrhes(self, _):
        r = f.rdv(avance_demandee=Decimal('20.00'))
        f.ligne(r)
        self.assertEqual(self.emettre(r).mentions['avance']['nature'], 'arrhes')
        rep = self.pro().get(f'/api/rdv/{r.pk}/annulation-proposee/?initiative=client')
        self.assertEqual(rep.data['nature_avance'], 'arrhes')


class IssueProposeeALAnnulationRuleTests(ApiTestCase):
    def avec_avance(self, jours, nature='arrhes'):
        r = f.rdv(debut=timezone.now() + timedelta(days=jours), avance_demandee=Decimal('20.00'), nature_avance=nature)
        f.ligne(r)
        f.affectation(f.paiement(montant='20.00', nature=nature, moyen='virement'), r)
        return r

    def proposee(self, r, initiative):
        return self.pro().get(f'/api/rdv/{r.pk}/annulation-proposee/?initiative={initiative}').data['issue_proposee']

    def test_issues_proposees(self):
        self.assertEqual(self.proposee(self.avec_avance(5), 'client'), 'remboursee')
        self.assertEqual(self.proposee(self.avec_avance(1), 'client'), 'conservee')
        self.assertEqual(self.proposee(self.avec_avance(5), 'pro'), 'restituee_au_double')
        self.assertEqual(self.proposee(self.avec_avance(5, 'acompte'), 'pro'), 'remboursee')

    def test_l_utilisateur_change_l_issue(self):
        r = self.avec_avance(1)
        rep = self.pro().post(f'/api/rdv/{r.pk}/annuler/', {'initiative': 'client', 'issue_avance': 'remboursee'},
                              format='json')
        self.assertEqual(rep.data['issue_proposee'], 'conservee')
        self.assertEqual(rep.data['annulation']['issue_avance'], 'remboursee')
        self.assertEqual(rep.data['annulation']['montant_concerne'], '20.00')

    def test_report_deplace_l_affectation_sans_nouveau_paiement(self):
        r = self.avec_avance(5)
        nouveau = f.rdv(cl=r.client, debut=timezone.now() + timedelta(days=12))
        n = Paiement.objects.count()
        rep = self.pro().post(f'/api/rdv/{r.pk}/annuler/', {'initiative': 'client', 'issue_avance': 'reportee',
                                                            'nouveau_rdv': nouveau.pk}, format='json')
        self.assertEqual(rep.status_code, 200, rep.data)
        self.assertEqual(Paiement.objects.count(), n)
        self.assertEqual(svc.avance_payee(nouveau), Decimal('20.00'))
        self.assertEqual(svc.avance_payee(r), Decimal('0'))

    def test_cas_interdits(self):
        r = self.avec_avance(5)
        rep = self.pro().post(f'/api/rdv/{r.pk}/annuler/', {'initiative': 'client', 'issue_avance': 'reportee'},
                              format='json')
        self.assertEqual(rep.status_code, 400)
        self.assertIn('nouveau_rdv', rep.data)
        rep = self.pro().post(f'/api/rdv/{r.pk}/annuler/', {'initiative': 'client',
                                                            'issue_avance': 'restituee_au_double'}, format='json')
        self.assertEqual(rep.status_code, 400)
        self.assertIn('issue_avance', rep.data)
        r.refresh_from_db()
        self.assertNotEqual(r.statut, 'annule')  # rien n'est écrit si l'issue est refusée


@mock.patch.object(storage_client, 'deposer', side_effect=lambda o, c, b, t: c)
class FactureEmiseFigeeRuleTests(ApiTestCase):
    def setUp(self):
        self.profil = f.profil_factures()
        self.r = f.rdv()
        f.ligne(self.r)

    def test_numeros_continus_et_totaux_figes(self, _):
        numeros = []
        for _i in range(3):
            fa = f.facture(r=self.r)
            numeros.append(self.pro().post(f'/api/factures/{fa.pk}/emettre/', {}, format='json').data['numero'])
        an = timezone.localdate().year
        self.assertEqual(numeros, [f'F{an}-00001', f'F{an}-00002', f'F{an}-00003'])
        fa.refresh_from_db()
        ligne = self.r.lignes.first()
        ligne.prix_unitaire_ttc = Decimal('99.00')
        ligne.save()
        fa.refresh_from_db()
        self.assertEqual(fa.total_ttc, Decimal('60.00'))

    def test_facture_emise_non_modifiable(self, _):
        fa = f.facture(r=self.r)
        self.pro().post(f'/api/factures/{fa.pk}/emettre/', {}, format='json')
        rep = self.pro().patch(f'/api/factures/{fa.pk}/', {'date': '2026-01-01'}, format='json')
        self.assertEqual(rep.status_code, 409)
        self.assertIn('avoir', rep.data['detail'])

    def test_module_desactive_refuse_tout_endpoint(self, _):
        fa = f.facture(r=self.r)
        self.profil.module_factures_actif = False
        self.profil.save()
        for methode, url in (('get', '/api/factures/'), ('post', '/api/factures/'), ('get', f'/api/factures/{fa.pk}/'),
                             ('post', f'/api/factures/{fa.pk}/emettre/')):
            rep = getattr(self.pro(), methode)(url, {}, format='json')
            self.assertEqual(rep.status_code, 403, url)
            self.assertIn('module factures', rep.data['detail'])


class ListeATraiterUniqueRuleTests(ApiTestCase):
    def test_calculee_a_chaque_lecture(self):
        r = f.rdv(statut='a_qualifier')
        self.assertEqual(self.pro().get('/api/a-traiter/?type=rdv_a_qualifier').data['total'], 1)
        r.statut = 'prevu'
        r.save()
        self.assertEqual(self.pro().get('/api/a-traiter/?type=rdv_a_qualifier').data['total'], 0)

    def test_elements_des_modules_inactifs_absents(self):
        p = f.profil()
        r = f.rdv(debut=timezone.now() + timedelta(hours=10), avance_demandee=Decimal('20.00'))
        f.ligne(r)
        p.modules_actives = {**(p.modules_actives or {}), 'avances': True}
        p.save()
        self.assertEqual(self.pro().get('/api/a-traiter/?type=avance_non_payee').data['total'], 1)
        p.modules_actives = {**p.modules_actives, 'avances': False}
        p.save()
        self.assertEqual(self.pro().get('/api/a-traiter/?type=avance_non_payee').data['total'], 0)


class PagesDesModulesInactifsMasqueesRuleTests(ApiTestCase):
    def test_module_actif_ecriture_permise(self):
        f.profil_factures()
        rep = self.pro().post('/api/factures/', {'client': f.client().pk, 'date': '2026-11-30'}, format='json')
        self.assertEqual(rep.status_code, 201)
        self.assertTrue(self.pro().get('/api/profil/').data['module_factures_actif'])

    def test_module_inactif_ecriture_refusee_avec_message(self):
        f.profil()
        rep = self.pro().post('/api/factures/', {'client': f.client().pk, 'date': '2026-11-30'}, format='json')
        self.assertEqual(rep.status_code, 403)
        self.assertIn('Émettre des factures', rep.data['detail'])
        self.assertFalse(self.pro().get('/api/profil/').data['module_factures_actif'])


class RapprocherJobTests(TestCase):
    """La file est simulée : `executer_en_attente` joue les tâches comme le ferait le worker."""

    def setUp(self):
        self.r = f.rdv()
        f.ligne(self.r)

    def test_la_tache_rapproche_hors_de_la_requete(self):
        p = f.paiement(montant='60.00', moyen='virement', libelle=f'Virement {self.r.code_reference}')
        t = taches.lancer('rapprocher', p.pk, PRO)
        self.assertFalse(p.affectations.exists())
        taches.executer_en_attente()
        t.refresh_from_db()
        self.assertEqual(t.statut, 'reussie')
        a = p.affectations.get()
        self.assertEqual((a.methode, a.validee, a.rendez_vous_id), ('code_reference', True, self.r.pk))

    def test_un_echec_est_enregistre_et_visible(self):
        p = f.paiement()
        t = taches.lancer('rapprocher', p.pk, PRO)
        with mock.patch('api.services.paiements.rapprocher', side_effect=RuntimeError('boom')):
            taches.executer_en_attente()
        t.refresh_from_db()
        self.assertEqual(t.statut, 'echouee')
        self.assertEqual(t.message, taches.MSG_ECHEC)
        self.assertTrue(TacheFond.objects.filter(nom='rapprocher', statut='echouee').exists())

    def test_un_second_lancement_concurrent_est_refuse(self):
        p = f.paiement()
        taches.lancer('rapprocher', p.pk, PRO)
        with self.assertRaises(taches.TacheDejaEnCours):
            taches.lancer('rapprocher', p.pk, PRO)
        self.assertIsNone(taches.lancer_si_libre('rapprocher', p.pk, PRO))
        taches.lancer('rapprocher', f.paiement().pk, PRO)  # un autre paiement passe
