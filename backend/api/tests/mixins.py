"""Mixins de tests partagés entre lots (ce ne sont pas des tests : pas de TestCase)."""
from .outils import COMPTABLE, PRO


class ProAccesMixin:
    """Donnée d'un professionnel : propriétaire en lecture-écriture, comptable invité en lecture,
    tout autre compte n'en voit rien (404) et n'écrit rien."""

    url = ''
    lisible_par_comptable = True
    champ_masque = None
    supprimable = True
    modifiable = True

    def objet(self, owner=PRO):
        raise NotImplementedError

    def donnees_creation(self):
        raise NotImplementedError

    def url_creation(self):
        return self.url

    def donnees_modif(self):
        return {}

    def lien(self, obj):
        return f'{self.url}{obj.pk}/'

    def test_lecture_permise_au_proprietaire(self):
        obj = self.objet()
        r = self.pro().get(self.lien(obj))
        self.assertEqual(r.status_code, 200)
        if self.champ_masque:
            self.assertIn(self.champ_masque, r.data)

    def test_lecture_par_le_comptable_invite(self):
        obj = self.objet()
        r = self.comptable().get(self.lien(obj))
        if self.lisible_par_comptable:
            self.assertEqual(r.status_code, 200)
        else:
            self.assertEqual(r.status_code, 404)

    def test_ni_proprietaire_ni_comptable_ne_lit_pas(self):
        obj = self.objet()
        self.assertEqual(self.autre().get(self.lien(obj)).status_code, 404)
        # Un comptable sans partage actif de ce professionnel ne lit rien non plus.
        self.assertEqual(self.client_de(COMPTABLE, pour=PRO).get(self.lien(obj)).status_code, 404)

    def test_creation_permise_au_proprietaire(self):
        r = self.pro().post(self.url_creation(), self.donnees_creation(), format='json')
        self.assertIn(r.status_code, (200, 201), r.data)

    def test_non_proprietaire_ne_cree_pas(self):
        r = self.comptable().post(self.url_creation(), self.donnees_creation(), format='json')
        self.assertIn(r.status_code, (403, 404))

    def test_modification_permise_au_proprietaire(self):
        if not self.modifiable:
            return
        obj = self.objet()
        self.assertEqual(self.pro().patch(self.lien(obj), self.donnees_modif(), format='json').status_code, 200)

    def test_non_proprietaire_ne_modifie_pas(self):
        if not self.modifiable:
            return
        obj = self.objet()
        self.assertIn(self.comptable().patch(self.lien(obj), self.donnees_modif(), format='json').status_code,
                      (403, 404))
        self.assertEqual(self.autre().patch(self.lien(obj), self.donnees_modif(), format='json').status_code, 404)

    def test_suppression_permise_au_proprietaire(self):
        if not self.supprimable:
            return
        obj = self.objet()
        self.assertEqual(self.pro().delete(self.lien(obj)).status_code, 204)

    def test_non_proprietaire_ne_supprime_pas(self):
        if not self.supprimable:
            return
        obj = self.objet()
        self.assertIn(self.comptable().delete(self.lien(obj)).status_code, (403, 404))
        self.assertEqual(self.autre().delete(self.lien(obj)).status_code, 404)
        self.assertTrue(type(obj).objects.filter(pk=obj.pk).exists())

    def test_champ_reserve_au_proprietaire(self):
        if not self.champ_masque:
            return
        obj = self.objet()
        r = self.comptable().get(self.lien(obj))
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(self.champ_masque, r.data)
