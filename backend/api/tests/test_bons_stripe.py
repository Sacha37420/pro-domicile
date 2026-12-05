"""Tests du lot 8 : bons cadeaux, webhook Stripe, SumUp, relevés et attestations de plateforme,
rapprochement par fenêtre. Aucun appel réseau : Stripe, SumUp et storage sont simulés."""
import json
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.db.models import ProtectedError
from django.test import TestCase
from django.utils import timezone

from api import storage_client, taches
from api.models import (Affectation, AttestationPlateforme, BonCadeau, Connexion, EvenementWebhook, ExecutionSynchro,
                        Paiement, TacheFond, TypeConnecteur, UtilisationBon)
from api.services import a_traiter
from api.services import bons as svc_bons
from api.services import stripe as svc_stripe
from api.services import sumup as svc_sumup
from api.services.paiements import encaisse_du_jour
from api.services.rdv import reste_a_payer

from . import fabrique as f
from .mixins import ProAccesMixin
from .outils import AUTRE, PRO, ApiTestCase, resultats
from .test_imports import StorageSimule
from .test_modeles_paiements import contrainte_existe
from .test_modeles_socle import RefusMixin

SECRET = 'whsec_test_secret'
JETON = 'J' * 40


def connexion_stripe(owner=PRO, jeton=JETON, cle='', **kw):
    c = Connexion(owner_email=owner, type=TypeConnecteur.objects.get(slug='stripe'), jeton_webhook=jeton, **kw)
    c.poser_secret('secret_webhook', SECRET)
    if cle:
        c.poser_secret('cle_api', cle)
    c.save()
    return c


def connexion_sumup(owner=PRO, cle='sup_cle'):
    c = Connexion(owner_email=owner, type=TypeConnecteur.objects.get(slug='sumup'))
    c.poser_secret('cle_api', cle)
    c.save()
    return c


def bon(owner=PRO, montant='100.00', **kw):
    kw.setdefault('code', svc_bons.nouveau_code(owner))
    kw.setdefault('vendu_le', timezone.localdate())
    kw.setdefault('valable_jusqu_au', timezone.localdate() + timedelta(days=365))
    kw.setdefault('nature_tva', 'usages_multiples')
    return BonCadeau.objects.create(owner_email=owner, acheteur_nom='Claire Dupont', montant_initial=Decimal(montant), **kw)


def rdv_avec_ligne(owner=PRO, prix='60.00', **kw):
    r = f.rdv(owner=owner, **kw)
    f.ligne(r, f.prestation(owner=owner, prix=prix))
    return r


def charge(ident='ch_1', pi='pi_1', montant=4000, email='', frais=None, created=None, **kw):
    c = {'id': ident, 'object': 'charge', 'payment_intent': pi, 'amount': montant, 'currency': 'eur', 'status': 'succeeded',
         'paid': True, 'created': int((created or timezone.now()).timestamp()),
         'billing_details': {'name': 'Julie Martin', 'email': email}, 'metadata': {}, 'refunds': {'data': []},
         'balance_transaction': {'fee': frais} if frais is not None else 'txn_1'}
    c.update(kw)
    return c


def evenement(ident='evt_1', type_='charge.succeeded', obj=None):
    return {'id': ident, 'type': type_, 'data': {'object': obj if obj is not None else charge()}}


class WebhookMixin:
    def poster(self, evt, jeton=JETON, secret=SECRET, signature=None):
        corps = json.dumps(evt).encode()
        sig = signature if signature is not None else svc_stripe.signer(corps, secret)
        with self.captureOnCommitCallbacks(execute=True):
            return self.anonyme().post(f'/api/webhooks/stripe/{jeton}/', data=corps, content_type='application/json',
                                       HTTP_STRIPE_SIGNATURE=sig)


# ── Modèles ──────────────────────────────────────────────────────────────────
class BonCadeauModelTests(StorageSimule, RefusMixin, TestCase):
    def test_creation_valide(self):
        b = bon()
        b.full_clean()
        self.assertEqual((b.statut, b.origine, b.type, b.solde()), ('actif', 'saisi', 'montant', Decimal('100.00')))

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(BonCadeau(owner_email=PRO, code='ABCDEF', montant_initial=10, vendu_le=date.today(),
                                         valable_jusqu_au=date.today(), nature_tva='usage_unique'), 'acheteur_nom')
        self.assertChampRequis(BonCadeau(owner_email=PRO, code='AB1', acheteur_nom='x', montant_initial=10,
                                         vendu_le=date.today(), valable_jusqu_au=date.today(), nature_tva='usage_unique'),
                               'code')  # motif : pas de 0, O, 1, I

    def test_suppression_des_relations(self):
        p = f.prestation()
        b = bon(prestation_offerte=p)  # bon « montant » qui mentionne une prestation : SET_NULL
        vente = f.paiement(nature='vente_bon_cadeau')
        BonCadeau.objects.filter(pk=b.pk).update(paiement_vente=vente)
        from api.models import Prestation
        Prestation.objects.filter(pk=p.pk).delete()
        b.refresh_from_db()
        self.assertIsNone(b.prestation_offerte)
        self.assertEqual(b.paiement_vente_id, vente.pk)  # un paiement ne se supprime jamais (journal)

    def test_prestation_d_un_bon_prestation_non_supprimable(self):
        from api.services.prestations import utilisations as utilisations_prestation
        p = f.prestation()
        bon(type='prestation', prestation_offerte=p)
        self.assertTrue(any('bon cadeau' in u for u in utilisations_prestation(p)))

    def test_pdf_depose_et_relu_par_storage(self):
        b = bon()
        self.assertEqual(svc_bons.deposer_pdf(b), '')
        b.refresh_from_db()
        octets, type_ = storage_client.lire(PRO, b.pdf)
        self.assertTrue(octets.startswith(b'%PDF'))
        self.assertEqual(type_, 'application/pdf')

    def test_unique_owner_code(self):
        self.assertTrue(contrainte_existe('bon_code_unique'))
        bon(code='ABCDEF')
        self.assertRefuseEnBase(lambda: bon(code='ABCDEF'))
        bon(owner=AUTRE, code='ABCDEF')

    def test_check_prestation_si_type_prestation(self):
        self.assertTrue(contrainte_existe('bon_prestation_si_type_prestation'))
        self.assertRefuseEnBase(lambda: bon(type='prestation'))


class UtilisationBonModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        u = UtilisationBon.objects.create(bon=bon(), rendez_vous=f.rdv(), montant_utilise=Decimal('20'), date=date.today())
        self.assertEqual(u.bon.solde(), Decimal('80.00'))

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(UtilisationBon(bon=bon(), rendez_vous=f.rdv(), montant_utilise=Decimal('5')), 'date')

    def test_suppression_protegee(self):
        u = UtilisationBon.objects.create(bon=bon(), rendez_vous=f.rdv(), montant_utilise=Decimal('20'), date=date.today())
        with self.assertRaises(ProtectedError):
            u.bon.delete()
        with self.assertRaises(ProtectedError):
            u.rendez_vous.delete()

    def test_check_montant_positif(self):
        self.assertTrue(contrainte_existe('utilisation_montant_positif'))
        self.assertRefuseEnBase(lambda: UtilisationBon.objects.create(bon=bon(), rendez_vous=f.rdv(), montant_utilise=0,
                                                                      date=date.today()))


class EvenementWebhookModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        e = EvenementWebhook.objects.create(owner_email=PRO, fournisseur='stripe', identifiant_evenement='evt_1',
                                            type_evenement='charge.succeeded', recu_le=timezone.now())
        self.assertFalse(e.traite)

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(EvenementWebhook(owner_email=PRO, fournisseur='stripe', type_evenement='x',
                                                recu_le=timezone.now()), 'identifiant_evenement')

    def test_unique_fournisseur_identifiant(self):
        self.assertTrue(contrainte_existe('evenement_webhook_unique'))
        cree = lambda: EvenementWebhook.objects.create(owner_email=PRO, fournisseur='stripe',  # noqa: E731
                                                        identifiant_evenement='evt_1', type_evenement='x',
                                                        recu_le=timezone.now())
        cree()
        self.assertRefuseEnBase(cree)


class AttestationPlateformeModelTests(StorageSimule, RefusMixin, TestCase):
    def test_creation_valide(self):
        a = AttestationPlateforme.objects.create(owner_email=PRO, canal=f.canal(type='plateforme'), annee=2025,
                                                 montant_declare=Decimal('1200'))
        a.full_clean()

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(AttestationPlateforme(owner_email=PRO, canal=f.canal(), montant_declare=1), 'annee')
        self.assertChampRequis(AttestationPlateforme(owner_email=PRO, canal=f.canal(nom='B'), annee=1999,
                                                     montant_declare=1), 'annee')

    def test_suppression_du_canal_protegee(self):
        c = f.canal(type='plateforme')
        AttestationPlateforme.objects.create(owner_email=PRO, canal=c, annee=2025, montant_declare=1)
        with self.assertRaises(ProtectedError):
            c.delete()

    def test_document_depose_et_relu(self):
        chemin = storage_client.deposer(PRO, 'attestations/a.pdf', b'%PDF-1.4 test', 'application/pdf')
        a = AttestationPlateforme.objects.create(owner_email=PRO, canal=f.canal(type='plateforme'), annee=2025,
                                                 montant_declare=1, document=chemin)
        self.assertEqual(storage_client.lire(PRO, a.document)[0], b'%PDF-1.4 test')

    def test_unique_owner_canal_annee(self):
        self.assertTrue(contrainte_existe('attestation_unique'))
        c = f.canal(type='plateforme')
        AttestationPlateforme.objects.create(owner_email=PRO, canal=c, annee=2025, montant_declare=1)
        self.assertRefuseEnBase(lambda: AttestationPlateforme.objects.create(owner_email=PRO, canal=c, annee=2025,
                                                                             montant_declare=2))


# ── Droits ───────────────────────────────────────────────────────────────────
class BonCadeauAccessTests(StorageSimule, ProAccesMixin, ApiTestCase):
    url = '/api/bons-cadeaux/'

    def objet(self, owner=PRO):
        return bon(owner=owner)

    def donnees_creation(self):
        return {'acheteur_nom': 'Claire Dupont', 'montant_initial': '50.00'}

    def donnees_modif(self):
        return {'beneficiaire_nom': 'Léa'}


class UtilisationBonAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/utilisations-bons/'

    def objet(self, owner=PRO):
        return UtilisationBon.objects.create(bon=bon(owner=owner), rendez_vous=f.rdv(owner=owner),
                                             montant_utilise=Decimal('10'), date=date.today())

    def donnees_creation(self):
        return {'bon': bon().pk, 'rendez_vous': f.rdv().pk, 'montant_utilise': '15.00'}

    def donnees_modif(self):
        return {'montant_utilise': '12.00'}


class EvenementWebhookAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/evenements-webhook/'
    lisible_par_comptable = False
    modifiable = supprimable = False

    def objet(self, owner=PRO):
        return EvenementWebhook.objects.create(owner_email=owner, fournisseur='stripe',
                                               identifiant_evenement=f'evt_{owner}', type_evenement='charge.succeeded',
                                               recu_le=timezone.now())

    def test_creation_permise_au_proprietaire(self):
        """Un événement naît d'un webhook reçu pour la connexion du propriétaire, jamais d'un POST."""
        self.assertEqual(self.pro().post(self.url, {}, format='json').status_code, 405)

    def test_non_proprietaire_ne_cree_pas(self):
        self.assertIn(self.comptable().post(self.url, {}, format='json').status_code, (403, 405))


class AttestationPlateformeAccessTests(StorageSimule, ProAccesMixin, ApiTestCase):
    url = '/api/attestations-plateforme/'

    def objet(self, owner=PRO):
        return AttestationPlateforme.objects.create(owner_email=owner, canal=f.canal(owner=owner, type='plateforme'),
                                                    annee=2025, montant_declare=Decimal('900'))

    def donnees_creation(self):
        return {'canal': f.canal(nom='Wecasa', type='plateforme').pk, 'annee': 2024, 'montant_declare': '1000.00'}

    def donnees_modif(self):
        return {'montant_declare': '950.00'}


# ── Cycle de vie du bon ──────────────────────────────────────────────────────
class BonCadeauStateTests(ApiTestCase):
    def setUp(self):
        self.b = bon(montant='100.00')

    def cloturer(self, client, r, montant):
        return client.post(f'/api/rdv/{r.pk}/cloturer/', {'bons': [{'bon': self.b.pk, 'montant': montant}]}, format='json')

    def test_cree_actif(self):
        self.assertEqual(self.b.statut, 'actif')

    def test_actif_vers_partiellement_utilise_par_le_proprietaire(self):
        r = rdv_avec_ligne(prix='60.00')
        self.assertEqual(self.cloturer(self.pro(), r, '60.00').status_code, 200)
        self.b.refresh_from_db()
        self.assertEqual((self.b.statut, self.b.solde()), ('partiellement_utilise', Decimal('40.00')))

    def test_actif_vers_partiellement_utilise_refuse_au_non_proprietaire(self):
        r = rdv_avec_ligne()
        self.assertIn(self.cloturer(self.comptable(), r, '60.00').status_code, (403, 404))
        self.assertIn(self.cloturer(self.autre(), r, '60.00').status_code, (403, 404))
        self.b.refresh_from_db()
        self.assertEqual(self.b.statut, 'actif')

    def test_vers_utilise_par_le_proprietaire(self):
        r = rdv_avec_ligne(prix='100.00')
        self.assertEqual(self.cloturer(self.pro(), r, '100.00').status_code, 200)
        self.b.refresh_from_db()
        self.assertEqual(self.b.statut, 'utilise')
        self.assertEqual(reste_a_payer(r), Decimal('0'))

    def test_vers_utilise_refuse_au_non_proprietaire(self):
        r = rdv_avec_ligne(prix='100.00')
        self.assertIn(self.cloturer(self.comptable(), r, '100.00').status_code, (403, 404))
        self.b.refresh_from_db()
        self.assertEqual(self.b.statut, 'actif')

    def test_vers_expire_par_la_tache(self):
        BonCadeau.objects.filter(pk=self.b.pk).update(valable_jusqu_au=timezone.localdate() - timedelta(days=1))
        taches.lancer('bons_cadeaux_echeances', owner_email=PRO)
        taches.executer_en_attente()
        self.b.refresh_from_db()
        self.assertEqual(self.b.statut, 'expire')

    def test_vers_expire_refuse_au_non_proprietaire(self):
        """Le statut ne s'écrit pas par l'API, ni par le comptable ni par le propriétaire."""
        self.assertIn(self.comptable().patch(f'/api/bons-cadeaux/{self.b.pk}/', {'statut': 'expire'}, format='json')
                      .status_code, (403, 404))
        self.pro().patch(f'/api/bons-cadeaux/{self.b.pk}/', {'statut': 'expire'}, format='json')
        self.b.refresh_from_db()
        self.assertEqual(self.b.statut, 'actif')

    def test_vers_annule_par_le_proprietaire_avec_remboursement(self):
        vente = f.paiement(nature='vente_bon_cadeau', montant='100.00')
        BonCadeau.objects.filter(pk=self.b.pk).update(paiement_vente=vente)
        UtilisationBon.objects.create(bon=self.b, rendez_vous=f.rdv(), montant_utilise=Decimal('30'), date=date.today())
        r = self.pro().post(f'/api/bons-cadeaux/{self.b.pk}/annuler/', {}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        remboursement = Paiement.objects.get(pk=r.data['remboursement'])
        self.assertEqual((remboursement.montant_brut, remboursement.nature, remboursement.corrige_id),
                         (Decimal('-70.00'), 'remboursement', vente.pk))

    def test_vers_annule_refuse_au_non_proprietaire(self):
        self.assertIn(self.comptable().post(f'/api/bons-cadeaux/{self.b.pk}/annuler/', {}, format='json').status_code,
                      (403, 404))
        self.assertEqual(self.autre().post(f'/api/bons-cadeaux/{self.b.pk}/annuler/', {}, format='json').status_code, 404)

    def test_etats_geles(self):
        for statut in ('utilise', 'expire', 'annule'):
            BonCadeau.objects.filter(pk=self.b.pk).update(statut=statut)
            r = self.pro().post(f'/api/bons-cadeaux/{self.b.pk}/annuler/', {}, format='json')
            self.assertEqual(r.status_code, 409, statut)
            self.assertIn('Action impossible', r.data['detail'])
            self.assertEqual(self.cloturer(self.pro(), rdv_avec_ligne(), '10.00').status_code, 409, statut)
            self.assertEqual(self.pro().patch(f'/api/bons-cadeaux/{self.b.pk}/', {'beneficiaire_nom': 'x'},
                                              format='json').status_code, 400, statut)


# ── Routes ───────────────────────────────────────────────────────────────────
class WebhooksApiTests(WebhookMixin, ApiTestCase):
    def test_repond_sans_jeton_d_utilisateur(self):
        connexion_stripe()
        r = self.poster(evenement())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, {'recu': True})  # rien d'autre n'est rendu

    def test_jeton_inconnu_404_sans_detail(self):
        connexion_stripe()
        r = self.poster(evenement(), jeton='X' * 40)
        self.assertEqual(r.status_code, 404)
        self.assertFalse(r.content)

    def test_connexion_non_stripe_404(self):
        c = connexion_sumup()
        Connexion.objects.filter(pk=c.pk).update(jeton_webhook='S' * 40)
        self.assertEqual(self.poster(evenement(), jeton='S' * 40).status_code, 404)

    def test_un_jeton_keycloak_ne_change_rien(self):
        connexion_stripe()
        corps = json.dumps(evenement()).encode()
        r = self.pro().post(f'/api/webhooks/stripe/{JETON}/', data=corps, content_type='application/json',
                            HTTP_STRIPE_SIGNATURE='t=1,v1=faux')
        self.assertEqual(r.status_code, 400)


class BonsCadeauxApiTests(StorageSimule, ApiTestCase):
    def test_liste(self):
        bon()
        BonCadeau.objects.filter(pk=bon().pk).update(statut='utilise')
        self.assertEqual(len(resultats(self.verifier_route('GET', '/api/bons-cadeaux/'))), 2)
        self.assertEqual(len(resultats(self.pro().get('/api/bons-cadeaux/?statut=actif'))), 1)

    def test_creation(self):
        r = self.verifier_route('POST', '/api/bons-cadeaux/', {'acheteur_nom': 'Claire', 'montant_initial': '80.00',
                                                               'moyen_paiement': 'especes'}, attendu=201)
        b = BonCadeau.objects.get(pk=r.data['id'])
        self.assertRegex(b.code, r'^[A-HJ-NP-Z2-9]{8}$')
        self.assertEqual(b.valable_jusqu_au, b.vendu_le.replace(year=b.vendu_le.year + 1))
        self.assertTrue(b.pdf)
        self.assertEqual((b.paiement_vente.nature, b.paiement_vente.montant_brut), ('vente_bon_cadeau', Decimal('80.00')))

    def test_creation_bon_prestation(self):
        p = f.prestation(prix='75.00')
        r = self.pro().post('/api/bons-cadeaux/', {'acheteur_nom': 'Claire', 'type': 'prestation',
                                                   'prestation_offerte': p.pk}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['montant_initial'], '75.00')

    def test_lecture(self):
        self.verifier_route('GET', f'/api/bons-cadeaux/{bon().pk}/')

    def test_modification(self):
        self.verifier_route('PATCH', f'/api/bons-cadeaux/{bon().pk}/', {'beneficiaire_nom': 'Léa'})

    def test_montant_non_modifiable(self):
        r = self.pro().patch(f'/api/bons-cadeaux/{bon().pk}/', {'montant_initial': '500.00'}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_annuler(self):
        self.verifier_route('POST', f'/api/bons-cadeaux/{bon().pk}/annuler/')

    def test_liste_des_attestations(self):
        AttestationPlateforme.objects.create(owner_email=PRO, canal=f.canal(type='plateforme'), annee=2025,
                                             montant_declare=1)
        self.assertEqual(len(resultats(self.verifier_route('GET', '/api/attestations-plateforme/'))), 1)

    def test_creation_d_attestation_avec_document(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        c = f.canal(type='plateforme')
        self.verifier_route('POST', '/api/attestations-plateforme/', {'canal': c.pk, 'annee': 2025, 'montant_declare': '10'},
                            attendu=201)
        doc = SimpleUploadedFile('a.pdf', b'%PDF-1.4', content_type='application/pdf')
        r = self.pro().post('/api/attestations-plateforme/', {'canal': c.pk, 'annee': 2024, 'montant_declare': '10',
                                                              'fichier': doc}, format='multipart')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(r.data['document'].startswith('attestations/'))

    def test_modification_d_attestation(self):
        a = AttestationPlateforme.objects.create(owner_email=PRO, canal=f.canal(type='plateforme'), annee=2025,
                                                 montant_declare=1)
        self.verifier_route('PATCH', f'/api/attestations-plateforme/{a.pk}/', {'montant_declare': '20.00'})


# ── Règles ───────────────────────────────────────────────────────────────────
class RapprochementParScoreRuleTests(WebhookMixin, ApiTestCase):
    def setUp(self):
        self.c = connexion_stripe()
        self.cl = f.client(email='julie@exemple.fr')

    def test_cas_permis_avance_stripe_rattachee(self):
        r = rdv_avec_ligne(cl=self.cl, avance_demandee=Decimal('40.00'), debut=timezone.now() + timedelta(days=10))
        self.poster(evenement(obj=charge(email='julie@exemple.fr', montant=4000)))
        taches.executer_en_attente()
        a = Affectation.objects.get(rendez_vous=r)
        self.assertEqual((a.validee, a.methode, a.montant_affecte), (True, 'score_auto', Decimal('40.00')))
        self.assertEqual(a.paiement.nature, 'arrhes')  # nature par défaut du profil

    def test_date_du_rendez_vous_indiquee_au_lien(self):
        debut = timezone.now() + timedelta(days=12)
        r = rdv_avec_ligne(cl=f.client(nom='Autre'), avance_demandee=Decimal('40.00'), debut=debut)
        rdv_avec_ligne(cl=f.client(nom='Tiers'), avance_demandee=Decimal('40.00'), debut=debut + timedelta(days=2))
        session = {'id': 'cs_1', 'payment_intent': 'pi_9', 'payment_status': 'paid', 'amount_total': 4000,
                   'created': int(timezone.now().timestamp()), 'customer_details': {'name': 'X', 'email': ''},
                   'custom_fields': [{'key': 'daterendezvous', 'label': {'custom': 'Date du rendez-vous'},
                                      'text': {'value': timezone.localdate(debut).strftime('%d/%m/%Y')}}]}
        self.poster(evenement(type_='checkout.session.completed', obj=session))
        taches.executer_en_attente()
        a = Affectation.objects.get(paiement__identifiant_externe='pi_9')
        self.assertEqual((a.rendez_vous_id, a.validee), (r.pk, True))
        self.assertIn('date du rendez-vous', a.raison)

    def test_cas_permis_solde_sumup_pendant_le_rdv(self):
        r = rdv_avec_ligne(debut=timezone.now() - timedelta(minutes=30), prix='55.00')
        c = connexion_sumup()
        with self.captureOnCommitCallbacks(execute=True):
            svc_sumup.ecrire_transaction(c, {'id': 't1', 'status': 'SUCCESSFUL', 'type': 'PAYMENT', 'amount': 55.0,
                                             'currency': 'EUR', 'timestamp': timezone.now().isoformat()})
        taches.executer_en_attente()
        self.assertTrue(Affectation.objects.filter(rendez_vous=r, validee=True).exists())

    def test_cas_interdit_hors_fenetre(self):
        r = rdv_avec_ligne(cl=self.cl, avance_demandee=Decimal('40.00'), debut=timezone.now() + timedelta(days=90))
        self.poster(evenement(obj=charge(email='julie@exemple.fr', montant=4000)))
        taches.executer_en_attente()
        self.assertFalse(Affectation.objects.filter(rendez_vous=r).exists())
        self.assertIn('paiement_non_affecte', [e['type'] for e in a_traiter.elements(PRO)])


class VenteDeBonCadeauJamaisAffecteeAUnRDVRuleTests(WebhookMixin, StorageSimule, ApiTestCase):
    def test_cas_permis_vente_declaree_cree_le_bon(self):
        c = connexion_stripe(liens_stripe_declares={'plink_bon': 'bon_cadeau'})
        rdv_avec_ligne(avance_demandee=Decimal('50.00'), debut=timezone.now() + timedelta(days=3))
        session = {'id': 'cs_b', 'payment_intent': 'pi_b', 'payment_status': 'paid', 'amount_total': 5000,
                   'payment_link': 'plink_bon', 'created': int(timezone.now().timestamp()),
                   'customer_details': {'name': 'Claire Dupont', 'email': 'claire@exemple.fr'}}
        self.poster(evenement(type_='checkout.session.completed', obj=session))
        taches.executer_en_attente()
        p = Paiement.objects.get(identifiant_externe='pi_b')
        self.assertEqual(p.nature, 'vente_bon_cadeau')
        b = BonCadeau.objects.get(paiement_vente=p)
        self.assertEqual((b.origine, b.montant_initial, b.acheteur_email), ('stripe', Decimal('50.00'), 'claire@exemple.fr'))
        self.assertFalse(p.affectations.exists())
        self.assertIsNotNone(c)

    def test_cas_interdit_affecter_une_vente_de_bon(self):
        p = f.paiement(nature='vente_bon_cadeau', montant='50.00')
        r = self.pro().post('/api/affectations/', {'paiement': p.pk, 'rendez_vous': rdv_avec_ligne().pk,
                                                   'montant_affecte': '50.00'}, format='json')
        self.assertEqual(r.status_code, 409)
        self.assertIn('bon cadeau', r.data['detail'])


class FraisDePrestataireRuleTests(TestCase):
    def test_cas_permis_frais_stripe_portes_au_rdv_au_prorata(self):
        c = connexion_stripe(cle='rk_test')
        r = rdv_avec_ligne(debut=timezone.now() - timedelta(minutes=10), prix='40.00')
        with mock.patch.object(svc_stripe, 'appel', return_value={'data': []}):
            with self.captureOnCommitCallbacks(execute=True):
                p = svc_stripe.ecrire_paiement(c, charge(montant=4000, frais=150), session={'metadata': {'nature': 'solde'}})
        self.assertEqual((p.frais_prestataire, p.net), (Decimal('1.50'), Decimal('38.50')))
        taches.executer_en_attente()
        a = Affectation.objects.get(paiement=p)
        self.assertEqual((a.rendez_vous_id, a.frais_affectes), (r.pk, Decimal('1.50')))

    def test_cas_interdit_frais_inconnus_signales(self):
        c = connexion_stripe()
        p = svc_stripe.ecrire_paiement(c, charge(montant=4000))
        self.assertEqual(p.frais_prestataire, Decimal('0'))
        self.assertTrue(p.metadonnees_brutes.get('frais_inconnus'))


class BonCadeauTVAEtUsageRuleTests(ApiTestCase):
    def test_cas_permis_utilisation_moyen_de_paiement_pas_encaissement(self):
        f.profil()
        b = bon(montant='50.00')
        r = rdv_avec_ligne(prix='80.00', debut=timezone.now())
        avant = encaisse_du_jour(PRO, timezone.localdate())
        rep = self.pro().post(f'/api/rdv/{r.pk}/cloturer/', {'bons': [{'bon': b.pk, 'montant': '50.00'}]}, format='json')
        self.assertEqual(rep.status_code, 200, rep.data)
        self.assertEqual(rep.data['reste_a_payer'], Decimal('30.00'))
        self.assertEqual(encaisse_du_jour(PRO, timezone.localdate()), avant)
        self.assertFalse(Paiement.objects.exists())

    def test_cas_interdit_plus_que_le_solde(self):
        b = bon(montant='50.00')
        r = rdv_avec_ligne(prix='80.00')
        rep = self.pro().post(f'/api/rdv/{r.pk}/cloturer/', {'bons': [{'bon': b.pk, 'montant': '60.00'}]}, format='json')
        self.assertEqual(rep.status_code, 409)
        self.assertIn('n’a plus que 50.00 €', rep.data['detail'])
        r.refresh_from_db()
        self.assertNotEqual(r.statut, 'cloture')  # tout ou rien

    def test_bon_expire_inutilisable(self):
        b = bon(valable_jusqu_au=timezone.localdate() - timedelta(days=1), vendu_le=timezone.localdate() - timedelta(days=400))
        rep = self.pro().post(f'/api/rdv/{rdv_avec_ligne().pk}/cloturer/', {'bons': [{'bon': b.pk, 'montant': '10'}]},
                              format='json')
        self.assertEqual(rep.status_code, 409)
        self.assertIn('expiré', rep.data['detail'])

    def test_nature_tva_par_defaut_du_profil(self):
        p = f.profil()
        p.bon_cadeau_nature_tva_defaut = 'usage_unique'
        p.save()
        with mock.patch.object(storage_client, 'deposer', return_value='bons/x.pdf'):
            r = self.pro().post('/api/bons-cadeaux/', {'acheteur_nom': 'A', 'montant_initial': '20'}, format='json')
        self.assertEqual(r.data['nature_tva'], 'usage_unique')

    def test_alerte_30_jours_avant_expiration(self):
        bon(valable_jusqu_au=timezone.localdate() + timedelta(days=20))
        bon(valable_jusqu_au=timezone.localdate() + timedelta(days=60))
        alertes = [e for e in a_traiter.elements(PRO) if e['type'] == 'bon_bientot_expire']
        self.assertEqual(len(alertes), 1)


class WebhookIdempotentRuleTests(WebhookMixin, ApiTestCase):
    def setUp(self):
        connexion_stripe()

    def test_cas_permis_meme_evenement_ignore(self):
        self.assertEqual(self.poster(evenement()).status_code, 200)
        self.assertEqual(self.poster(evenement()).status_code, 200)
        self.assertEqual(Paiement.objects.count(), 1)
        self.assertEqual(EvenementWebhook.objects.count(), 1)
        # Un autre événement pour le même paiement ne le duplique pas non plus.
        self.poster(evenement(ident='evt_2'))
        self.assertEqual(Paiement.objects.count(), 1)

    def test_cas_interdit_signature_invalide_n_ecrit_rien(self):
        self.assertEqual(self.poster(evenement(), secret='mauvais').status_code, 400)
        self.assertEqual(self.poster(evenement(), signature='').status_code, 400)
        vieux = svc_stripe.signer(json.dumps(evenement()).encode(), SECRET, t=int(timezone.now().timestamp()) - 600)
        self.assertEqual(self.poster(evenement(), signature=vieux).status_code, 400)  # hors tolérance de 5 min
        self.assertEqual((Paiement.objects.count(), EvenementWebhook.objects.count()), (0, 0))

    def test_remboursement_signe_inverse(self):
        self.poster(evenement())
        rembourse = charge(refunded=True, refunds={'data': [{'id': 're_1', 'amount': 4000, 'status': 'succeeded',
                                                             'created': int(timezone.now().timestamp())}]})
        self.poster(evenement(ident='evt_r', type_='charge.refunded', obj=rembourse))
        origine = Paiement.objects.get(identifiant_externe='pi_1')
        r = Paiement.objects.get(identifiant_externe='refund-re_1')
        self.assertEqual((r.montant_brut, r.corrige_id, origine.statut), (Decimal('-40.00'), origine.pk, 'rembourse'))


class RepriseDHistoriqueRuleTests(ApiTestCase):
    def test_cas_permis_premiere_connexion_lance_la_reprise(self):
        with mock.patch.object(taches, 'lancer_si_libre') as lancer:
            r = self.pro().post('/api/connexions/', {'type': TypeConnecteur.objects.get(slug='sumup').pk,
                                                     'cle_api': 'sup_x'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        lancer.assert_called_once_with('reprise_historique', r.data['id'], PRO)

    def test_reprise_sans_doublon(self):
        c = connexion_stripe(cle='rk_test')
        vieux = timezone.now() - timedelta(days=200)
        page = {'data': [charge(ident='ch_a', pi='pi_a', created=vieux, frais=50), charge(ident='ch_b', pi='pi_b', frais=50)],
                'has_more': False}
        with mock.patch.object(svc_stripe, 'appel', side_effect=lambda cle, chemin, params=None:
                               page if chemin == '/charges' else {'data': []}):
            for _ in range(2):
                taches.lancer('reprise_historique', c.pk, PRO)
                taches.executer_en_attente()
        self.assertEqual(Paiement.objects.filter(source='stripe').count(), 2)
        ex = ExecutionSynchro.objects.filter(connexion=c, type='reprise_historique').order_by('id')
        self.assertEqual([e.nombre_importes for e in ex], [2, 0])
        c.refresh_from_db()
        self.assertIsNotNone(c.historique_importe_le)

    def test_cas_interdit_sans_cle_pas_de_reprise(self):
        with mock.patch.object(taches, 'lancer_si_libre') as lancer:
            self.pro().post('/api/connexions/', {'type': TypeConnecteur.objects.get(slug='sumup').pk}, format='json')
        lancer.assert_not_called()


class ComparaisonAnnuelleDesPlateformesRuleTests(ApiTestCase):
    def test_cas_permis_ecart_affiche(self):
        c = f.canal(nom='Wecasa', type='plateforme')
        annee = timezone.localdate().year - 1
        quand = timezone.make_aware(timezone.datetime(annee, 6, 1, 12))
        f.paiement(nature='versement_plateforme', montant='300.00', canal=c, quand=quand)
        f.paiement(nature='versement_plateforme', montant='100.00', canal=c, quand=quand + timedelta(days=400))
        r = self.pro().post('/api/attestations-plateforme/', {'canal': c.pk, 'annee': annee, 'montant_declare': '320.00'},
                            format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data['total_app'], r.data['ecart']), ('300.00', '20.00'))

    def test_cas_interdit_canal_qui_n_est_pas_une_plateforme(self):
        c = f.canal(nom='Direct', type='direct')
        r = self.pro().post('/api/attestations-plateforme/', {'canal': c.pk, 'annee': 2025, 'montant_declare': '1'},
                            format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('pas un canal de type plateforme', str(r.data['canal']))


class RepartitionDUnVersementDePlateformeRuleTests(StorageSimule, ApiTestCase):
    def setUp(self):
        super().setUp()
        self.canal = f.canal(nom='Wecasa', type='plateforme', commission_pourcentage=Decimal('20'))
        hier = timezone.now() - timedelta(days=3)
        self.r1 = rdv_avec_ligne(prix='50.00', debut=hier, statut='cloture', canal=self.canal)
        self.r2 = rdv_avec_ligne(prix='50.00', debut=hier - timedelta(days=1), statut='cloture', canal=self.canal)
        self.autre = rdv_avec_ligne(prix='50.00', debut=hier, statut='cloture')  # autre canal

    def importer(self, contenu):
        from django.core.files.uploadedfile import SimpleUploadedFile
        fichier = SimpleUploadedFile('releve.csv', contenu.encode(), content_type='text/csv')
        with self.captureOnCommitCallbacks(execute=True):
            return self.pro().post('/api/imports/releve-plateforme/', {'canal': self.canal.pk, 'fichier': fichier},
                                   format='multipart')

    def test_cas_permis_versement_reparti_commission_en_frais(self):
        jour = timezone.localdate().strftime('%d/%m/%Y')
        r = self.importer(f'Date;Montant brut;Commission;Net;Référence\n{jour};100,00;20,00;80,00;V-001\n')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data['importes'], r.data['ignores']), (1, 0))
        taches.executer_en_attente()
        p = Paiement.objects.get(source='wecasa_releve')
        self.assertEqual((p.nature, p.montant_brut, p.frais_prestataire, p.net),
                         ('versement_plateforme', Decimal('100.00'), Decimal('20.00'), Decimal('80.00')))
        suggestions = list(p.affectations.order_by('rendez_vous__debut'))
        self.assertEqual({a.rendez_vous_id for a in suggestions}, {self.r1.pk, self.r2.pk})
        self.assertEqual([a.frais_affectes for a in suggestions], [Decimal('10.00'), Decimal('10.00')])
        self.assertFalse(any(a.validee for a in suggestions))
        rep = self.pro().post(f'/api/affectations/{suggestions[0].pk}/valider/', {}, format='json')
        self.assertEqual(rep.status_code, 200, rep.data)  # RDV clôturé : permis pour un versement

    def test_cas_interdit_reimport_sans_doublon(self):
        jour = timezone.localdate().strftime('%d/%m/%Y')
        contenu = f'Date;Montant brut;Commission;Référence\n{jour};100,00;20,00;V-001\n'
        self.importer(contenu)
        r = self.importer(contenu)
        self.assertEqual((r.data['importes'], r.data['ignores']), (0, 1))
        self.assertEqual(Paiement.objects.filter(source='wecasa_releve').count(), 1)

    def test_releve_illisible_message_clair(self):
        r = self.importer('Colonne;Autre\n1;2\n')
        self.assertEqual(r.status_code, 400)
        self.assertIn('date', str(r.data['fichier']))


class AdresseDeWebhookParConnexionRuleTests(WebhookMixin, ApiTestCase):
    def test_cas_permis_jeton_a_la_creation_et_regeneration(self):
        r = self.pro().post('/api/connexions/', {'type': TypeConnecteur.objects.get(slug='stripe').pk,
                                                 'secret_webhook': SECRET}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        c = Connexion.objects.get(pk=r.data['id'])
        self.assertGreaterEqual(len(c.jeton_webhook), 32)
        self.assertTrue(r.data['adresse_webhook'].endswith(f'/api/webhooks/stripe/{c.jeton_webhook}/'))
        ancien = c.jeton_webhook
        self.assertEqual(self.poster(evenement(), jeton=ancien).status_code, 200)
        rep = self.pro().post(f'/api/connexions/{c.pk}/regenerer-jeton-webhook/', {}, format='json')
        c.refresh_from_db()
        self.assertNotEqual(c.jeton_webhook, ancien)
        self.assertIn(c.jeton_webhook, rep.data['adresse_webhook'])
        self.assertEqual(self.poster(evenement(ident='evt_9'), jeton=ancien).status_code, 404)
        self.assertEqual(self.poster(evenement(ident='evt_9'), jeton=c.jeton_webhook).status_code, 200)

    def test_cas_interdit_pas_d_adresse_hors_stripe(self):
        c = connexion_sumup()
        r = self.pro().get(f'/api/connexions/{c.pk}/')
        self.assertIsNone(r.data['adresse_webhook'])
        rep = self.pro().post(f'/api/connexions/{c.pk}/regenerer-jeton-webhook/', {}, format='json')
        self.assertEqual(rep.status_code, 409)

    def test_le_jeton_n_est_jamais_journalise(self):
        connexion_stripe()
        with self.assertLogs(level='DEBUG') as journal:
            import logging
            logging.getLogger('api').debug('témoin')
            self.poster(evenement())
            self.poster(evenement(), jeton='Z' * 40)
            self.poster(evenement(ident='evt_x'), secret='mauvais')
        self.assertNotIn(JETON, '\n'.join(journal.output))
        self.assertNotIn('Z' * 40, '\n'.join(journal.output))


# ── Tâches de fond ───────────────────────────────────────────────────────────
class SyncStripeJobTests(TestCase):
    def test_la_planification_lance_une_synchro_par_connexion(self):
        a = connexion_stripe(cle='rk_a')
        connexion_stripe(owner=AUTRE, jeton='K' * 40)  # sans clé : rien à rattraper
        self.assertIn('sync_stripe', taches.planifier())
        taches.executer(TacheFond.objects.get(nom='sync_stripe', objet_id__isnull=True))
        self.assertEqual(list(TacheFond.objects.filter(nom='sync_stripe', objet_id__isnull=False)
                              .values_list('objet_id', flat=True)), [a.pk])

    def test_la_tache_rattrape_les_paiements(self):
        c = connexion_stripe(cle='rk_a')
        taches.lancer('sync_stripe', c.pk, PRO)
        with mock.patch.object(svc_stripe, 'appel', side_effect=lambda cle, chemin, params=None:
                               {'data': [charge(frais=20)], 'has_more': False} if chemin == '/charges' else {'data': []}):
            taches.executer_en_attente()
        ex = ExecutionSynchro.objects.get(connexion=c)
        self.assertEqual((ex.type, ex.status, ex.progress, ex.nombre_importes), ('synchro', 'reussie', 100, 1))

    def test_echec_enregistre_et_visible(self):
        c = connexion_stripe(cle='rk_a')
        taches.lancer('sync_stripe', c.pk, PRO)
        with mock.patch.object(svc_stripe, 'appel', side_effect=svc_stripe.ErreurStripe('cle_refusee')):
            taches.executer_en_attente()
        t = TacheFond.objects.get(nom='sync_stripe')
        self.assertEqual((t.statut, t.message), ('echouee', svc_stripe.MSG['cle_refusee']))
        c.refresh_from_db()
        self.assertEqual((c.etat, c.dernier_message_erreur), ('a_reconnecter', svc_stripe.MSG['cle_refusee']))

    def test_second_lancement_concurrent_refuse(self):
        c = connexion_stripe(cle='rk_a')
        taches.lancer('sync_stripe', c.pk, PRO)
        with self.assertRaises(taches.TacheDejaEnCours):
            taches.lancer('sync_stripe', c.pk, PRO)


class SyncSumupJobTests(TestCase):
    def transactions(self, cle, chemin, params=None):
        return {'items': [{'id': 'tx1', 'status': 'SUCCESSFUL', 'type': 'PAYMENT', 'amount': 45.0, 'currency': 'EUR',
                           'timestamp': timezone.now().isoformat(), 'product_summary': 'Soin'},
                          {'id': 'tx2', 'status': 'FAILED', 'type': 'PAYMENT', 'amount': 45.0,
                           'timestamp': timezone.now().isoformat()}], 'links': []}

    def test_la_planification_lance_une_synchro_par_connexion(self):
        a = connexion_sumup()
        self.assertIn('sync_sumup', taches.planifier())
        taches.executer(TacheFond.objects.get(nom='sync_sumup', objet_id__isnull=True))
        self.assertTrue(TacheFond.objects.filter(nom='sync_sumup', objet_id=a.pk).exists())

    def test_la_tache_importe_les_transactions(self):
        c = connexion_sumup()
        taches.lancer('sync_sumup', c.pk, PRO)
        with mock.patch.object(svc_sumup, 'appel', side_effect=self.transactions):
            taches.executer_en_attente()
        p = Paiement.objects.get(source='sumup')
        self.assertEqual((p.identifiant_externe, p.moyen, p.nature, p.montant_brut), ('tx1', 'terminal', 'solde', Decimal('45.00')))
        ex = ExecutionSynchro.objects.get(connexion=c)
        self.assertEqual((ex.status, ex.progress, ex.nombre_importes), ('reussie', 100, 1))

    def test_echec_enregistre_et_visible(self):
        c = connexion_sumup()
        taches.lancer('sync_sumup', c.pk, PRO)
        with mock.patch.object(svc_sumup, 'appel', side_effect=svc_sumup.ErreurSumup('indisponible')):
            taches.executer_en_attente()
        self.assertEqual(TacheFond.objects.get(nom='sync_sumup').statut, 'echouee')
        self.assertEqual(ExecutionSynchro.objects.get(connexion=c).message, svc_sumup.MSG['indisponible'])

    def test_second_lancement_concurrent_refuse(self):
        c = connexion_sumup()
        taches.lancer('sync_sumup', c.pk, PRO)
        with self.assertRaises(taches.TacheDejaEnCours):
            taches.lancer('sync_sumup', c.pk, PRO)


class BonsCadeauxEcheancesJobTests(TestCase):
    def test_la_tache_expire_les_bons_echus_hors_de_la_requete(self):
        echu = bon(valable_jusqu_au=timezone.localdate() - timedelta(days=1), vendu_le=timezone.localdate() - timedelta(days=400))
        valide = bon()
        self.assertIn('bons_cadeaux_echeances', taches.planifier())
        taches.executer_en_attente()
        echu.refresh_from_db()
        valide.refresh_from_db()
        self.assertEqual((echu.statut, valide.statut), ('expire', 'actif'))

    def test_echec_enregistre_et_visible(self):
        taches.lancer('bons_cadeaux_echeances')
        with mock.patch.object(svc_bons, 'echeances', side_effect=RuntimeError('boum')):
            taches.executer_en_attente()
        t = TacheFond.objects.get(nom='bons_cadeaux_echeances')
        self.assertEqual((t.statut, t.message), ('echouee', taches.MSG_ECHEC))
