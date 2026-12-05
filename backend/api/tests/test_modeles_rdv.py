"""Tests de modèle du lot 3 : RendezVous, LigneRdv, ReouvertureRdv."""
import re
from datetime import timedelta
from decimal import Decimal

from django.db.models import ProtectedError
from django.test import TestCase
from django.utils import timezone

from api.models import LigneRdv, RendezVous, ReouvertureRdv
from api.models.rdv import MOTIF_CODE

from . import fabrique as f
from .outils import AUTRE, PRO
from .test_modeles_socle import RefusMixin


class RendezVousModelTests(RefusMixin, TestCase):
    def setUp(self):
        self.client_ = f.client()
        self.debut = timezone.now() + timedelta(days=2)

    def nouveau(self, **kw):
        kw.setdefault('client', self.client_)
        kw.setdefault('debut', self.debut)
        kw.setdefault('fin', self.debut + timedelta(hours=1))
        return RendezVous(owner_email=kw.pop('owner_email', PRO), **kw)

    def test_creation_valide(self):
        r = self.nouveau()
        r.save()
        r.full_clean()
        self.assertEqual(r.statut, 'a_qualifier')
        self.assertEqual(r.source, 'app')
        self.assertEqual(r.avance_demandee, Decimal('0'))
        self.assertRegex(r.code_reference, MOTIF_CODE)

    def test_champ_requis_manquant_refuse(self):
        r = self.nouveau()
        r.debut = None
        with self.assertRaises(Exception):
            r.full_clean()
        self.assertChampRequis(RendezVous(owner_email=PRO, debut=self.debut, fin=self.debut + timedelta(hours=1),
                                          code_reference='ABCDEF'), 'client')

    def test_suppression_du_client_protegee(self):
        self.nouveau().save()
        with self.assertRaises(ProtectedError):
            self.client_.delete()

    def test_suppression_de_l_adresse_vide_le_lien(self):
        a = f.adresse(self.client_)
        r = self.nouveau(adresse=a)
        r.save()
        a.delete()
        r.refresh_from_db()
        self.assertIsNone(r.adresse)

    def test_suppression_du_canal_vide_le_lien(self):
        c = f.canal()
        r = self.nouveau(canal=c)
        r.save()
        c.delete()
        r.refresh_from_db()
        self.assertIsNone(r.canal)

    def test_unique_code_reference_par_professionnel(self):
        self.nouveau(code_reference='ABCDEF').save()
        self.assertRefuseEnBase(lambda: self.nouveau(code_reference='ABCDEF').save())
        # Le même code chez un autre professionnel passe.
        self.nouveau(owner_email=AUTRE, client=f.client(owner=AUTRE), code_reference='ABCDEF').save()
        self.assertIn('rdv_code_reference_unique', [c.name for c in RendezVous._meta.constraints])

    def test_unique_identifiant_externe_par_source(self):
        self.nouveau(source='google', identifiant_externe='evt-1').save()
        self.assertRefuseEnBase(lambda: self.nouveau(source='google', identifiant_externe='evt-1').save())
        self.nouveau(source='outlook', identifiant_externe='evt-1').save()
        # Sans identifiant externe, aucune contrainte.
        self.nouveau(source='google').save()
        self.nouveau(source='google').save()
        self.assertIn('rdv_identifiant_externe_unique_par_source', [c.name for c in RendezVous._meta.constraints])

    def test_check_fin_apres_debut(self):
        self.assertRefuseEnBase(lambda: self.nouveau(fin=self.debut).save())
        self.assertRefuseEnBase(lambda: self.nouveau(fin=self.debut - timedelta(minutes=5)).save())
        self.assertIn('rdv_fin_apres_debut', [c.name for c in RendezVous._meta.constraints])

    def test_check_avance_positive(self):
        self.assertRefuseEnBase(lambda: self.nouveau(avance_demandee=Decimal('-1')).save())
        self.assertIn('rdv_avance_positive', [c.name for c in RendezVous._meta.constraints])

    def test_code_au_bon_alphabet(self):
        codes = set()
        for _ in range(30):
            r = self.nouveau()
            r.save()
            codes.add(r.code_reference)
            self.assertFalse(re.search('[O0I1]', r.code_reference))
        self.assertEqual(len(codes), 30)


class LigneRdvModelTests(RefusMixin, TestCase):
    def setUp(self):
        self.rdv = f.rdv()
        self.p = f.prestation()

    def nouvelle(self, **kw):
        kw.setdefault('rendez_vous', self.rdv)
        kw.setdefault('prestation', self.p)
        kw.setdefault('prix_unitaire_ttc', Decimal('60'))
        kw.setdefault('taux_tva', '20')
        return LigneRdv(**kw)

    def test_creation_valide(self):
        ligne = self.nouvelle()
        ligne.full_clean()
        ligne.save()
        self.assertEqual(ligne.quantite, 1)
        self.assertEqual(ligne.remise, Decimal('0'))
        self.assertEqual(ligne.montant_ttc(), Decimal('60'))

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(self.nouvelle(prix_unitaire_ttc=None), 'prix_unitaire_ttc')
        self.assertChampRequis(self.nouvelle(taux_tva=''), 'taux_tva')

    def test_suppression_du_rdv_supprime_les_lignes(self):
        ligne = self.nouvelle()
        ligne.save()
        self.rdv.delete()
        self.assertFalse(LigneRdv.objects.filter(pk=ligne.pk).exists())

    def test_suppression_de_la_prestation_protegee(self):
        self.nouvelle().save()
        with self.assertRaises(ProtectedError):
            self.p.delete()

    def test_suppression_de_la_variante_vide_le_lien(self):
        v = f.variante(self.p)
        ligne = self.nouvelle(variante=v)
        ligne.save()
        v.delete()
        ligne.refresh_from_db()
        self.assertIsNone(ligne.variante)

    def test_check_quantite_positive(self):
        self.assertRefuseEnBase(lambda: self.nouvelle(quantite=0).save())
        self.assertIn('ligne_quantite_positive', [c.name for c in LigneRdv._meta.constraints])

    def test_check_remise_positive(self):
        self.assertRefuseEnBase(lambda: self.nouvelle(remise=Decimal('-1')).save())
        self.assertIn('ligne_remise_positive', [c.name for c in LigneRdv._meta.constraints])


class ReouvertureRdvModelTests(RefusMixin, TestCase):
    def setUp(self):
        self.rdv = f.rdv(statut='effectue')

    def nouvelle(self, **kw):
        kw.setdefault('rendez_vous', self.rdv)
        kw.setdefault('motif', 'Oubli d’une prestation')
        kw.setdefault('rouvert_le', timezone.now())
        kw.setdefault('rouvert_par', PRO)
        kw.setdefault('etat_avant_reouverture', {'statut': 'cloture', 'lignes': []})
        return ReouvertureRdv(**kw)

    def test_creation_valide(self):
        r = self.nouvelle()
        r.full_clean()
        r.save()
        self.assertEqual(self.rdv.reouvertures.count(), 1)

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(self.nouvelle(motif=''), 'motif')
        self.assertChampRequis(self.nouvelle(rouvert_par=''), 'rouvert_par')
        self.assertChampRequis(self.nouvelle(etat_avant_reouverture=None), 'etat_avant_reouverture')

    def test_suppression_du_rdv_supprime_les_traces(self):
        r = self.nouvelle()
        r.save()
        self.rdv.delete()
        self.assertFalse(ReouvertureRdv.objects.filter(pk=r.pk).exists())
