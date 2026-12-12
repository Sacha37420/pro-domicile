"""Tests du lot 6 : imports et exports (storage et file de tâches simulés)."""
import io
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone

from api import storage_client, taches
from api.models import (Client, CorrespondanceMemorisee, FicheSante, Import, LigneRdv, Prestation, TacheFond,
                        VariantePrestation)
from api.services import crochets
from api.services import imports as svc

from . import fabrique as f
from .mixins import ProAccesMixin
from .outils import AUTRE, PRO, ApiTestCase, resultats
from .test_modeles_paiements import contrainte_existe
from .test_modeles_socle import RefusMixin

CSV_PRESTATIONS = 'Prestation;Durée;Tarif;TVA;Famille\nSoin visage;1h;55,00 €;20;Visage\nÉpilation jambes;45 min;30;20;Épilation\n'


class StorageSimule:
    """Remplace le client storage : les fichiers vivent dans un dictionnaire."""

    def setUp(self):
        super().setUp()
        self.fichiers = {}
        for nom, fn in (('deposer', self._deposer), ('lire', self._lire), ('supprimer', self._supprimer)):
            p = mock.patch.object(storage_client, nom, side_effect=fn)
            p.start()
            self.addCleanup(p.stop)

    def _deposer(self, owner, chemin, contenu, type_):
        self.fichiers[(owner, chemin)] = (contenu, type_)
        return chemin

    def _lire(self, owner, chemin):
        if (owner, chemin) not in self.fichiers:
            raise storage_client.StorageIndisponible(storage_client.MSG_INTROUVABLE)
        return self.fichiers[(owner, chemin)]

    def _supprimer(self, owner, chemin):
        self.fichiers.pop((owner, chemin), None)


def nouvel_import(owner=PRO, objet='prestations', source='copier_coller', contenu=CSV_PRESTATIONS, **kw):
    return Import.objects.create(owner_email=owner, objet=objet, source=source, contenu_colle=contenu,
                                 cree_le=timezone.now(), **kw)


def analyse(imp):
    imp.statut = 'analyse'
    imp.save()
    svc.analyser(imp)
    imp.refresh_from_db()
    return imp


# ── Modèles ──────────────────────────────────────────────────────────────────
class ImportModelTests(StorageSimule, RefusMixin, TestCase):
    def test_creation_valide(self):
        imp = nouvel_import()
        imp.full_clean()
        self.assertEqual((imp.statut, imp.correspondance, imp.apercu, imp.rapport), ('depose', {}, {}, {}))

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(Import(owner_email=PRO, source='csv', cree_le=timezone.now()), 'objet')
        self.assertChampRequis(Import(owner_email=PRO, objet='clients', cree_le=timezone.now()), 'source')

    def test_fichier_depose_et_lu_par_le_client_storage_simule(self):
        chemin = storage_client.deposer(PRO, 'imports/a.csv', CSV_PRESTATIONS.encode(), 'text/csv')
        imp = nouvel_import(source='csv', contenu='', fichier=chemin)
        entetes, lignes = svc.lire_source(imp)
        self.assertEqual(entetes[0], 'Prestation')
        self.assertEqual(len(lignes), 2)


class CorrespondanceMemoriseeModelTests(RefusMixin, TestCase):
    def test_creation_valide(self):
        c = CorrespondanceMemorisee.objects.create(owner_email=PRO, source='csv', objet='clients',
                                                   correspondance={'nom': 'Nom'})
        c.full_clean()

    def test_champ_requis_manquant_refuse(self):
        self.assertChampRequis(CorrespondanceMemorisee(owner_email=PRO, source='csv', correspondance={}), 'objet')

    def test_une_correspondance_par_source_et_objet(self):
        self.assertTrue(contrainte_existe('une_correspondance_par_source_et_objet'))
        CorrespondanceMemorisee.objects.create(owner_email=PRO, source='csv', objet='clients', correspondance={})
        self.assertRefuseEnBase(lambda: CorrespondanceMemorisee.objects.create(
            owner_email=PRO, source='csv', objet='clients', correspondance={}))
        CorrespondanceMemorisee.objects.create(owner_email=AUTRE, source='csv', objet='clients', correspondance={})


# ── Droits ───────────────────────────────────────────────────────────────────
class ImportAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/imports/'
    lisible_par_comptable = False

    def objet(self, owner=PRO):
        return nouvel_import(owner=owner)

    def donnees_creation(self):
        return {'objet': 'prestations', 'source': 'copier_coller', 'contenu_colle': CSV_PRESTATIONS}

    def donnees_modif(self):
        return {'contenu_colle': 'nom;prix_ttc\nMassage;60'}

    def test_un_autre_professionnel_ne_lance_pas_mon_analyse(self):
        imp = self.objet()
        self.assertEqual(self.autre().post(f'/api/imports/{imp.pk}/analyser/').status_code, 404)


class CorrespondanceMemoriseeAccessTests(ProAccesMixin, ApiTestCase):
    url = '/api/correspondances-memorisees/'
    lisible_par_comptable = False

    def objet(self, owner=PRO):
        return CorrespondanceMemorisee.objects.create(owner_email=owner, source='excel', objet='clients',
                                                      correspondance={'nom': 'Nom'})

    def donnees_creation(self):
        return {'source': 'csv', 'objet': 'prestations', 'correspondance': {'nom': 'Prestation'}}

    def donnees_modif(self):
        return {'correspondance': {'nom': 'Client'}}


# ── Cycle de vie ─────────────────────────────────────────────────────────────
class ImportStateTests(ApiTestCase):
    def analyser(self, imp, client=None):
        return (client or self.pro()).post(f'/api/imports/{imp.pk}/analyser/')

    def test_cree_a_l_etat_depose(self):
        r = self.pro().post('/api/imports/', {'objet': 'prestations', 'source': 'copier_coller',
                                              'contenu_colle': CSV_PRESTATIONS}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['statut'], 'depose')

    def test_depose_ou_a_valider_vers_analyse(self):
        for statut in ('depose', 'a_valider'):
            imp = nouvel_import(statut=statut)
            self.assertIn(self.analyser(imp, self.comptable()).status_code, (403, 404))
            r = self.analyser(imp)
            self.assertEqual(r.status_code, 202, r.data)
            imp.refresh_from_db()
            self.assertEqual(imp.statut, 'analyse')

    def test_analyse_vers_a_valider_par_la_tache(self):
        imp = nouvel_import()
        self.analyser(imp)
        taches.executer_en_attente()
        imp.refresh_from_db()
        self.assertEqual(imp.statut, 'a_valider')
        # Seul le propriétaire lance l'analyse (donc la transition) ; un autre n'a pas accès.
        autre = nouvel_import(owner=AUTRE)
        self.assertEqual(self.analyser(autre).status_code, 404)

    def test_a_valider_vers_analyse_par_la_correspondance(self):
        imp = analyse(nouvel_import())
        corps = {'correspondance': {'nom': 'Prestation', 'prix_ttc': 'Tarif'}, 'memoriser': False}
        self.assertIn(self.comptable().put(f'/api/imports/{imp.pk}/correspondance/', corps, format='json').status_code, (403, 404))
        r = self.pro().put(f'/api/imports/{imp.pk}/correspondance/', corps, format='json')
        self.assertEqual(r.status_code, 202, r.data)
        imp.refresh_from_db()
        self.assertEqual(imp.statut, 'analyse')

    def test_a_valider_vers_applique(self):
        imp = analyse(nouvel_import())
        self.assertIn(self.comptable().post(f'/api/imports/{imp.pk}/appliquer/', {}, format='json').status_code, (403, 404))
        r = self.pro().post(f'/api/imports/{imp.pk}/appliquer/', {}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        imp.refresh_from_db()
        self.assertEqual(imp.statut, 'applique')

    def test_vers_annule(self):
        a_valider = analyse(nouvel_import())
        applique = analyse(nouvel_import(contenu='nom;prix_ttc\nMassage;60'))
        svc.appliquer(applique, {})
        for imp in (nouvel_import(), a_valider, applique):
            self.assertIn(self.comptable().post(f'/api/imports/{imp.pk}/annuler/').status_code, (403, 404))
            r = self.pro().post(f'/api/imports/{imp.pk}/annuler/')
            self.assertEqual(r.status_code, 200, r.data)
            self.assertEqual(r.data['statut'], 'annule')

    def test_transition_non_declaree_refusee(self):
        imp = nouvel_import()
        r = self.pro().post(f'/api/imports/{imp.pk}/appliquer/', {}, format='json')
        self.assertEqual(r.status_code, 409)
        self.assertIn('à valider', r.data['detail'])
        r = self.pro().patch(f'/api/imports/{imp.pk}/', {'statut': 'applique'}, format='json')
        self.assertEqual(r.status_code, 400)
        applique = analyse(nouvel_import())
        svc.appliquer(applique, {})
        self.assertEqual(self.analyser(applique).status_code, 409)

    def test_annule_n_est_plus_modifiable(self):
        imp = nouvel_import(statut='annule')
        for appel in (lambda c: c.patch(f'/api/imports/{imp.pk}/', {'contenu_colle': 'x'}, format='json'),
                      lambda c: c.post(f'/api/imports/{imp.pk}/analyser/'),
                      lambda c: c.post(f'/api/imports/{imp.pk}/annuler/'),
                      lambda c: c.delete(f'/api/imports/{imp.pk}/')):
            r = appel(self.pro())
            self.assertEqual(r.status_code, 409)
        self.assertEqual(self.pro().get(f'/api/imports/{imp.pk}/').status_code, 200)


# ── API ──────────────────────────────────────────────────────────────────────
class ImportsApiTests(StorageSimule, ApiTestCase):
    def test_liste(self):
        nouvel_import()
        nouvel_import(objet='clients', contenu='nom\nMartin')
        r = self.verifier_route('GET', '/api/imports/', attendu=200)
        self.assertEqual(len(resultats(r)), 2)
        self.assertEqual(len(resultats(self.pro().get('/api/imports/?objet=clients'))), 1)

    def test_depot_d_un_fichier(self):
        self.verifier_route('POST', '/api/imports/', {'objet': 'prestations', 'source': 'copier_coller',
                                                      'contenu_colle': CSV_PRESTATIONS}, attendu=201)
        fichier = SimpleUploadedFile('prestations.csv', CSV_PRESTATIONS.encode(), content_type='text/csv')
        r = self.pro().post('/api/imports/', {'objet': 'prestations', 'source': 'csv', 'fichier': fichier},
                            format='multipart')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(r.data['fichier'].startswith('imports/'))
        self.assertIn((PRO, r.data['fichier']), self.fichiers)

    def test_depot_refuse(self):
        trop = SimpleUploadedFile('gros.csv', b'x' * (svc.TAILLE_MAX + 1), content_type='text/csv')
        r = self.pro().post('/api/imports/', {'objet': 'clients', 'source': 'csv', 'fichier': trop}, format='multipart')
        self.assertEqual(r.status_code, 400)
        exe = SimpleUploadedFile('virus.exe', b'MZ', content_type='application/x-msdownload')
        r = self.pro().post('/api/imports/', {'objet': 'clients', 'source': 'csv', 'fichier': exe}, format='multipart')
        self.assertEqual(r.status_code, 400)
        r = self.pro().post('/api/imports/', {'objet': 'clients', 'source': 'csv'}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_depot_storage_indisponible_refus_lisible(self):
        # Stockage injoignable : 409 au message fixe, pas une erreur 500 (rapport de sécurité du 2026-12-09).
        fichier = SimpleUploadedFile('prestations.csv', CSV_PRESTATIONS.encode(), content_type='text/csv')
        panne = storage_client.StorageIndisponible(storage_client.MSG_INDISPONIBLE)
        with mock.patch.object(storage_client, 'deposer', side_effect=panne):
            r = self.pro().post('/api/imports/', {'objet': 'prestations', 'source': 'csv', 'fichier': fichier},
                                format='multipart')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data['detail'], storage_client.MSG_INDISPONIBLE)
        self.assertFalse(Import.objects.exists())

    def test_lecture(self):
        imp = analyse(nouvel_import())
        r = self.verifier_route('GET', f'/api/imports/{imp.pk}/', attendu=200)
        self.assertEqual(r.data['resume']['creer'], 2)

    def test_analyser(self):
        imp = nouvel_import()
        r = self.verifier_route('POST', f'/api/imports/{imp.pk}/analyser/', attendu=202)
        self.assertTrue(TacheFond.objects.filter(pk=int(r.data['job']), nom='analyser_import').exists())

    def test_correspondance(self):
        imp = analyse(nouvel_import())
        r = self.verifier_route('PUT', f'/api/imports/{imp.pk}/correspondance/',
                                {'correspondance': {'nom': 'Prestation', 'prix_ttc': 'Tarif', 'duree_minutes': 'Durée'},
                                 'memoriser': True}, attendu=202)
        self.assertEqual(r.data['statut'], 'analyse')
        self.assertTrue(CorrespondanceMemorisee.objects.filter(owner_email=PRO, source='copier_coller').exists())
        imp2 = analyse(nouvel_import())
        r = self.pro().put(f'/api/imports/{imp2.pk}/correspondance/', {'correspondance': {'inconnu': 'X'}}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_apercu(self):
        imp = analyse(nouvel_import())
        r = self.verifier_route('GET', f'/api/imports/{imp.pk}/apercu/', attendu=200)
        self.assertEqual(r.data['resume'], {'total': 2, 'creer': 2, 'doublons': 0, 'erreurs': 0})
        self.assertEqual(r.data['lignes'][0]['valeurs']['duree_minutes'], '60')
        self.assertEqual(r.data['lignes'][0]['valeurs']['prix_ttc'], '55.00')

    def test_appliquer(self):
        imp = analyse(nouvel_import())
        r = self.verifier_route('POST', f'/api/imports/{imp.pk}/appliquer/', {'decisions': {}}, attendu=200)
        self.assertEqual(r.data['rapport']['resume']['crees'], 4)  # 2 prestations + 2 catégories
        p = Prestation.objects.get(owner_email=PRO, nom='Soin visage')
        self.assertEqual((p.duree_minutes, p.prix_ttc, p.categorie.nom, p.import_origine_id),
                         (60, Decimal('55.00'), 'Visage', imp.pk))

    def test_annuler(self):
        imp = analyse(nouvel_import())
        svc.appliquer(imp, {})
        self.verifier_route('POST', f'/api/imports/{imp.pk}/annuler/', attendu=200)
        self.assertFalse(Prestation.objects.filter(owner_email=PRO).exists())

    def test_gabarit(self):
        r = self.verifier_route('GET', '/api/imports/gabarit/clients/', attendu=200)
        self.assertEqual(r['Content-Type'], 'text/csv; charset=utf-8')
        self.assertIn('nom;prenom;telephone;email', r.content.decode('utf-8-sig'))
        self.assertEqual(self.pro().get('/api/imports/gabarit/voitures/').status_code, 404)

    def test_export(self):
        f.prestation(nom='Massage')
        r = self.verifier_route('GET', '/api/exports/prestations/', attendu=200)
        self.assertIn('Massage;;60;60.00;20;', r.content.decode('utf-8-sig'))
        self.assertIn(self.comptable().get('/api/exports/clients/').status_code, (403, 404))


# ── Règles ───────────────────────────────────────────────────────────────────
class ImportSansEcritureAvantAppliquerRuleTests(ApiTestCase):
    def test_seul_appliquer_ecrit(self):
        r = self.pro().post('/api/imports/', {'objet': 'prestations', 'source': 'copier_coller',
                                              'contenu_colle': CSV_PRESTATIONS}, format='json')
        imp = Import.objects.get(pk=r.data['id'])
        self.pro().post(f'/api/imports/{imp.pk}/analyser/')
        taches.executer_en_attente()
        self.pro().get(f'/api/imports/{imp.pk}/apercu/')
        self.pro().put(f'/api/imports/{imp.pk}/correspondance/',
                       {'correspondance': {'nom': 'Prestation', 'prix_ttc': 'Tarif'}}, format='json')
        taches.executer_en_attente()
        self.assertFalse(Prestation.objects.filter(owner_email=PRO).exists())
        self.pro().post(f'/api/imports/{imp.pk}/appliquer/', {}, format='json')
        self.assertEqual(Prestation.objects.filter(owner_email=PRO, import_origine=imp).count(), 2)

    def test_rapport_garde_l_etat_avant(self):
        p = f.prestation(nom='Soin visage', prix='40.00')
        imp = analyse(nouvel_import())
        ligne = next(x for x in imp.apercu['lignes'] if x['doublon'])
        rapport = svc.appliquer(imp, {str(ligne['ligne']): 'mettre_a_jour'})
        self.assertEqual(rapport['mis_a_jour'][0]['avant']['prix_ttc'], '40.00')
        p.refresh_from_db()
        self.assertEqual(p.prix_ttc, Decimal('55.00'))

    def test_appliquer_hors_etat_refuse(self):
        imp = nouvel_import()
        r = self.pro().post(f'/api/imports/{imp.pk}/appliquer/', {}, format='json')
        self.assertEqual(r.status_code, 409)
        self.assertFalse(Prestation.objects.exists())


class DetectionDesColonnesEtCorrespondanceMemoriseeRuleTests(TestCase):
    def test_detection_par_entetes_et_valeurs(self):
        entetes = ['Nom de famille', 'Prénom', 'Col3', 'Col4']
        lignes = [['Martin', 'Julie', 'julie@exemple.fr', '06 12 34 56 78']]
        corr = svc.detecter('clients', entetes, lignes)
        self.assertEqual(corr, {'nom': 'Nom de famille', 'prenom': 'Prénom', 'email': 'Col3', 'telephone': 'Col4'})
        corr = svc.detecter('prestations', ['Service', 'Durée', 'Tarif', 'TVA', 'Famille'], [])
        self.assertEqual(set(corr), {'nom', 'duree_minutes', 'prix_ttc', 'taux_tva', 'categorie'})

    def test_correspondance_memorisee_reprise(self):
        texte = 'A;B\nSoin;55\n'
        CorrespondanceMemorisee.objects.create(owner_email=PRO, source='copier_coller', objet='prestations',
                                               correspondance={'nom': 'A', 'prix_ttc': 'B'})
        imp = analyse(nouvel_import(contenu=texte))
        self.assertEqual(imp.apercu['origine_correspondance'], 'memorisee')
        self.assertEqual(imp.apercu['resume']['creer'], 1)

    def test_colonne_obligatoire_non_reconnue_signalee(self):
        imp = analyse(nouvel_import(contenu='A;B\nSoin;55\n'))
        self.assertIn('nom', imp.apercu['colonnes_manquantes'])
        self.assertIn('Colonne obligatoire', imp.apercu['erreur'])
        with self.assertRaises(Exception):
            svc.appliquer(imp, {})


class DoublonsParNomNormaliseRuleTests(TestCase):
    def test_nom_normalise(self):
        f.prestation(nom='  SOIN   Visage ')
        imp = analyse(nouvel_import())
        doublon = imp.apercu['lignes'][0]
        self.assertIsNotNone(doublon['doublon'])
        self.assertEqual(doublon['action'], 'ignorer')  # défaut : ignorer
        rapport = svc.appliquer(imp, {})
        self.assertIn(doublon['ligne'], rapport['ignores'])
        self.assertEqual(Prestation.objects.filter(owner_email=PRO).count(), 2)

    def test_client_par_telephone_ou_email(self):
        f.client(nom='Durand', prenom='Léa', telephone='+33 6 11 22 33 44', email='lea@exemple.fr')
        texte = 'nom;prenom;telephone;email\nAutre;Nom;06 11 22 33 44;\nX;Y;;LEA@exemple.fr\nNeuf;Client;;\n'
        imp = analyse(nouvel_import(objet='clients', contenu=texte))
        self.assertEqual([bool(x['doublon']) for x in imp.apercu['lignes']], [True, True, False])

    def test_decision_creer_ou_refus_d_une_decision_inconnue(self):
        f.prestation(nom='Soin visage')
        imp = analyse(nouvel_import())
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            svc.appliquer(imp, {'2': 'detruire'})
        svc.appliquer(imp, {'2': 'creer'})
        self.assertEqual(Prestation.objects.filter(owner_email=PRO, nom='Soin visage').count(), 2)


class ErreursBloquantesParLigneRuleTests(TestCase):
    def test_lignes_en_erreur_ignorees_sans_bloquer_les_autres(self):
        texte = ('nom;duree_minutes;prix_ttc;taux_tva\nBon;30;20;20\n;30;20;20\nSans prix;30;;20\n'
                 'Négatif;30;-5;20\nDurée;abc;10;20\nTVA;30;10;7\n')
        imp = analyse(nouvel_import(contenu=texte))
        erreurs = [x['erreurs'] for x in imp.apercu['lignes']]
        self.assertEqual(erreurs[0], [])
        self.assertIn('nom vide', erreurs[1])
        self.assertIn('prix manquant', erreurs[2])
        self.assertIn('prix négatif', erreurs[3])
        self.assertTrue(any('durée' in e for e in erreurs[4]))
        self.assertTrue(any('hors de la liste' in e for e in erreurs[5]))
        rapport = svc.appliquer(imp, {})
        self.assertEqual(rapport['resume']['crees'], 1)
        self.assertEqual(rapport['resume']['erreurs'], 5)

    def test_valeurs_francaises_lues(self):
        self.assertEqual(svc.lire_duree('1h30'), 90)
        self.assertEqual(svc.lire_duree('01:15'), 75)
        self.assertEqual(svc.lire_prix('1 234,50 €'), Decimal('1234.50'))
        self.assertEqual(svc.lire_tva('5,5 %'), '5.5')
        self.assertEqual(svc.lire_tva('0,2'), '20')


class SourcesDImportParticulieresRuleTests(StorageSimule, TestCase):
    def test_modeles_metier(self):
        f.profil()
        imp = analyse(nouvel_import(source='modeles_metier', contenu=''))
        self.assertGreater(imp.apercu['resume']['total'], 0)
        self.assertNotIn('erreur', imp.apercu)

    def test_historique_agenda(self):
        maintenant = timezone.now()
        evts = [('Soin visage', 60, maintenant - timedelta(days=i)) for i in range(3)] + \
               [('Soin visage', 45, maintenant)] + [('Réunion', 30, maintenant)] * 2
        crochets.EVENEMENTS_AGENDA.append(lambda owner, depuis: evts)
        self.addCleanup(crochets.EVENEMENTS_AGENDA.pop)
        imp = analyse(nouvel_import(source='historique_agenda', contenu=''))
        self.assertEqual([(x['valeurs']['nom'], x['valeurs']['duree_minutes']) for x in imp.apercu['lignes']],
                         [('Soin visage', '60')])

    def test_historique_agenda_sans_agenda_relie(self):
        imp = analyse(nouvel_import(source='historique_agenda', contenu=''))
        self.assertIn('Aucun agenda relié', imp.apercu['erreur'])

    def test_vcard(self):
        vcf = ('BEGIN:VCARD\r\nVERSION:3.0\r\nN:Martin;Julie;;;\r\nFN:Julie Martin\r\nTEL;TYPE=CELL:06 12 34 56 78\r\n'
               'EMAIL:julie@exemple.fr\r\nADR;TYPE=HOME:;;1 rue de la Paix;Paris;;75002;France\r\nEND:VCARD\r\n')
        chemin = storage_client.deposer(PRO, 'imports/c.vcf', vcf.encode(), 'text/vcard')
        imp = analyse(nouvel_import(objet='clients', source='vcard', contenu='', fichier=chemin))
        svc.appliquer(imp, {})
        c = Client.objects.get(owner_email=PRO)
        self.assertEqual((c.nom, c.prenom, c.email, c.adresses.get().ville), ('Martin', 'Julie', 'julie@exemple.fr', 'Paris'))

    def test_export_plateforme_et_excel(self):
        import openpyxl
        classeur = openpyxl.Workbook()
        classeur.active.append(['Nom du service', 'Durée', 'Prix'])
        classeur.active.append(['Manucure', '45 min', 35])
        tampon = io.BytesIO()
        classeur.save(tampon)
        chemin = storage_client.deposer(PRO, 'imports/p.xlsx', tampon.getvalue(), svc.TYPES_ACCEPTES[1])
        imp = analyse(nouvel_import(source='export_plateforme', contenu='', fichier=chemin))
        self.assertEqual(imp.apercu['lignes'][0]['valeurs']['nom'], 'Manucure')
        self.assertEqual(imp.apercu['lignes'][0]['valeurs']['prix_ttc'], '35.00')

    def test_export_pro_domicile_reimporte(self):
        f.prestation(nom='Massage', prix='70.00')
        texte = svc.exporter(PRO, 'prestations')
        imp = analyse(nouvel_import(source='export_pro_domicile', contenu=texte.lstrip('﻿'), owner=AUTRE))
        svc.appliquer(imp, {})
        self.assertEqual(Prestation.objects.get(owner_email=AUTRE).prix_ttc, Decimal('70.00'))

    def test_articles_importables_avec_le_stock(self):
        imp = analyse(nouvel_import(objet='articles', contenu='nom;prix\nCrème;12'))
        self.assertFalse(imp.apercu.get('erreur'), imp.apercu)  # lot 9 : le module stock existe


class AnnulationDUnImportRuleTests(TestCase):
    def test_annulation_restaure(self):
        p = f.prestation(nom='Soin visage', prix='40.00')
        imp = analyse(nouvel_import())
        svc.appliquer(imp, {'2': 'mettre_a_jour'})
        svc.annuler(imp)
        p.refresh_from_db()
        self.assertEqual(p.prix_ttc, Decimal('40.00'))
        self.assertEqual(Prestation.objects.filter(owner_email=PRO).count(), 1)

    def test_refus_si_un_element_a_servi(self):
        imp = analyse(nouvel_import())
        svc.appliquer(imp, {})
        LigneRdv.objects.create(rendez_vous=f.rdv(), prestation=Prestation.objects.get(nom='Soin visage'),
                                prix_unitaire_ttc=Decimal('55'), taux_tva='20')
        from api.erreurs import Conflit
        with self.assertRaises(Conflit) as ctx:
            svc.annuler(imp)
        self.assertTrue(ctx.exception.details['elements_utilises'])
        self.assertEqual(Prestation.objects.filter(owner_email=PRO).count(), 2)


class GabaritEtExportAuFormatDeLImportRuleTests(TestCase):
    def test_gabarit_reimportable(self):
        for objet in ('prestations', 'clients'):
            imp = analyse(nouvel_import(objet=objet, contenu=svc.gabarit(objet).lstrip('﻿')))
            self.assertEqual(imp.apercu['resume']['erreurs'], 0, imp.apercu)
            self.assertEqual(imp.apercu['origine_correspondance'], 'detectee')
            self.assertEqual(set(imp.apercu['correspondance'].values()), set(svc.entetes_gabarit(objet)))

    def test_export_identique_et_sans_fiche_sante(self):
        p = f.prestation(nom='Massage', prix='70.00')
        VariantePrestation.objects.create(prestation=p, libelle='90 min', prix_ttc=Decimal('95'), duree_minutes=90)
        c = f.client(nom='Martin', notes='RAS')
        FicheSante.objects.create(client=c, allergies='Arachide', consentement_explicite=timezone.now())
        texte = svc.exporter(PRO, 'clients')
        self.assertNotIn('Arachide', texte)
        self.assertEqual(texte.lstrip('﻿').splitlines()[0], ';'.join(svc.entetes_gabarit('clients')))
        prest = svc.exporter(PRO, 'prestations')
        imp = analyse(nouvel_import(owner=AUTRE, contenu=prest.lstrip('﻿')))
        svc.appliquer(imp, {})
        q = Prestation.objects.get(owner_email=AUTRE)
        self.assertEqual(q.variantes.get().prix_ttc, Decimal('95.00'))


class AnalyserImportJobTests(TestCase):
    def test_la_tache_analyse_hors_de_la_requete(self):
        imp = nouvel_import(statut='analyse')
        t = taches.lancer('analyser_import', imp.pk, PRO)
        imp.refresh_from_db()
        self.assertEqual(imp.apercu, {})
        taches.executer_en_attente()
        t.refresh_from_db()
        imp.refresh_from_db()
        self.assertEqual((t.statut, imp.statut), ('reussie', 'a_valider'))
        self.assertEqual(imp.apercu['resume']['total'], 2)

    def test_un_echec_est_enregistre_et_visible(self):
        imp = nouvel_import(statut='analyse')
        t = taches.lancer('analyser_import', imp.pk, PRO)
        with mock.patch('api.services.imports.analyser', side_effect=RuntimeError('boom')):
            taches.executer_en_attente()
        t.refresh_from_db()
        self.assertEqual((t.statut, t.message), ('echouee', taches.MSG_ECHEC))

    def test_un_second_lancement_concurrent_est_refuse(self):
        imp = nouvel_import(statut='analyse')
        taches.lancer('analyser_import', imp.pk, PRO)
        with self.assertRaises(taches.TacheDejaEnCours):
            taches.lancer('analyser_import', imp.pk, PRO)
