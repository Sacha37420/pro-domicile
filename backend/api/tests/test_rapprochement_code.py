"""Tests du lot 15 : ordre de rapprochement complet, code de référence tolérant, diagnostic des sources."""
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from api.models import Affectation, RendezVous
from api.services import paiements as svc

from . import fabrique as f
from .outils import AUTRE, PRO

D = Decimal


def rdv_code(code, owner=PRO, debut=None, **kw):
    r = f.rdv(owner=owner, debut=debut or timezone.now() + timedelta(days=3), **kw)
    f.ligne(r)  # 60 € TTC
    RendezVous.objects.filter(pk=r.pk).update(code_reference=code)
    r.refresh_from_db()
    return r


def en_cours():
    """RDV qui a lieu maintenant (le score d'un solde de 60 € le désigne seul)."""
    return rdv_code('QRSTUV', debut=timezone.now() - timedelta(minutes=30))


def methode(p):
    a = Affectation.objects.filter(paiement=p, validee=True).first()
    return (a.methode, a.rendez_vous_id, a.raison) if a else (None, None, None)


class OrdreDeRapprochementRuleTests(TestCase):
    def test_1_identifiant_du_rdv_dans_les_metadonnees(self):
        a, b = rdv_code('ABCDEF'), rdv_code('GHJKLM')
        p = f.paiement(libelle='Réf GHJKLM', metadonnees_brutes={'rendez_vous_id': str(a.pk)})
        svc.rapprocher(p)
        m, rdv, raison = methode(p)
        self.assertEqual((m, rdv), ('lien_direct', a.pk))  # devant le code trouvé dans le libellé
        self.assertIn('métadonnées', raison)

    def test_2_saisi_depuis_le_rdv(self):
        a, b = rdv_code('ABCDEF'), rdv_code('GHJKLM')
        p = f.paiement(libelle='GHJKLM', metadonnees_brutes={'saisi_depuis_rdv': a.pk})
        svc.rapprocher(p)
        self.assertEqual(methode(p)[:2], ('saisie_depuis_rdv', a.pk))

    def test_3_code_de_reference_avant_le_score(self):
        en_cours()
        b = rdv_code('GHJKLM')
        p = f.paiement(montant='60.00', libelle='Paiement réf. ghj-klm')
        svc.rapprocher(p)
        m, rdv, raison = methode(p)
        self.assertEqual((m, rdv), ('code_reference', b.pk))
        self.assertIn('GHJKLM', raison)

    def test_4_score_en_dernier(self):
        a = en_cours()
        p = f.paiement(montant='60.00', libelle='Carte bancaire')
        svc.rapprocher(p)
        self.assertEqual(methode(p)[:2], ('score_auto', a.pk))

    def test_identifiant_d_un_autre_professionnel_ignore(self):
        autre = rdv_code('WXYZAB', owner=AUTRE)
        a = en_cours()
        p = f.paiement(montant='60.00', metadonnees_brutes={'rendez_vous_id': str(autre.pk)})
        svc.rapprocher(p)
        self.assertEqual(methode(p)[:2], ('score_auto', a.pk))  # jamais le RDV d'un autre
        self.assertFalse(Affectation.objects.filter(rendez_vous=autre).exists())

    def test_deux_codes_dans_le_libelle_ne_tranchent_pas(self):
        rdv_code('ABCDEF')
        rdv_code('GHJKLM')
        p = f.paiement(montant='15.00', libelle='ABCDEF et GHJKLM')
        r = svc.rapprocher(p)
        self.assertIsNone(methode(p)[0])
        self.assertIsNone(r['methode'])


class CodeDeReferenceTolerantRuleTests(TestCase):
    def test_espaces_tirets_et_casse_ignores(self):
        r = rdv_code('ABC234')
        for libelle, meta in [('abc234', {}), ('Réf : abc-234', {}), ('A B C 2 3 4', {}), ('', {'description': 'rdv ABC_234'}),
                              ('Virement', {'note': 'Merci ! a.b.c.2.3.4'})]:
            p = f.paiement(montant='5.00', libelle=libelle, metadonnees_brutes=meta)
            self.assertEqual([x.pk for x in svc.rdv_par_code(p)], [r.pk], (libelle, meta))

    def test_code_absent_ou_different_non_reconnu(self):
        rdv_code('ABC234')
        for libelle in ('ABD234', 'ABC23', 'Paiement du jour'):
            p = f.paiement(montant='5.00', libelle=libelle)
            self.assertEqual(svc.rdv_par_code(p), [], libelle)

    def test_code_d_un_autre_professionnel_non_reconnu(self):
        rdv_code('ABC234', owner=AUTRE)
        p = f.paiement(montant='5.00', libelle='ABC234')
        self.assertEqual(svc.rdv_par_code(p), [])

    def test_ecran_de_cloture_montre_le_code_a_copier(self):
        r = rdv_code('ABC234')
        from api.services.rdv import preparer_cloture
        self.assertEqual(preparer_cloture(r)['code_reference'], 'ABC234')
