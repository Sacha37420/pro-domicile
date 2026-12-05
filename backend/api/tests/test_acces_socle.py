"""Tests de droits du socle (lot 2), par l'API : propriétaire, comptable invité, autre
professionnel, groupe admins, compte hors des groupes requis."""
from decimal import Decimal

from django.utils import timezone

from api.models import (AdresseClient, ArticleAide, CanalVente, CategoriePrestation, Client, FicheSante,
                        HistoriquePrix, Metier, ModelePrestation, PartageComptable, Prestation, PrixCanal,
                        TypeConnecteur, VariantePrestation)

from . import fabrique as f
from .outils import AUTRE, COMPTABLE, PRO, ApiTestCase, resultats


class ReferentielAccesMixin:
    """Liste commune : lecture par tout membre, écriture par le groupe admins seulement."""

    url = ''
    donnees_creation: dict = {}
    donnees_modif: dict = {}

    def objet(self):
        raise NotImplementedError

    def lien(self, obj):
        return f'{self.url}{obj.pk}/'

    def test_lecture_permise_a_tout_membre(self):
        obj = self.objet()
        for c in (self.pro(), self.autre(), self.admin(), self.comptable()):
            self.assertEqual(c.get(self.url).status_code, 200)
            self.assertEqual(c.get(self.lien(obj)).status_code, 200)

    def test_hors_des_groupes_requis_ne_lit_pas(self):
        obj = self.objet()
        self.assertEqual(self.hors_groupe().get(self.url).status_code, 403)
        self.assertEqual(self.hors_groupe().get(self.lien(obj)).status_code, 403)

    def test_creation_permise_au_groupe_admins(self):
        self.assertEqual(self.admin().post(self.url, self.donnees_creation(), format='json').status_code, 201)

    def test_hors_du_groupe_admins_ne_cree_pas(self):
        r = self.pro().post(self.url, self.donnees_creation(), format='json')
        self.assertEqual(r.status_code, 403)
        self.assertIn('administrateurs', str(r.data['detail']))

    def test_modification_permise_au_groupe_admins(self):
        obj = self.objet()
        self.assertEqual(self.admin().patch(self.lien(obj), self.donnees_modif, format='json').status_code, 200)

    def test_hors_du_groupe_admins_ne_modifie_pas(self):
        obj = self.objet()
        self.assertEqual(self.pro().patch(self.lien(obj), self.donnees_modif, format='json').status_code, 403)

    def test_suppression_permise_au_groupe_admins(self):
        obj = self.objet()
        self.assertEqual(self.admin().delete(self.lien(obj)).status_code, 204)

    def test_hors_du_groupe_admins_ne_supprime_pas(self):
        obj = self.objet()
        self.assertEqual(self.pro().delete(self.lien(obj)).status_code, 403)
        self.assertEqual(self.comptable().delete(self.lien(obj)).status_code, 403)


class MetierAccessTests(ReferentielAccesMixin, ApiTestCase):
    url = '/api/metiers/'
    donnees_modif = {'nom': 'Renommé'}

    def donnees_creation(self):
        return {'nom': 'Barbière', 'slug': 'barbiere'}

    def objet(self):
        return Metier.objects.create(nom='À supprimer', slug='a-supprimer')


class ModelePrestationAccessTests(ReferentielAccesMixin, ApiTestCase):
    url = '/api/modeles-prestation/'
    donnees_modif = {'duree_minutes': 45}

    def donnees_creation(self):
        return {'metier': Metier.objects.get(slug='coiffeuse').pk, 'nom': 'Brushing'}

    def objet(self):
        return ModelePrestation.objects.create(metier=Metier.objects.get(slug='coiffeuse'), nom='Coupe')


class TypeConnecteurAccessTests(ReferentielAccesMixin, ApiTestCase):
    url = '/api/connecteurs/'
    donnees_modif = {'ordre': 999}

    def donnees_creation(self):
        return {'slug': 'nouveau_connecteur', 'nom': 'Nouveau', 'categorie': 'paiement', 'statut': 'bientot'}

    def objet(self):
        return TypeConnecteur.objects.create(slug='a_supprimer', nom='À supprimer', categorie='autre')


class ArticleAideAccessTests(ReferentielAccesMixin, ApiTestCase):
    url = '/api/aide/articles/'
    donnees_modif = {'titre': 'Nouveau titre'}

    def lien(self, obj):
        return f'{self.url}{obj.slug}/'

    def donnees_creation(self):
        return {'slug': 'nouvel-article', 'titre': 'Nouvel article', 'categorie': 'faq',
                'sections': [{'id': 'intro', 'titre': 'Intro', 'contenu': 'Bonjour'}]}

    def objet(self):
        return ArticleAide.objects.create(slug='article-test', titre='Article', categorie='faq', publie=True,
                                          mis_a_jour_le=timezone.now())

    def test_article_non_publie_lu_par_les_seuls_administrateurs(self):
        a = ArticleAide.objects.create(slug='brouillon', titre='Brouillon', categorie='faq', publie=False,
                                       mis_a_jour_le=timezone.now())
        self.assertEqual(self.pro().get(self.lien(a)).status_code, 404)
        self.assertEqual(self.admin().get(self.lien(a)).status_code, 200)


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


class PartageComptableAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/partages-comptable/'

    def objet(self, owner=PRO):
        return PartageComptable.objects.create(owner_email=owner, email_comptable=COMPTABLE,
                                               invite_le=timezone.now())

    def donnees_creation(self):
        return {'email_comptable': 'nouveau.comptable@exemple.fr'}

    def donnees_modif(self):
        return {'actif': False}

    def test_lecture_par_le_comptable_invite(self):
        obj = self.objet()
        # Le comptable voit l'invitation qui le concerne, depuis son propre compte.
        r = self.client_de(COMPTABLE).get(self.url)
        self.assertIn(obj.pk, [p['id'] for p in resultats(r)])

    def test_ni_proprietaire_ni_comptable_ne_lit_pas(self):
        obj = self.objet()
        self.assertNotIn(obj.pk, [p['id'] for p in resultats(self.autre().get(self.url))])
        self.assertEqual(self.autre().get(self.lien(obj)).status_code, 404)

    def test_gestion_des_partages_permise_au_proprietaire(self):
        obj = self.objet()
        self.assertEqual(self.pro().patch(self.lien(obj), {'actif': False}, format='json').status_code, 200)
        obj.refresh_from_db()
        self.assertFalse(obj.actif)

    def test_non_proprietaire_ne_gere_pas_les_partages(self):
        obj = self.objet()
        self.assertEqual(self.client_de(COMPTABLE).patch(self.lien(obj), {'actif': False}, format='json')
                         .status_code, 404)
        obj.refresh_from_db()
        self.assertTrue(obj.actif)


class ProfilProAccessTests(ApiTestCase):
    def test_lecture_permise_au_proprietaire(self):
        f.profil()
        r = self.pro().get('/api/profil/')
        self.assertEqual(r.status_code, 200)
        self.assertIn('agenda_qui_fait_foi', r.data)
        self.assertIn('etape_assistant', r.data)

    def test_lecture_par_le_comptable_invite(self):
        f.profil(raison_sociale='Institut Julie')
        r = self.comptable().get('/api/profil/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['raison_sociale'], 'Institut Julie')

    def test_ni_proprietaire_ni_comptable_ne_lit_pas(self):
        f.profil(raison_sociale='Institut Julie')
        r = self.autre().get('/api/profil/')
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.client_de(COMPTABLE, pour=PRO).get('/api/profil/').status_code, 404)

    def test_creation_permise_au_proprietaire(self):
        r = self.pro().put('/api/profil/', {'metier_principal': Metier.objects.get(slug='coiffeuse').pk},
                           format='json')
        self.assertEqual(r.status_code, 201)

    def test_non_proprietaire_ne_cree_pas(self):
        PartageComptable.objects.create(owner_email=AUTRE, email_comptable=COMPTABLE, invite_le=timezone.now())
        r = self.client_de(COMPTABLE, pour=AUTRE).put('/api/profil/', {}, format='json')
        self.assertEqual(r.status_code, 403)
        self.assertFalse(f.ProfilPro.objects.filter(owner_email=AUTRE).exists())

    def test_modification_permise_au_proprietaire(self):
        f.profil()
        r = self.pro().put('/api/profil/', {'raison_sociale': 'Nouveau nom'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['raison_sociale'], 'Nouveau nom')

    def test_non_proprietaire_ne_modifie_pas(self):
        f.profil(raison_sociale='Avant')
        self.assertEqual(self.comptable().put('/api/profil/', {'raison_sociale': 'X'}, format='json').status_code, 403)
        self.autre().put('/api/profil/', {'raison_sociale': 'X'}, format='json')  # crée le profil de l'autre
        self.assertEqual(f.ProfilPro.objects.get(owner_email=PRO).raison_sociale, 'Avant')

    def test_agenda_qui_fait_foi_et_etape_assistant_masques_sauf_au_proprietaire(self):
        f.profil()
        r = self.comptable().get('/api/profil/')
        self.assertNotIn('agenda_qui_fait_foi', r.data)
        self.assertNotIn('etape_assistant', r.data)


class ClientAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/clients/'
    champ_masque = 'notes'

    def objet(self, owner=PRO):
        return f.client(owner, notes='Préfère le matin')

    def donnees_creation(self):
        return {'nom': 'Durand', 'prenom': 'Léa'}

    def donnees_modif(self):
        return {'telephone': '0600000000'}

    def test_le_comptable_ne_recoit_jamais_les_notes_dans_la_liste(self):
        self.objet()
        for c in resultats(self.comptable().get(self.url)):
            self.assertNotIn('notes', c)


class FicheSanteAccessTests(ApiTestCase):
    def setUp(self):
        f.profil()
        self.cl = f.client()
        self.url = f'/api/clients/{self.cl.pk}/fiche-sante/'
        self.donnees = {'allergies': 'Latex', 'consentement_explicite': timezone.now().isoformat()}

    def test_lecture_permise_au_proprietaire(self):
        FicheSante.objects.create(client=self.cl, allergies='Latex', consentement_explicite=timezone.now())
        r = self.pro().get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['allergies'], 'Latex')

    def test_non_proprietaire_ne_lit_pas(self):
        FicheSante.objects.create(client=self.cl, allergies='Latex', consentement_explicite=timezone.now())
        self.assertEqual(self.autre().get(self.url).status_code, 404)
        self.assertEqual(self.comptable().get(self.url).status_code, 404)

    def test_creation_permise_au_proprietaire(self):
        self.assertEqual(self.pro().put(self.url, self.donnees, format='json').status_code, 200)
        self.assertTrue(FicheSante.objects.filter(client=self.cl).exists())

    def test_non_proprietaire_ne_cree_pas(self):
        self.assertEqual(self.autre().put(self.url, self.donnees, format='json').status_code, 404)
        self.assertIn(self.comptable().put(self.url, self.donnees, format='json').status_code, (403, 404))
        self.assertFalse(FicheSante.objects.exists())

    def test_modification_permise_au_proprietaire(self):
        FicheSante.objects.create(client=self.cl, allergies='Latex', consentement_explicite=timezone.now())
        d = dict(self.donnees, allergies='Arachide')
        self.assertEqual(self.pro().put(self.url, d, format='json').status_code, 200)
        self.assertEqual(FicheSante.objects.get(client=self.cl).allergies, 'Arachide')

    def test_non_proprietaire_ne_modifie_pas(self):
        FicheSante.objects.create(client=self.cl, allergies='Latex', consentement_explicite=timezone.now())
        self.autre().put(self.url, dict(self.donnees, allergies='X'), format='json')
        self.comptable().put(self.url, dict(self.donnees, allergies='X'), format='json')
        self.assertEqual(FicheSante.objects.get(client=self.cl).allergies, 'Latex')

    def test_suppression_permise_au_proprietaire(self):
        FicheSante.objects.create(client=self.cl, consentement_explicite=timezone.now())
        self.assertEqual(self.pro().delete(f'/api/clients/{self.cl.pk}/').status_code, 204)
        self.assertFalse(FicheSante.objects.exists())

    def test_non_proprietaire_ne_supprime_pas(self):
        FicheSante.objects.create(client=self.cl, consentement_explicite=timezone.now())
        self.assertEqual(self.autre().delete(f'/api/clients/{self.cl.pk}/').status_code, 404)
        self.assertIn(self.comptable().delete(f'/api/clients/{self.cl.pk}/').status_code, (403, 404))
        self.assertTrue(FicheSante.objects.exists())


class AdresseClientAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/adresses/'
    champ_masque = 'instructions_acces'

    def setUp(self):
        self.cl = f.client()

    def objet(self, owner=PRO):
        cl = self.cl if owner == PRO else f.client(owner)
        return f.adresse(cl, instructions_acces='Code 1234')

    def url_creation(self):
        return f'/api/clients/{self.cl.pk}/adresses/'

    def donnees_creation(self):
        return {'adresse': '3 rue Neuve', 'ville': 'Lyon'}

    def donnees_modif(self):
        return {'ville': 'Villeurbanne'}

    def test_non_proprietaire_ne_cree_pas(self):
        super().test_non_proprietaire_ne_cree_pas()
        r = self.autre().post(self.url_creation(), self.donnees_creation(), format='json')
        self.assertEqual(r.status_code, 404)


class PrestationAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/prestations/'

    def objet(self, owner=PRO):
        return f.prestation(owner)

    def donnees_creation(self):
        return {'nom': 'Manucure', 'duree_minutes': 45, 'prix_ttc': '35.00'}

    def donnees_modif(self):
        return {'nom': 'Manucure express'}


class CanalVenteAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/canaux/'

    def objet(self, owner=PRO):
        return f.canal(owner)

    def donnees_creation(self):
        return {'nom': 'Treatwell', 'type': 'plateforme', 'commission_pourcentage': '25'}

    def donnees_modif(self):
        return {'commission_pourcentage': '20'}


class PrixCanalAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/prix-canal/'

    def setUp(self):
        self.p, self.c = f.prestation(), f.canal()

    def objet(self, owner=PRO):
        if owner == PRO:
            return PrixCanal.objects.create(prestation=self.p, canal=self.c, prix_ttc=Decimal('70'))
        return PrixCanal.objects.create(prestation=f.prestation(owner), canal=f.canal(owner), prix_ttc=Decimal('70'))

    def donnees_creation(self):
        return {'prestation': self.p.pk, 'canal': f.canal(nom='Autre canal').pk, 'prix_ttc': '65'}

    def donnees_modif(self):
        return {'prix_ttc': '75'}

    def test_ne_vise_pas_la_prestation_d_un_autre(self):
        p_autre = f.prestation(AUTRE)
        r = self.pro().post(self.url, {'prestation': p_autre.pk, 'canal': self.c.pk, 'prix_ttc': '1'}, format='json')
        self.assertEqual(r.status_code, 400)


class CategoriePrestationAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/categories-prestation/'

    def objet(self, owner=PRO):
        return f.categorie(owner)

    def donnees_creation(self):
        return {'nom': 'Épilation', 'ordre': 2}

    def donnees_modif(self):
        return {'ordre': 5}


class VariantePrestationAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/variantes/'

    def setUp(self):
        self.p = f.prestation()

    def objet(self, owner=PRO):
        return f.variante(self.p if owner == PRO else f.prestation(owner))

    def url_creation(self):
        return f'/api/prestations/{self.p.pk}/variantes/'

    def donnees_creation(self):
        return {'libelle': '90 min', 'duree_minutes': 90, 'prix_ttc': '80'}

    def donnees_modif(self):
        return {'libelle': '1 h 30'}


class HistoriquePrixAccessTests(ApiTestCase):
    def setUp(self):
        self.p = f.prestation()
        HistoriquePrix.objects.create(prestation=self.p, prix_ttc=Decimal('60'), taux_tva='20',
                                      date_effet=timezone.now(), modifie_par=PRO)
        self.url = f'/api/prestations/{self.p.pk}/historique-prix/'

    def test_lecture_permise_au_proprietaire(self):
        self.assertEqual(len(resultats(self.pro().get(self.url))), 1)

    def test_lecture_par_le_comptable_invite(self):
        self.assertEqual(len(resultats(self.comptable().get(self.url))), 1)

    def test_ni_proprietaire_ni_comptable_ne_lit_pas(self):
        self.assertEqual(self.autre().get(self.url).status_code, 404)

    def test_creation_permise_au_proprietaire(self):
        r = self.pro().patch(f'/api/prestations/{self.p.pk}/', {'prix_ttc': '65.00'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(HistoriquePrix.objects.filter(prestation=self.p).count(), 2)

    def test_non_proprietaire_ne_cree_pas(self):
        self.comptable().patch(f'/api/prestations/{self.p.pk}/', {'prix_ttc': '65.00'}, format='json')
        self.autre().patch(f'/api/prestations/{self.p.pk}/', {'prix_ttc': '65.00'}, format='json')
        self.assertEqual(HistoriquePrix.objects.filter(prestation=self.p).count(), 1)
        self.assertEqual(Prestation.objects.get(pk=self.p.pk).prix_ttc, Decimal('60.00'))


# Les classes « Mixin » ne sont pas des tests : seules les classes concrètes ci-dessus le sont.
del ReferentielAccesMixin, ProAccesMixin
_ = (AdresseClient, CanalVente, CategoriePrestation, Client, VariantePrestation)
