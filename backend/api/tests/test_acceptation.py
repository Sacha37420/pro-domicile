"""Lot 18 — règle « Tests d'acceptation exigés » : chacun des 28 critères du cahier des charges est un
test nommé. Le registre ci-dessous dit quel test porte chaque critère ; `test_chaque_critere_a_son_test`
échoue si un test est renommé ou retiré. Les critères 15 et 18, sans test dédié avant ce lot, sont
écrits ici. Aucun appel réseau : Stripe est simulé par des événements signés."""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from api import taches
from api.models import Affectation

from . import fabrique as f
from .outils import ApiTestCase
from .test_bons_stripe import WebhookMixin, bon, charge, connexion_stripe, evenement, rdv_avec_ligne

# (n°, critère du cahier, module de test, classe, méthode)
REGISTRE = [
    (1, 'Un paiement n’est jamais modifié ni supprimé', 'test_regles_paiements', 'PaiementImmuableEtChaineRuleTests', 'test_modification_et_suppression_refusees'),
    (2, 'Le chaînage détecte un paiement supprimé', 'test_regles_paiements', 'PaiementImmuableEtChaineRuleTests', 'test_rupture_de_chaine_signalee'),
    (3, 'Une période de TVA déclarée ne change plus', 'test_tva', 'PeriodeDeclareeJamaisRecalculeeRuleTests', 'test_periode_declaree_refuse_le_recalcul'),
    (4, 'L’avance n’est comptée qu’une fois dans la TVA', 'test_tva', 'AvanceEtTVACompteeUneFoisRuleTests', 'test_l_avance_n_est_jamais_recomptee'),
    (5, 'Un report déplace l’avance sans nouveau paiement', 'test_regles_paiements', 'IssueProposeeALAnnulationRuleTests', 'test_report_deplace_l_affectation_sans_nouveau_paiement'),
    (6, 'Des arrhes annulées par le professionnel proposent la restitution au double', 'test_modeles_paiements', 'AnnulationModelTests', 'test_restitution_au_double_si_le_pro_annule'),
    (7, 'Une amende n’entre ni dans la TVA ni dans les charges', 'test_rentabilite', 'RisquesHorsTVAEtHorsChargesRuleTests', 'test_une_amende_en_charge_est_refusee'),
    (8, 'Coût de risque sur un cas calculé à la main', 'test_risques', 'CoutDeRisqueAttenduRuleTests', 'test_somme_des_risques_actifs_applicables'),
    (9, 'Le comptable ne lit ni les notes ni la fiche santé', 'test_regles_socle', 'FicheSanteJamaisPartageeNiExporteeRuleTests', 'test_le_comptable_ne_la_lit_jamais'),
    (9, 'Le comptable ne lit pas les notes', 'test_regles_socle', 'NotesClientSansDonneesDeSanteRuleTests', 'test_notes_jamais_rendues_au_comptable'),
    (10, 'Pas de fiche santé sans consentement', 'test_regles_socle', 'FicheSanteConditionnelleRuleTests', 'test_refusee_sans_consentement_explicite'),
    (11, 'Changer de métier n’écrase aucune prestation', 'test_regles_socle', 'ChoisirUnMetierProposeLesPrestationsModelesRuleTests', 'test_changer_de_metier_ne_modifie_ni_ne_supprime_aucune_prestation'),
    (12, 'Un autre professionnel ne voit rien', 'test_regles_rdv', 'UnProfessionnelNeVoitQueSesDonneesRuleTests', 'test_rdv_d_un_autre_invisible_et_intouchable'),
    (13, 'Le webhook refuse une fausse signature', 'test_bons_stripe', 'WebhookIdempotentRuleTests', 'test_cas_interdit_signature_invalide_n_ecrit_rien'),
    (14, 'Avec agenda_externe, aucune écriture vers Google Agenda', 'test_ecriture_agenda', 'EcritureVersLAgendaQuandLAppFaitFoiRuleTests', 'test_cas_interdit_l_agenda_externe_fait_foi_rien_n_est_jamais_ecrit'),
    (15, 'Un acompte payé 3 semaines avant est rapproché', 'test_acceptation', 'TestsDAcceptationExigesRuleTests', 'test_acompte_paye_trois_semaines_avant_est_rapproche'),
    (16, 'Un paiement SumUp pendant le RDV, au reste à payer, est rapproché', 'test_bons_stripe', 'RapprochementParScoreRuleTests', 'test_cas_permis_solde_sumup_pendant_le_rdv'),
    (17, 'Une vente de bon cadeau n’est affectée à aucun RDV', 'test_bons_stripe', 'VenteDeBonCadeauJamaisAffecteeAUnRDVRuleTests', 'test_cas_interdit_affecter_une_vente_de_bon'),
    (18, 'Un bon utilisé deux fois a le bon solde', 'test_acceptation', 'TestsDAcceptationExigesRuleTests', 'test_un_bon_utilise_deux_fois_a_le_bon_solde'),
    (19, 'Un versement Wecasa réparti sur plusieurs RDV porte la commission de chacun', 'test_bons_stripe', 'RepartitionDUnVersementDePlateformeRuleTests', 'test_cas_permis_versement_reparti_commission_en_frais'),
    (20, 'Aucun appel réel à Stripe, SumUp, Google ou IGN dans les tests', 'test_regles_socle', 'TestsSansAppelExterneRuleTests', 'test_un_appel_reseau_reel_fait_echouer_le_test'),
    (21, 'Le code de référence est reconnu malgré espaces, tirets et casse', 'test_rapprochement_code', 'CodeDeReferenceTolerantRuleTests', 'test_espaces_tirets_et_casse_ignores'),
    (22, 'L’ordre de rapprochement est respecté', 'test_rapprochement_code', 'OrdreDeRapprochementRuleTests', 'test_3_code_de_reference_avant_le_score'),
    (23, 'Un import ne crée rien avant « appliquer »', 'test_imports', 'ImportSansEcritureAvantAppliquerRuleTests', 'test_seul_appliquer_ecrit'),
    (24, 'Un import annulé ne supprime pas une prestation déjà utilisée', 'test_imports', 'AnnulationDUnImportRuleTests', 'test_refus_si_un_element_a_servi'),
    (25, 'Une prestation utilisée ne se supprime pas', 'test_regles_rdv', 'PrestationUtiliseeArchiveeJamaisSupprimeeRuleTests', 'test_prestation_utilisee_refusee_avec_proposition_d_archiver'),
    (26, 'Un changement de prix ne modifie aucun RDV passé', 'test_regles_rdv', 'ChangementDePrixHistoriseRuleTests', 'test_par_defaut_les_rdv_futurs_ne_suivent_pas'),
    (27, 'Un connecteur disponible sans section obligatoire est refusé', 'test_regles_socle', 'ConnecteurDisponibleGuideCompletExigeRuleTests', 'test_disponible_sans_guide_complet_refuse_avec_les_sections_manquantes'),
    (28, 'Le markdown d’aide n’exécute pas de HTML', 'test_aide', 'MarkdownDAideAssainiRuleTests', 'test_cas_interdit_html_brut_refuse_a_l_ecriture_avec_un_message'),
]


class TestsDAcceptationExigesRuleTests(WebhookMixin, ApiTestCase):
    def test_chaque_critere_a_son_test(self):
        import importlib
        self.assertEqual({n for n, *_ in REGISTRE}, set(range(1, 29)))
        for n, critere, module, classe, methode in REGISTRE:
            with self.subTest(critere=n):
                mod = importlib.import_module(f'api.tests.{module}')
                cls = getattr(mod, classe, None)
                self.assertIsNotNone(cls, f'Critère {n} « {critere} » : classe {module}.{classe} introuvable')
                self.assertTrue(callable(getattr(cls, methode, None)),
                                f'Critère {n} « {critere} » : test {classe}.{methode} introuvable')

    def test_acompte_paye_trois_semaines_avant_est_rapproche(self):
        connexion_stripe()
        cl = f.client(email='julie@exemple.fr')
        r = rdv_avec_ligne(cl=cl, avance_demandee=Decimal('40.00'), debut=timezone.now() + timedelta(days=21))
        self.poster(evenement(obj=charge(email='julie@exemple.fr', montant=4000)))
        taches.executer_en_attente()
        a = Affectation.objects.get(rendez_vous=r)
        self.assertEqual((a.validee, a.montant_affecte), (True, Decimal('40.00')))

    def test_un_bon_utilise_deux_fois_a_le_bon_solde(self):
        f.profil()
        b = bon(montant='100.00')
        for montant, attendu in (('50.00', Decimal('50.00')), ('30.00', Decimal('20.00'))):
            r = rdv_avec_ligne(prix='80.00', debut=timezone.now())
            rep = self.pro().post(f'/api/rdv/{r.pk}/cloturer/', {'bons': [{'bon': b.pk, 'montant': montant}]}, format='json')
            self.assertEqual(rep.status_code, 200, rep.data)
            b.refresh_from_db()
            self.assertEqual(b.solde(), attendu)
        self.assertEqual(b.utilisations.count(), 2)
        r = rdv_avec_ligne(prix='80.00', debut=timezone.now())
        rep = self.pro().post(f'/api/rdv/{r.pk}/cloturer/', {'bons': [{'bon': b.pk, 'montant': '30.00'}]}, format='json')
        self.assertEqual(rep.status_code, 409)
        b.refresh_from_db()
        self.assertEqual(b.solde(), Decimal('20.00'))
