"""Tests de modèle du socle (lot 2) : création valide, champ requis manquant refusé, unicité,
contraintes de contrôle, comportement à la suppression de chaque relation."""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.utils import timezone

from api.models import (AdresseClient, ArticleAide, CanalVente, CategoriePrestation, Client, FicheSante,
                        HistoriquePrix, Import, Metier, ModelePrestation, PartageComptable, Prestation, PrixCanal,
                        ProfilPro, TypeConnecteur, VariantePrestation)

from . import fabrique as f
from .outils import PRO


class RefusMixin:
    def assertRefuseEnBase(self, fn):
        with self.assertRaises(IntegrityError), transaction.atomic():
            fn()

    def assertChampRequis(self, obj, champ):
        with self.assertRaises(ValidationError) as ctx:
            obj.full_clean()
        self.assertIn(champ, ctx.exception.message_dict)


class MetierModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        m = Metier(nom='Barbière', slug='barbiere')
        m.full_clean()
        m.save()
        self.assertTrue(m.actif)
        self.assertFalse(m.donnees_sante_possibles)
        self.assertEqual(m.modules_par_defaut, {})

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(Metier(slug='sans-nom'), 'nom')

    def test_slug_au_mauvais_format_refuse(self):
        self.assertChampRequis(Metier(nom='X', slug='Avec Espaces'), 'slug')

    def test_doublon_sur_slug_refuse(self):
        Metier.objects.create(nom='A', slug='doublon')
        self.assertRefuseEnBase(lambda: Metier.objects.create(nom='B', slug='doublon'))

    def test_contrainte_metier_slug_unique_nommee(self):
        noms = [c.name for c in Metier._meta.constraints]
        self.assertIn('metier_slug_unique', noms)


class ModelePrestationModelTests(RefusMixin, TestCase):
    def setUp(self):
        self.metier = Metier.objects.create(nom='Test', slug='test')

    def test_creation_valide(self):
        m = ModelePrestation(metier=self.metier, nom='Soin')
        m.full_clean()
        m.save()
        self.assertEqual(m.taux_tva, '20')
        self.assertEqual(m.recette_suggeree, [])

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(ModelePrestation(metier=self.metier), 'nom')

    def test_suppression_du_metier_supprime_ses_modeles(self):
        ModelePrestation.objects.create(metier=self.metier, nom='Soin')
        self.metier.delete()
        self.assertFalse(ModelePrestation.objects.filter(nom='Soin').exists())

    def test_unique_par_metier(self):
        ModelePrestation.objects.create(metier=self.metier, nom='Soin')
        self.assertRefuseEnBase(lambda: ModelePrestation.objects.create(metier=self.metier, nom='Soin'))

    def test_prix_incoherents_refuses(self):
        self.assertRefuseEnBase(lambda: ModelePrestation.objects.create(
            metier=self.metier, nom='X', prix_indicatif_min=Decimal('50'), prix_indicatif_max=Decimal('20')))
        names = [c.name for c in ModelePrestation._meta.constraints]
        self.assertIn('modele_prestation_prix_coherents', names)
        self.assertIn('modele_prestation_unique_par_metier', names)


class PartageComptableModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        p = PartageComptable(owner_email=PRO, email_comptable='Compta@Exemple.fr', invite_le=timezone.now())
        p.full_clean()
        p.save()
        self.assertEqual(p.email_comptable, 'compta@exemple.fr')
        self.assertTrue(p.actif)

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(PartageComptable(owner_email=PRO, invite_le=timezone.now()), 'email_comptable')

    def test_unique_par_professionnel_et_comptable(self):
        PartageComptable.objects.create(owner_email=PRO, email_comptable='c@exemple.fr', invite_le=timezone.now())
        self.assertRefuseEnBase(lambda: PartageComptable.objects.create(
            owner_email=PRO, email_comptable='c@exemple.fr', invite_le=timezone.now()))
        self.assertIn('partage_comptable_unique', [c.name for c in PartageComptable._meta.constraints])


class ProfilProModelTests(RefusMixin, TestCase):
    def test_creation_valide_avec_valeurs_par_defaut(self):
        p = ProfilPro.objects.create(owner_email=PRO)
        self.assertEqual(p.regime_fiscal, 'franchise_tva')
        self.assertEqual(p.modules_actives, {'stock': True, 'deplacements': True, 'risques': True, 'tva': True,
                                             'avances': True})
        self.assertEqual(p.agenda_qui_fait_foi, 'app')
        self.assertEqual(p.delai_annulation_heures, 48)

    def test_champ_requis_manquant_refuse(self):
        p = ProfilPro(owner_email=PRO, regime_fiscal='')
        self.assertChampRequis(p, 'regime_fiscal')

    def test_siret_invalide_refuse(self):
        self.assertChampRequis(ProfilPro(owner_email=PRO, siret='123'), 'siret')

    def test_un_seul_profil_par_professionnel(self):
        ProfilPro.objects.create(owner_email=PRO)
        self.assertRefuseEnBase(lambda: ProfilPro.objects.create(owner_email=PRO))

    def test_metier_principal_protege(self):
        m = Metier.objects.create(nom='Test', slug='test')
        ProfilPro.objects.create(owner_email=PRO, metier_principal=m)
        with self.assertRaises(ProtectedError):
            m.delete()

    def test_suppression_d_un_metier_secondaire_le_retire_du_profil(self):
        m = Metier.objects.create(nom='Test', slug='test')
        p = ProfilPro.objects.create(owner_email=PRO)
        p.metiers_secondaires.add(m)
        m.delete()
        self.assertEqual(p.metiers_secondaires.count(), 0)


class ClientModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        c = Client(owner_email=PRO, nom='Martin')
        c.full_clean()
        c.save()
        self.assertFalse(c.archive)

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(Client(owner_email=PRO), 'nom')

    def test_suppression_de_l_import_d_origine_garde_le_client(self):
        imp = Import.objects.create(owner_email=PRO, objet='clients', source='csv', cree_le=timezone.now())
        c = Client.objects.create(owner_email=PRO, nom='Martin', import_origine=imp)
        imp.delete()
        c.refresh_from_db()
        self.assertIsNone(c.import_origine)


class FicheSanteModelTests(RefusMixin, TestCase):
    def setUp(self):
        self.client_ = f.client()

    def test_creation_valide(self):
        fiche = FicheSante(client=self.client_, allergies='Latex', consentement_explicite=timezone.now())
        fiche.full_clean()
        fiche.save()

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(FicheSante(client=self.client_), 'consentement_explicite')

    def test_une_seule_fiche_par_client(self):
        FicheSante.objects.create(client=self.client_, consentement_explicite=timezone.now())
        self.assertRefuseEnBase(lambda: FicheSante.objects.create(client=self.client_,
                                                                  consentement_explicite=timezone.now()))

    def test_supprimee_avec_le_client(self):
        FicheSante.objects.create(client=self.client_, consentement_explicite=timezone.now())
        self.client_.delete()
        self.assertEqual(FicheSante.objects.count(), 0)


class AdresseClientModelTests(RefusMixin, TestCase):
    def setUp(self):
        self.client_ = f.client()

    def test_creation_valide(self):
        a = AdresseClient(client=self.client_, adresse='1 rue de la Paix', zone='urbaine')
        a.full_clean()
        a.save()
        self.assertFalse(a.par_defaut)

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(AdresseClient(client=self.client_), 'adresse')

    def test_latitude_hors_bornes_refusee(self):
        self.assertChampRequis(AdresseClient(client=self.client_, adresse='x', latitude=Decimal('95')), 'latitude')

    def test_supprimee_avec_le_client(self):
        f.adresse(self.client_)
        self.client_.delete()
        self.assertEqual(AdresseClient.objects.count(), 0)


class PrestationModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        p = Prestation(owner_email=PRO, nom='Soin', duree_minutes=60, prix_ttc=Decimal('50'))
        p.full_clean()
        p.save()
        self.assertEqual(p.taux_tva, '20')
        self.assertTrue(p.active)
        self.assertFalse(p.archivee)

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(Prestation(owner_email=PRO, duree_minutes=60, prix_ttc=Decimal('1')), 'nom')

    def test_prix_negatif_refuse(self):
        self.assertRefuseEnBase(lambda: Prestation.objects.create(owner_email=PRO, nom='X', duree_minutes=10,
                                                                  prix_ttc=Decimal('-1')))
        self.assertIn('prestation_prix_positif', [c.name for c in Prestation._meta.constraints])

    def test_duree_nulle_refusee(self):
        self.assertRefuseEnBase(lambda: Prestation.objects.create(owner_email=PRO, nom='X', duree_minutes=0,
                                                                  prix_ttc=Decimal('1')))
        self.assertIn('prestation_duree_positive', [c.name for c in Prestation._meta.constraints])

    def test_suppression_des_relations(self):
        metier = Metier.objects.create(nom='T', slug='t')
        modele = ModelePrestation.objects.create(metier=metier, nom='M')
        cat = f.categorie()
        imp = Import.objects.create(owner_email=PRO, objet='prestations', source='csv', cree_le=timezone.now())
        p = f.prestation(modele_origine=modele, categorie=cat, import_origine=imp)
        modele.delete()
        cat.delete()
        imp.delete()
        p.refresh_from_db()
        self.assertIsNone(p.modele_origine)
        self.assertIsNone(p.categorie)
        self.assertIsNone(p.import_origine)


class CanalVenteModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        c = CanalVente(owner_email=PRO, nom='Direct')
        c.full_clean()
        c.save()
        self.assertEqual(c.type, 'direct')
        self.assertEqual(c.mode_encaissement, 'cliente_paie_la_pro')

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(CanalVente(owner_email=PRO), 'nom')

    def test_commission_hors_bornes_refusee(self):
        self.assertChampRequis(CanalVente(owner_email=PRO, nom='X', commission_pourcentage=Decimal('150')),
                               'commission_pourcentage')

    def test_nom_unique_par_professionnel(self):
        CanalVente.objects.create(owner_email=PRO, nom='Direct')
        CanalVente.objects.create(owner_email='autre@exemple.fr', nom='Direct')
        self.assertRefuseEnBase(lambda: CanalVente.objects.create(owner_email=PRO, nom='Direct'))
        self.assertIn('canal_nom_unique', [c.name for c in CanalVente._meta.constraints])


class PrixCanalModelTests(RefusMixin, TestCase):
    def setUp(self):
        self.p, self.c = f.prestation(), f.canal()

    def test_creation_valide_prix_vide_permis(self):
        pc = PrixCanal(prestation=self.p, canal=self.c)
        pc.full_clean()
        pc.save()
        self.assertIsNone(pc.prix_ttc)

    def test_unique_par_prestation_et_canal(self):
        PrixCanal.objects.create(prestation=self.p, canal=self.c, prix_ttc=Decimal('10'))
        self.assertRefuseEnBase(lambda: PrixCanal.objects.create(prestation=self.p, canal=self.c))
        self.assertIn('prix_canal_unique', [c.name for c in PrixCanal._meta.constraints])

    def test_suppression_des_relations(self):
        PrixCanal.objects.create(prestation=self.p, canal=self.c)
        self.c.delete()
        self.assertEqual(PrixCanal.objects.count(), 0)
        PrixCanal.objects.create(prestation=self.p, canal=f.canal(nom='Autre'))
        self.p.delete()
        self.assertEqual(PrixCanal.objects.count(), 0)


class CategoriePrestationModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        c = CategoriePrestation(owner_email=PRO, nom='Épilation')
        c.full_clean()
        c.save()

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(CategoriePrestation(owner_email=PRO), 'nom')

    def test_suppression_de_l_import_garde_la_categorie(self):
        imp = Import.objects.create(owner_email=PRO, objet='prestations', source='csv', cree_le=timezone.now())
        c = f.categorie(import_origine=imp)
        imp.delete()
        c.refresh_from_db()
        self.assertIsNone(c.import_origine)


class VariantePrestationModelTests(RefusMixin, TestCase):
    def setUp(self):
        self.p = f.prestation()

    def test_creation_valide(self):
        v = VariantePrestation(prestation=self.p, libelle='30 min', duree_minutes=30, prix_ttc=Decimal('30'))
        v.full_clean()
        v.save()
        self.assertTrue(v.active)

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(VariantePrestation(prestation=self.p, duree_minutes=30, prix_ttc=Decimal('1')),
                               'libelle')

    def test_suppression_des_relations(self):
        imp = Import.objects.create(owner_email=PRO, objet='prestations', source='csv', cree_le=timezone.now())
        v = f.variante(self.p, import_origine=imp)
        imp.delete()
        v.refresh_from_db()
        self.assertIsNone(v.import_origine)
        self.p.delete()
        self.assertEqual(VariantePrestation.objects.count(), 0)


class HistoriquePrixModelTests(RefusMixin, TestCase):
    def setUp(self):
        self.p = f.prestation()

    def test_creation_valide(self):
        h = HistoriquePrix(prestation=self.p, prix_ttc=Decimal('60'), taux_tva='20', date_effet=timezone.now(),
                           modifie_par=PRO)
        h.full_clean()
        h.save()

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(HistoriquePrix(prestation=self.p, prix_ttc=Decimal('1'), date_effet=timezone.now(),
                                              modifie_par=PRO), 'taux_tva')

    def test_suppression_des_relations(self):
        v = f.variante(self.p)
        h = HistoriquePrix.objects.create(prestation=self.p, variante=v, prix_ttc=Decimal('1'), taux_tva='20',
                                          date_effet=timezone.now(), modifie_par=PRO)
        v.delete()
        h.refresh_from_db()
        self.assertIsNone(h.variante)
        self.p.delete()
        self.assertEqual(HistoriquePrix.objects.count(), 0)


class TypeConnecteurModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        t = TypeConnecteur(slug='nouveau', nom='Nouveau', categorie='paiement')
        t.full_clean()
        t.save()
        self.assertEqual(t.statut, 'bientot')

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(TypeConnecteur(slug='x', categorie='paiement'), 'nom')

    def test_doublon_sur_slug_refuse(self):
        TypeConnecteur.objects.create(slug='double', nom='A', categorie='paiement')
        self.assertRefuseEnBase(lambda: TypeConnecteur.objects.create(slug='double', nom='B', categorie='agenda'))

    def test_suppression_du_guide_garde_le_connecteur(self):
        g = ArticleAide.objects.create(slug='g', titre='G', categorie='connecteur', mis_a_jour_le=timezone.now())
        t = TypeConnecteur.objects.create(slug='t', nom='T', categorie='paiement', guide=g)
        g.delete()
        t.refresh_from_db()
        self.assertIsNone(t.guide)


class ArticleAideModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        a = ArticleAide(slug='un-article', titre='Un article', categorie='faq', mis_a_jour_le=timezone.now())
        a.full_clean()
        a.save()
        self.assertEqual(a.version, 1)
        self.assertFalse(a.publie)

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(ArticleAide(slug='x', categorie='faq', mis_a_jour_le=timezone.now()), 'titre')

    def test_doublon_sur_slug_refuse(self):
        ArticleAide.objects.create(slug='double', titre='A', categorie='faq', mis_a_jour_le=timezone.now())
        self.assertRefuseEnBase(lambda: ArticleAide.objects.create(slug='double', titre='B', categorie='faq',
                                                                   mis_a_jour_le=timezone.now()))

    def test_suppression_du_connecteur_garde_l_article(self):
        t = TypeConnecteur.objects.create(slug='t', nom='T', categorie='paiement')
        a = ArticleAide.objects.create(slug='a', titre='A', categorie='connecteur', mis_a_jour_le=timezone.now(),
                                       connecteur=t)
        t.delete()
        a.refresh_from_db()
        self.assertIsNone(a.connecteur)
