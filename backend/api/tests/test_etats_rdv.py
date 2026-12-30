"""Cycle de vie du RendezVous : chaque transition est une action du serveur qui vérifie l'état
courant et qui la demande."""
from datetime import timedelta

from api.models import RendezVous
from api.services import rdv as svc

from . import fabrique as f
from .outils import ApiTestCase


class RendezVousStateTests(ApiTestCase):
    def rdv(self, statut):
        r = f.rdv(statut=statut)
        f.ligne(r)
        return r

    def action(self, client, r, nom, data=None, attendu=200):
        rep = client.post(f'/api/rdv/{r.pk}/{nom}/', data or {}, format='json')
        self.assertEqual(rep.status_code, attendu, f'{nom} depuis {r.statut} : {rep.status_code} {rep.data}')
        return rep

    def permise(self, depart, nom, arrivee, data=None):
        for statut in depart:
            r = self.rdv(statut)
            self.action(self.pro(), r, nom, data, 201 if nom == 'rouvrir' else 200)
            r.refresh_from_db()
            self.assertEqual(r.statut, arrivee, f'{nom} depuis {statut}')

    def refusee_au_non_proprietaire(self, depart, nom, data=None):
        for statut in depart:
            r = self.rdv(statut)
            self.action(self.comptable(), r, nom, data, 403)
            self.action(self.autre(), r, nom, data, 404)
            r.refresh_from_db()
            self.assertEqual(r.statut, statut)

    def test_un_rdv_cree_est_a_qualifier(self):
        r = RendezVous.objects.create(owner_email='x@exemple.fr', client=f.client(owner='x@exemple.fr'),
                                      debut=f.maintenant(), fin=f.maintenant() + timedelta(hours=1))
        self.assertEqual(r.statut, 'a_qualifier')

    def test_a_qualifier_vers_prevu(self):
        self.permise(['a_qualifier'], 'qualifier', 'prevu')
        self.refusee_au_non_proprietaire(['a_qualifier'], 'qualifier')

    def test_a_qualifier_vers_ignore(self):
        self.permise(['a_qualifier'], 'ignorer', 'ignore')
        self.refusee_au_non_proprietaire(['a_qualifier'], 'ignorer')

    def test_prevu_vers_confirme(self):
        self.permise(['prevu'], 'confirmer', 'confirme')
        self.refusee_au_non_proprietaire(['prevu'], 'confirmer')

    def test_confirme_vers_effectue(self):
        self.permise(['confirme'], 'effectuer', 'effectue')
        self.refusee_au_non_proprietaire(['confirme'], 'effectuer')

    def test_vers_cloture(self):
        self.permise(['prevu', 'confirme', 'effectue'], 'cloturer', 'cloture')
        self.refusee_au_non_proprietaire(['prevu', 'confirme', 'effectue'], 'cloturer')

    def test_vers_annule(self):
        self.permise(['a_qualifier', 'prevu', 'confirme'], 'annuler', 'annule')
        self.refusee_au_non_proprietaire(['a_qualifier', 'prevu', 'confirme'], 'annuler')

    def test_annulation_par_l_agenda(self):
        # Transition du job sync_agendas (lot 16) : a_qualifier, prevu, confirme → annule.
        for statut in ('a_qualifier', 'prevu', 'confirme'):
            r = svc.transition(self.rdv(statut), 'annuler_par_agenda')
            self.assertEqual(r.statut, 'annule')
        with self.assertRaises(svc.Conflit):
            svc.transition(self.rdv('effectue'), 'annuler_par_agenda')
        # Côté API, aucune route ne la déclenche pour un autre professionnel.
        self.refusee_au_non_proprietaire(['a_qualifier', 'prevu', 'confirme'], 'annuler')

    def test_vers_non_honore(self):
        self.permise(['prevu', 'confirme'], 'non-honore', 'non_honore')
        self.refusee_au_non_proprietaire(['prevu', 'confirme'], 'non-honore')

    def test_cloture_vers_effectue(self):
        self.permise(['cloture'], 'rouvrir', 'effectue', {'motif': 'Erreur de saisie'})
        self.refusee_au_non_proprietaire(['cloture'], 'rouvrir', {'motif': 'Erreur de saisie'})

    def test_transition_non_declaree_refusee(self):
        cas = [('a_qualifier', 'confirmer'), ('a_qualifier', 'cloturer'), ('prevu', 'effectuer'),
               ('effectue', 'annuler'), ('annule', 'confirmer'), ('ignore', 'qualifier'), ('non_honore', 'cloturer'),
               ('prevu', 'rouvrir'), ('cloture', 'annuler')]
        for statut, nom in cas:
            r = self.rdv(statut)
            rep = self.action(self.pro(), r, nom, {'motif': 'x'}, 409)
            self.assertIn('Action impossible', rep.data['detail'])
            r.refresh_from_db()
            self.assertEqual(r.statut, statut)
        # Le statut ne se modifie jamais directement.
        r = self.rdv('prevu')
        rep = self.pro().patch(f'/api/rdv/{r.pk}/', {'statut': 'cloture'}, format='json')
        self.assertEqual(rep.status_code, 400)
        self.assertIn('actions', str(rep.data['statut']))

    def test_rdv_cloture_n_est_plus_modifiable(self):
        r = self.rdv('cloture')
        ligne = r.lignes.first()
        for rep in (self.pro().patch(f'/api/rdv/{r.pk}/', {'commentaire': 'x'}, format='json'),
                    self.pro().delete(f'/api/rdv/{r.pk}/'),
                    self.pro().post(f'/api/rdv/{r.pk}/lignes/', {'prestation': ligne.prestation_id}, format='json'),
                    self.pro().patch(f'/api/lignes-rdv/{ligne.pk}/', {'quantite': 3}, format='json'),
                    self.pro().delete(f'/api/lignes-rdv/{ligne.pk}/')):
            self.assertEqual(rep.status_code, 409)
            self.assertIn('clôturé', rep.data['detail'])
        self.assertEqual(r.lignes.count(), 1)
