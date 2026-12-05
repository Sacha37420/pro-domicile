"""Tests de modèles du lot 5 : Paiement, Affectation, Annulation, Facture (contraintes nommées) et cycle de Facture."""
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.db.models import ProtectedError
from django.test import TestCase
from django.utils import timezone

from api import storage_client
from api.models import Affectation, Annulation, Facture, Paiement, PaiementImmuable

from . import fabrique as f
from .outils import AUTRE, PRO, ApiTestCase
from .test_modeles_socle import RefusMixin


def contrainte_existe(nom: str) -> bool:
    with connection.cursor() as c:
        c.execute('SELECT 1 FROM pg_constraint WHERE conname = %s UNION SELECT 1 FROM pg_indexes WHERE indexname = %s',
                  [nom, nom])
        return c.fetchone() is not None


class PaiementModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        p = f.paiement(montant='80.00', frais_prestataire=Decimal('1.50'))
        self.assertEqual(p.net, Decimal('78.50'))
        self.assertRegex(p.empreinte_chainage, r'^[0-9a-f]{64}$')
        self.assertEqual(p.statut, 'encaisse')

    def test_champ_requis_manquant_refuse(self):
        p = Paiement(owner_email=PRO, source='manuel', identifiant_externe='x', montant_brut=Decimal('1'),
                     net=Decimal('1'), date_encaissement=timezone.now(), moyen='especes', empreinte_chainage='0' * 64)
        self.assertChampRequis(p, 'nature')

    def test_suppression_des_relations(self):
        cv = f.canal()
        p = f.paiement(canal=cv)
        cv.delete()
        p.refresh_from_db()
        self.assertIsNone(p.canal_id)
        # Un paiement corrigé ne se supprime jamais : la relation `corrige` ne casse donc pas.
        with self.assertRaises(PaiementImmuable):
            p.delete()
        with self.assertRaises(PaiementImmuable):
            Paiement.objects.filter(pk=p.pk).delete()

    def test_unique_identifiant_externe_par_source(self):
        f.paiement(identifiant_externe='ch_1')
        self.assertTrue(contrainte_existe('paiement_identifiant_externe_unique_par_source'))
        self.assertRefuseEnBase(lambda: Paiement.objects.bulk_create([Paiement(
            owner_email=PRO, source='manuel', identifiant_externe='ch_1', nature='solde', montant_brut=1, net=1,
            date_encaissement=timezone.now(), moyen='especes', empreinte_chainage='0' * 64)]))
        f.paiement(owner=AUTRE, identifiant_externe='ch_1')  # un autre professionnel : permis

    def test_net_coherent(self):
        self.assertTrue(contrainte_existe('paiement_net_coherent'))
        self.assertRefuseEnBase(lambda: Paiement.objects.bulk_create([Paiement(
            owner_email=PRO, source='manuel', identifiant_externe='n', nature='solde', montant_brut=10,
            frais_prestataire=1, net=10, date_encaissement=timezone.now(), moyen='especes',
            empreinte_chainage='0' * 64)]))


class AffectationModelTests(RefusMixin, TestCase):
    def setUp(self):
        self.r = f.rdv()
        self.p = f.paiement()

    def test_creation_valide(self):
        a = f.affectation(self.p, self.r, score=Decimal('0.95'))
        a.full_clean()
        self.assertEqual(a.frais_affectes, Decimal('0'))

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(Affectation(paiement=self.p, rendez_vous=self.r, montant_affecte=1, raison='x'), 'methode')

    def test_suppression_des_relations(self):
        f.affectation(self.p, self.r)
        with self.assertRaises(ProtectedError):
            self.r.delete()

    def test_unique_paiement_rdv(self):
        f.affectation(self.p, self.r)
        self.assertTrue(contrainte_existe('affectation_unique'))
        self.assertRefuseEnBase(lambda: f.affectation(self.p, self.r))

    def test_score_entre_0_et_1(self):
        self.assertTrue(contrainte_existe('affectation_score_0_1'))
        self.assertRefuseEnBase(lambda: f.affectation(self.p, self.r, score=Decimal('1.5')))
        self.assertRefuseEnBase(lambda: f.affectation(self.p, self.r, score=Decimal('-0.1')))


class AnnulationModelTests(RefusMixin, TestCase):
    def setUp(self):
        self.r = f.rdv(statut='annule')

    def creer(self, **kw):
        kw.setdefault('initiative', 'client')
        kw.setdefault('issue_avance', 'remboursee')
        return Annulation.objects.create(rendez_vous=self.r, date=timezone.now(), **kw)

    def test_creation_valide(self):
        a = self.creer()
        a.full_clean()
        self.assertEqual(a.montant_concerne, Decimal('0'))

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(Annulation(rendez_vous=self.r, date=timezone.now(), initiative='client'), 'issue_avance')

    def test_suppression_des_relations(self):
        nouveau = f.rdv(cl=self.r.client)
        a = self.creer(issue_avance='remboursee', nouveau_rdv=nouveau)
        nouveau.delete()
        a.refresh_from_db()
        self.assertIsNone(a.nouveau_rdv_id)
        self.r.delete()
        self.assertFalse(Annulation.objects.filter(pk=a.pk).exists())

    def test_report_exige_le_nouveau_rdv(self):
        self.assertTrue(contrainte_existe('annulation_report_avec_nouveau_rdv'))
        self.assertRefuseEnBase(lambda: self.creer(issue_avance='reportee'))

    def test_restitution_au_double_si_le_pro_annule(self):
        self.assertTrue(contrainte_existe('annulation_double_si_pro'))
        self.assertRefuseEnBase(lambda: self.creer(issue_avance='restituee_au_double', initiative='client'))
        self.creer(issue_avance='restituee_au_double', initiative='pro')


class FactureModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        fa = f.facture()
        fa.full_clean()
        self.assertEqual((fa.statut, fa.type, fa.numero), ('brouillon', 'facture', None))

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(Facture(owner_email=PRO, date=timezone.localdate()), 'client')

    def test_suppression_des_relations(self):
        r = f.rdv()
        fa = f.facture(r=r)
        avoir = f.facture(cl=fa.client, type='avoir', facture_origine=fa)
        with self.assertRaises(ProtectedError):
            fa.client.delete()
        fa.rendez_vous = None
        r.delete()  # SET_NULL
        fa.delete()
        avoir.refresh_from_db()
        self.assertIsNone(avoir.facture_origine_id)

    def test_pdf_depose_et_lu_par_le_client_storage_simule(self):
        f.profil_factures()
        fa = f.facture(r=f.rdv())
        stock = {}

        def deposer(owner, chemin, contenu, ct):
            stock[chemin] = contenu
            return chemin

        with mock.patch.object(storage_client, 'deposer', side_effect=deposer), \
                mock.patch.object(storage_client, 'lire', side_effect=lambda o, c: (stock[c], 'application/pdf')):
            from api.services.factures import emettre
            emettre(fa)
            fa.refresh_from_db()
            octets, ct = storage_client.lire(PRO, fa.pdf)
        self.assertTrue(octets.startswith(b'%PDF'))
        self.assertEqual(ct, 'application/pdf')

    def test_numero_unique_par_professionnel(self):
        self.assertTrue(contrainte_existe('facture_numero_unique'))
        f.facture(numero='F2026-00001', statut='emise')
        self.assertRefuseEnBase(lambda: f.facture(numero='F2026-00001', statut='emise'))
        f.facture(owner=AUTRE, numero='F2026-00001', statut='emise')
        f.facture()
        f.facture()  # plusieurs brouillons sans numéro : permis


@mock.patch.object(storage_client, 'deposer', side_effect=lambda o, c, b, t: c)
class FactureStateTests(ApiTestCase):
    def setUp(self):
        f.profil_factures()
        self.cl = f.client(email='julie@exemple.fr')
        self.r = f.rdv(cl=self.cl)
        f.ligne(self.r)

    def emettre(self, fa, client=None, **data):
        return (client or self.pro()).post(f'/api/factures/{fa.pk}/emettre/', data, format='json')

    def test_creee_en_brouillon(self, _):
        r = self.pro().post('/api/factures/', {'client': self.cl.pk, 'rendez_vous': self.r.pk,
                                               'date': timezone.localdate().isoformat()}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['statut'], 'brouillon')
        self.assertEqual(r.data['total_ttc'], '60.00')

    def test_brouillon_vers_emise(self, _):
        fa = f.facture(r=self.r)
        self.assertEqual(self.emettre(fa, self.comptable()).status_code, 403)
        r = self.emettre(fa)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['statut'], 'emise')
        self.assertTrue(r.data['numero'].startswith(f'F{timezone.localdate().year}-'))

    def test_emise_vers_envoyee(self, _):
        fa = f.facture(r=self.r)
        self.emettre(fa)
        self.assertEqual(self.emettre(fa, self.comptable(), envoyer_email=True).status_code, 403)
        r = self.emettre(fa, envoyer_email=True)
        self.assertEqual(r.data['statut'], 'envoyee')

    def test_emise_ou_envoyee_vers_payee(self, _):
        fa = f.facture(r=self.r)
        self.emettre(fa)
        p = f.paiement()
        a = f.affectation(p, self.r, validee=False)
        self.assertEqual(self.comptable().post(f'/api/affectations/{a.pk}/valider/').status_code, 403)
        fa.refresh_from_db()
        self.assertEqual(fa.statut, 'emise')
        self.assertEqual(self.pro().post(f'/api/affectations/{a.pk}/valider/').status_code, 200)
        fa.refresh_from_db()
        self.assertEqual(fa.statut, 'payee')

    def test_transition_non_declaree_refusee(self, _):
        fa = f.facture(r=self.r)
        r = self.pro().patch(f'/api/factures/{fa.pk}/', {'statut': 'payee'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('statut', r.data)
        self.emettre(fa)
        self.assertEqual(self.emettre(fa).status_code, 409)  # émise → émise : rien à faire

    def test_emise_envoyee_payee_ne_se_modifient_plus(self, _):
        for statut in ('emise', 'envoyee', 'payee'):
            fa = f.facture(r=self.r, statut=statut, numero=f'X-{statut}')
            r = self.pro().patch(f'/api/factures/{fa.pk}/', {'date': '2026-01-02'}, format='json')
            self.assertEqual(r.status_code, 409, statut)
            self.assertEqual(r.data['proposition'], 'avoir')
            self.assertEqual(self.pro().delete(f'/api/factures/{fa.pk}/').status_code, 409)


