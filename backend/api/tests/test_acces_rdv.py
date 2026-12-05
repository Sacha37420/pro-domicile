"""Tests de droits du lot 3, par l'API : propriétaire, comptable invité, autre professionnel."""
from datetime import timedelta

from django.utils import timezone

from api.models import ReouvertureRdv

from . import fabrique as f
from .mixins import ProAccesMixin
from .outils import AUTRE, COMPTABLE, PRO, ApiTestCase


class RendezVousAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/rdv/'
    champ_masque = 'commentaire'

    def objet(self, owner=PRO):
        return f.rdv(owner=owner, commentaire='Code porte 1234')

    def donnees_creation(self):
        debut = timezone.now() + timedelta(days=3)
        return {'client': f.client(nom='Nouveau').pk, 'debut': debut.isoformat(),
                'fin': (debut + timedelta(hours=1)).isoformat()}

    def donnees_modif(self):
        return {'commentaire': 'Sonner deux fois'}

    def test_la_liste_ne_montre_que_les_rdv_du_professionnel(self):
        mien, autre = self.objet(), self.objet(owner=AUTRE)
        ids = [r['id'] for r in self.pro().get(self.url).data['results']]
        self.assertIn(mien.pk, ids)
        self.assertNotIn(autre.pk, ids)


class LigneRdvAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/lignes-rdv/'

    def setUp(self):
        self.rdv = f.rdv()

    def objet(self, owner=PRO):
        r = self.rdv if owner == PRO else f.rdv(owner=owner)
        return f.ligne(r)

    def url_creation(self):
        return f'/api/rdv/{self.rdv.pk}/lignes/'

    def donnees_creation(self):
        return {'prestation': f.prestation(nom='Épilation').pk}

    def donnees_modif(self):
        return {'quantite': 2}

    def test_un_autre_professionnel_n_ajoute_pas_de_ligne(self):
        r = self.autre().post(self.url_creation(), {'prestation': f.prestation(owner=AUTRE).pk}, format='json')
        self.assertEqual(r.status_code, 404)


class ReouvertureRdvAccessTests(ApiTestCase):
    def setUp(self):
        self.rdv = f.rdv(statut='cloture')
        f.ligne(self.rdv)
        self.trace = ReouvertureRdv.objects.create(rendez_vous=f.rdv(statut='effectue', cl=self.rdv.client),
                                                   motif='Erreur', rouvert_le=timezone.now(), rouvert_par=PRO,
                                                   etat_avant_reouverture={'statut': 'cloture'})

    def lien(self):
        return f'/api/rdv/{self.trace.rendez_vous_id}/reouvertures/'

    def test_lecture_permise_au_proprietaire(self):
        r = self.pro().get(self.lien())
        self.assertEqual(r.status_code, 200)
        self.assertEqual([t['id'] for t in r.data], [self.trace.pk])

    def test_lecture_par_le_comptable_invite(self):
        r = self.comptable().get(self.lien())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data[0]['motif'], 'Erreur')

    def test_ni_proprietaire_ni_comptable_ne_lit_pas(self):
        self.assertEqual(self.autre().get(self.lien()).status_code, 404)
        self.assertEqual(self.client_de(COMPTABLE, pour=PRO).get(self.lien()).status_code, 404)

    def test_creation_permise_au_proprietaire(self):
        r = self.pro().post(f'/api/rdv/{self.rdv.pk}/rouvrir/', {'motif': 'Prestation oubliée'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['rouvert_par'], PRO)

    def test_non_proprietaire_ne_cree_pas(self):
        url = f'/api/rdv/{self.rdv.pk}/rouvrir/'
        self.assertEqual(self.comptable().post(url, {'motif': 'x'}, format='json').status_code, 403)
        self.assertEqual(self.autre().post(url, {'motif': 'x'}, format='json').status_code, 404)
        self.assertEqual(self.rdv.reouvertures.count(), 0)

    def test_aucune_route_ne_modifie_ni_ne_supprime_une_trace(self):
        self.assertEqual(self.pro().patch(f'/api/reouvertures/{self.trace.pk}/', {'motif': 'x'},
                                          format='json').status_code, 404)
        self.assertEqual(self.pro().delete(self.lien()).status_code, 405)
