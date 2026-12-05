"""Tests de droits du lot 5, par l'API : propriétaire, comptable invité, autre professionnel."""
from unittest import mock

from django.utils import timezone

from api import taches
from api.models import Paiement

from . import fabrique as f
from .mixins import ProAccesMixin
from .outils import AUTRE, PRO, ApiTestCase


class PaiementAccessTests(ProAccesMixin, ApiTestCase):
    """Un paiement ne se modifie ni ne se supprime (journal) : seuls lecture et création sont testés ici."""

    url = '/api/paiements/'
    modifiable = False
    supprimable = False

    def objet(self, owner=PRO):
        return f.paiement(owner=owner)

    def url_creation(self):
        return '/api/paiements/manuel/'

    def donnees_creation(self):
        return {'moyen': 'especes', 'montant_brut': '45.00', 'date_encaissement': timezone.now().isoformat()}

    @mock.patch.object(taches, 'lancer_si_libre')
    def test_creation_permise_au_proprietaire(self, _):
        super().test_creation_permise_au_proprietaire()

    def test_ni_modification_ni_suppression_par_l_api(self):
        p = self.objet()
        self.assertEqual(self.pro().patch(self.lien(p), {'libelle': 'x'}, format='json').status_code, 405)
        self.assertEqual(self.pro().delete(self.lien(p)).status_code, 405)
        self.assertTrue(Paiement.objects.filter(pk=p.pk).exists())

    def test_la_liste_ne_montre_que_les_paiements_du_professionnel(self):
        mien, autre = self.objet(), self.objet(owner=AUTRE)
        ids = [x['id'] for x in self.pro().get(self.url).data['results']]
        self.assertIn(mien.pk, ids)
        self.assertNotIn(autre.pk, ids)


class AffectationAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/affectations/'

    def setUp(self):
        self.r = f.rdv()

    def objet(self, owner=PRO):
        r = self.r if owner == PRO else f.rdv(owner=owner)
        return f.affectation(f.paiement(owner=owner), r)

    def donnees_creation(self):
        return {'paiement': f.paiement(montant='30.00').pk, 'rendez_vous': self.r.pk, 'montant_affecte': '30.00'}

    def donnees_modif(self):
        return {'montant_affecte': '50.00'}

    def test_un_autre_professionnel_n_affecte_pas_a_mon_rdv(self):
        p = f.paiement(owner=AUTRE)
        r = self.autre().post(self.url, {'paiement': p.pk, 'rendez_vous': self.r.pk}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertFalse(self.r.affectations.exists())


class AnnulationAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/annulations/'

    def objet(self, owner=PRO):
        from api.models import Annulation
        return Annulation.objects.create(rendez_vous=f.rdv(owner=owner, statut='annule'), date=timezone.now(),
                                         initiative='client', issue_avance='remboursee')

    def donnees_creation(self):
        return {'rendez_vous': f.rdv(statut='annule').pk, 'initiative': 'client', 'issue_avance': 'conservee'}

    def donnees_modif(self):
        return {'issue_avance': 'conservee', 'motif': 'Client prévenu tard'}

    def test_creation_par_l_annulation_du_rdv(self):
        from datetime import timedelta
        r = f.rdv(debut=timezone.now() + timedelta(days=5))  # dans le délai sans frais
        rep = self.pro().post(f'/api/rdv/{r.pk}/annuler/', {'initiative': 'client'}, format='json')
        self.assertEqual(rep.status_code, 200, rep.data)
        self.assertEqual(rep.data['annulation']['issue_avance'], 'remboursee')
        self.assertEqual(self.comptable().post(f'/api/rdv/{f.rdv().pk}/annuler/', {}, format='json').status_code, 403)

    def test_rdv_non_annule_refuse(self):
        r = self.pro().post(self.url, {'rendez_vous': f.rdv().pk, 'initiative': 'client',
                                       'issue_avance': 'remboursee'}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_rdv_d_un_autre_refuse(self):
        r = self.pro().post(self.url, {'rendez_vous': f.rdv(owner=AUTRE, statut='annule').pk, 'initiative': 'client',
                                       'issue_avance': 'remboursee'}, format='json')
        self.assertEqual(r.status_code, 400)


@mock.patch('api.storage_client.deposer', side_effect=lambda o, c, b, t: c)
class FactureAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/factures/'

    def setUp(self):
        f.profil_factures()
        f.profil_factures(owner=AUTRE)

    def objet(self, owner=PRO):
        return f.facture(owner=owner)

    def donnees_creation(self):
        return {'client': f.client(nom='Facturé').pk, 'date': timezone.localdate().isoformat()}

    def donnees_modif(self):
        return {'date': '2026-11-30'}

    def test_lecture_permise_au_proprietaire(self, _):
        super().test_lecture_permise_au_proprietaire()

    def test_lecture_par_le_comptable_invite(self, _):
        super().test_lecture_par_le_comptable_invite()

    def test_ni_proprietaire_ni_comptable_ne_lit_pas(self, _):
        super().test_ni_proprietaire_ni_comptable_ne_lit_pas()

    def test_creation_permise_au_proprietaire(self, _):
        super().test_creation_permise_au_proprietaire()

    def test_non_proprietaire_ne_cree_pas(self, _):
        super().test_non_proprietaire_ne_cree_pas()

    def test_modification_permise_au_proprietaire(self, _):
        super().test_modification_permise_au_proprietaire()

    def test_non_proprietaire_ne_modifie_pas(self, _):
        super().test_non_proprietaire_ne_modifie_pas()

    def test_suppression_permise_au_proprietaire(self, _):
        super().test_suppression_permise_au_proprietaire()

    def test_non_proprietaire_ne_supprime_pas(self, _):
        super().test_non_proprietaire_ne_supprime_pas()

    def test_champ_reserve_au_proprietaire(self, _):
        super().test_champ_reserve_au_proprietaire()

    def test_client_d_un_autre_refuse(self, _):
        r = self.pro().post(self.url, {'client': f.client(owner=AUTRE).pk, 'date': '2026-11-30'}, format='json')
        self.assertEqual(r.status_code, 400)
