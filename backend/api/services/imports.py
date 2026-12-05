"""Imports et exports de prestations, clients (et articles quand le stock existe).

Dépôt, analyse, correspondance et aperçu n'écrivent aucune donnée métier : seul `appliquer` écrit,
en une transaction. Chaque élément créé garde `import_origine` ; le rapport garde l'état avant de
chaque élément mis à jour, pour l'annulation."""
import csv
import io
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from .. import storage_client
from ..erreurs import Conflit
from ..models import (AdresseClient, CategoriePrestation, Client, CorrespondanceMemorisee, Import,
                      ModelePrestation, Prestation, ProfilPro, VariantePrestation)
from ..models.base import TAUX_TVA_VALEURS
from . import crochets

TAILLE_MAX = 10 * 1024 * 1024
TYPES_ACCEPTES = ('text/csv', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                  'application/vnd.ms-excel', 'text/vcard', 'text/plain')
PAR_PAGE = 100
DECISIONS = ('creer', 'mettre_a_jour', 'ignorer')


class ErreurLecture(Exception):
    """Fichier illisible : message fixe et lisible, gardé dans l'aperçu."""


# ── Colonnes par objet : champ canonique → en-tête du gabarit, synonymes reconnus ────────────
@dataclass
class Colonne:
    champ: str
    entete: str
    synonymes: tuple = ()
    requis: bool = False


COLONNES: dict[str, list[Colonne]] = {
    'prestations': [
        Colonne('nom', 'nom', ('prestation', 'service', 'soin', 'intitule', 'libelle', 'designation', 'nom du service',
                               'nom de la prestation', 'titre'), True),
        Colonne('variante', 'variante', ('option', 'declinaison', 'formule')),
        Colonne('duree_minutes', 'duree_minutes', ('duree', 'duree (min)', 'duree min', 'minutes', 'temps', 'duration')),
        Colonne('prix_ttc', 'prix_ttc', ('prix', 'tarif', 'montant', 'prix ttc', 'price', 'cout')),
        Colonne('taux_tva', 'taux_tva', ('tva', 'taux de tva', 'vat')),
        Colonne('categorie', 'categorie', ('famille', 'rubrique', 'type', 'category')),
    ],
    'clients': [
        Colonne('nom', 'nom', ('nom de famille', 'last name', 'lastname', 'name', 'client', 'cliente'), True),
        Colonne('prenom', 'prenom', ('first name', 'firstname', 'prenom usuel')),
        Colonne('telephone', 'telephone', ('tel', 'portable', 'mobile', 'phone', 'numero', 'telephone mobile')),
        Colonne('email', 'email', ('mail', 'e-mail', 'courriel', 'adresse email', 'adresse e-mail')),
        Colonne('adresse', 'adresse', ('rue', 'address', 'adresse postale', 'voie')),
        Colonne('code_postal', 'code_postal', ('cp', 'code postal', 'zip', 'postal code')),
        Colonne('ville', 'ville', ('commune', 'city', 'localite')),
        Colonne('notes', 'notes', ('note', 'commentaire', 'remarques', 'observations')),
    ],
    'articles': [
        Colonne('nom', 'nom', ('article', 'produit', 'designation', 'libelle'), True),
        Colonne('reference', 'reference', ('ref', 'code', 'sku', 'ean')),
        Colonne('unite', 'unite', ('conditionnement', 'unit', 'u')),
        Colonne('prix', 'prix_achat_ttc', ('prix', 'prix achat', 'cout', 'prix unitaire', 'prix d achat')),
        Colonne('taux_tva', 'taux_tva', ('tva', 'taux de tva')),
    ],
}


def entetes_gabarit(objet: str) -> list[str]:
    return [c.entete for c in COLONNES[objet]]


# ── Normalisation et valeurs ─────────────────────────────────────────────────
def normaliser(texte) -> str:
    """Casse, accents et espaces ignorés (règle « Doublons par nom normalisé »)."""
    t = unicodedata.normalize('NFKD', str(texte or '')).encode('ascii', 'ignore').decode()
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9@.+ ]', ' ', t.lower())).strip()


def telephone_normalise(t: str) -> str:
    chiffres = re.sub(r'\D', '', t or '')
    if chiffres.startswith('33') and len(chiffres) == 11:
        chiffres = '0' + chiffres[2:]
    return chiffres


def lire_prix(v) -> Decimal | None:
    s = str(v or '').replace('€', '').replace(' ', '').replace(' ', '').replace(',', '.').strip()
    if not s:
        return None
    try:
        return Decimal(s).quantize(Decimal('0.01'))
    except InvalidOperation:
        raise ValueError(f'prix illisible « {v} »')


def lire_duree(v) -> int | None:
    s = normaliser(str(v or '').replace(':', 'h')).replace(' ', '')
    if not s:
        return None
    m = re.fullmatch(r'(\d+)h(\d{1,2})?(min)?', s) or re.fullmatch(r'(\d+):(\d{2})(:00)?', s)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2) or 0)
    m = re.fullmatch(r'(\d+)(min|mn|m|minutes)?', s)
    if m:
        return int(m.group(1))
    try:
        return int(Decimal(s.replace(',', '.')))
    except InvalidOperation:
        raise ValueError(f'durée illisible « {v} »')


def lire_tva(v) -> str | None:
    s = str(v or '').replace('%', '').replace(',', '.').strip()
    if not s:
        return None
    try:
        d = Decimal(s)
    except InvalidOperation:
        raise ValueError(f'TVA illisible « {v} »')
    if d < 1 and d != 0:
        d = d * 100  # 0,2 → 20
    code = format(d.normalize(), 'f')
    if code not in TAUX_TVA_VALEURS:
        raise ValueError(f'TVA {v} hors de la liste 20 / 10 / 5,5 / 0')
    return code


# ── Lecture des sources ──────────────────────────────────────────────────────
def _decoder(octets: bytes) -> str:
    for enc in ('utf-8-sig', 'cp1252'):
        try:
            return octets.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ErreurLecture('Encodage du fichier non reconnu : enregistrez-le en UTF-8.')


def lire_texte_tabulaire(texte: str) -> tuple[list[str], list[list[str]]]:
    texte = texte.strip('﻿')
    if not texte.strip():
        raise ErreurLecture('Le contenu est vide.')
    premiere = texte.splitlines()[0]
    sep = max(('\t', ';', ','), key=lambda c: premiere.count(c))
    if premiere.count(sep) == 0:
        sep = ';'
    rangs = [r for r in csv.reader(io.StringIO(texte), delimiter=sep) if any(c.strip() for c in r)]
    if not rangs:
        raise ErreurLecture('Le contenu est vide.')
    return [c.strip() for c in rangs[0]], [[c.strip() for c in r] for r in rangs[1:]]


def lire_excel(octets: bytes) -> tuple[list[str], list[list[str]]]:
    try:
        import openpyxl
        classeur = openpyxl.load_workbook(io.BytesIO(octets), read_only=True, data_only=True)
    except Exception:
        raise ErreurLecture('Fichier Excel illisible : enregistrez-le au format .xlsx (ou en CSV).')
    feuille = classeur.worksheets[0]
    rangs = []
    for r in feuille.iter_rows(values_only=True):
        valeurs = ['' if v is None else (format(v, 'f') if isinstance(v, Decimal) else str(v)).strip() for v in r]
        if any(valeurs):
            rangs.append(valeurs)
    if not rangs:
        raise ErreurLecture('La première feuille du classeur est vide.')
    return rangs[0], rangs[1:]


def lire_vcard(texte: str) -> tuple[list[str], list[list[str]]]:
    """Contacts vCard (2.1 à 4.0) → colonnes clients (lignes repliées dépliées)."""
    texte = re.sub(r'\r?\n[ \t]', '', texte)
    entetes = ['nom', 'prenom', 'telephone', 'email', 'adresse', 'code_postal', 'ville', 'notes']
    lignes, courant = [], None
    for ligne in texte.splitlines():
        cle, _, valeur = ligne.partition(':')
        nom = cle.split(';')[0].upper()
        if nom == 'BEGIN':
            courant = dict.fromkeys(entetes, '')
        elif nom == 'END' and courant is not None:
            if courant['nom'] or courant['prenom']:
                lignes.append([courant[e] for e in entetes])
            courant = None
        elif courant is None:
            continue
        elif nom == 'N':
            parts = (valeur.split(';') + ['', ''])[:2]
            courant['nom'], courant['prenom'] = parts[0].strip(), parts[1].strip()
        elif nom == 'FN' and not courant['nom']:
            mots = valeur.strip().split(' ', 1)
            courant['prenom'], courant['nom'] = (mots[0], mots[1]) if len(mots) == 2 else ('', mots[0])
        elif nom == 'TEL' and not courant['telephone']:
            courant['telephone'] = valeur.replace('tel:', '').strip()
        elif nom == 'EMAIL' and not courant['email']:
            courant['email'] = valeur.strip()
        elif nom == 'ADR' and not courant['adresse']:
            p = (valeur.split(';') + [''] * 7)[:7]
            courant['adresse'], courant['ville'], courant['code_postal'] = p[2].strip(), p[3].strip(), p[5].strip()
        elif nom == 'NOTE':
            courant['notes'] = valeur.replace('\\n', ' ').strip()
    if not lignes:
        raise ErreurLecture('Aucun contact trouvé dans la vCard.')
    return entetes, lignes


def lire_modeles_metier(imp: Import) -> tuple[list[str], list[list[str]]]:
    profil = ProfilPro.objects.filter(owner_email=imp.owner_email).first()
    if profil is None:
        raise ErreurLecture('Choisissez d’abord votre métier (assistant de démarrage).')
    metiers = [profil.metier_principal_id, *profil.metiers_secondaires.values_list('pk', flat=True)]
    lignes = []
    for m in ModelePrestation.objects.filter(metier_id__in=[x for x in metiers if x]).select_related('metier'):
        prix = m.prix_indicatif_min or m.prix_indicatif_max or ''
        lignes.append([m.nom, '', str(m.duree_minutes or ''), str(prix), m.taux_tva, m.metier.nom])
    if not lignes:
        raise ErreurLecture('Aucune prestation modèle pour vos métiers.')
    return entetes_gabarit('prestations'), lignes


def lire_historique_agenda(imp: Import) -> tuple[list[str], list[list[str]]]:
    """Titres d'événements revenus au moins 3 fois sur 12 mois, avec leur durée la plus fréquente."""
    depuis = timezone.now() - timedelta(days=365)
    sources = [r for r in (fn(imp.owner_email, depuis) for fn in crochets.EVENEMENTS_AGENDA) if r is not None]
    evenements = [e for r in sources for e in r]
    if not sources:  # un point d'extension rend None quand aucun agenda n'est relié
        raise ErreurLecture('Aucun agenda relié : reliez votre agenda (Réglages › Connexions) puis relancez l’analyse.')
    par_titre: dict[str, list] = {}
    libelles: dict[str, str] = {}
    for titre, duree, _debut in evenements:
        cle = normaliser(titre)
        if cle:
            par_titre.setdefault(cle, []).append(duree)
            libelles.setdefault(cle, titre.strip())
    lignes = [[libelles[c], '', str(Counter(d).most_common(1)[0][0]), '', '', '']
              for c, d in sorted(par_titre.items(), key=lambda x: -len(x[1])) if len(d) >= 3]
    if not lignes:
        raise ErreurLecture('Aucun titre d’événement ne revient au moins 3 fois sur les 12 derniers mois.')
    return entetes_gabarit('prestations'), lignes


def lire_source(imp: Import) -> tuple[list[str], list[list[str]]]:
    if imp.source == 'modeles_metier':
        return lire_modeles_metier(imp)
    if imp.source == 'historique_agenda':
        return lire_historique_agenda(imp)
    if imp.fichier:
        octets, type_ = storage_client.lire(imp.owner_email, imp.fichier)
        if imp.source == 'excel' or imp.fichier.lower().endswith(('.xlsx', '.xlsm')):
            return lire_excel(octets)
        if imp.fichier.lower().endswith('.xls'):
            raise ErreurLecture('L’ancien format .xls n’est pas lu : enregistrez le fichier en .xlsx ou en CSV.')
        texte = _decoder(octets)
    else:
        texte = imp.contenu_colle
    if imp.source == 'vcard' or texte.lstrip().upper().startswith('BEGIN:VCARD'):
        return lire_vcard(texte)
    return lire_texte_tabulaire(texte)


# ── Détection des colonnes ───────────────────────────────────────────────────
def detecter(objet: str, entetes: list[str], lignes: list[list[str]]) -> dict[str, str]:
    """Champ → en-tête, d'après les en-têtes puis les valeurs (email, téléphone, prix, durée)."""
    corr: dict[str, str] = {}
    pris: set[str] = set()
    norm = {e: normaliser(e).replace('_', ' ') for e in entetes}
    for col in COLONNES[objet]:
        candidats = {normaliser(col.champ).replace('_', ' '), normaliser(col.entete).replace('_', ' '),
                     *(normaliser(s) for s in col.synonymes)}
        for e in entetes:
            if e not in pris and norm[e] in candidats:
                corr[col.champ] = e
                pris.add(e)
                break
    # D'après les valeurs, pour les colonnes encore libres.
    echantillon = lignes[:30]
    for i, e in enumerate(entetes):
        if e in pris:
            continue
        valeurs = [r[i] for r in echantillon if i < len(r) and r[i]]
        if not valeurs:
            continue
        def tous(motif):
            return all(re.search(motif, v) for v in valeurs)
        if objet == 'clients':
            if 'email' not in corr and tous(r'^[^@\s]+@[^@\s]+\.[a-z]{2,}$'):
                corr['email'], _ = e, pris.add(e)
            elif 'telephone' not in corr and tous(r'^\+?[\d .()-]{9,}$'):
                corr['telephone'], _ = e, pris.add(e)
        elif objet == 'prestations':
            if 'prix_ttc' not in corr and tous(r'^\d+([.,]\d{1,2})?\s*€$'):
                corr['prix_ttc'], _ = e, pris.add(e)
            elif 'duree_minutes' not in corr and tous(r'^\d+\s*(min|mn)$|^\d+h\d*$'):
                corr['duree_minutes'], _ = e, pris.add(e)
    return corr


def correspondance_de(imp: Import, entetes: list[str], lignes) -> tuple[dict, str]:
    """Correspondance utilisée : celle de l'import, sinon la mémorisée (si ses en-têtes existent), sinon détectée."""
    if imp.correspondance:
        return {k: v for k, v in imp.correspondance.items() if v in entetes}, 'import'
    memo = CorrespondanceMemorisee.objects.filter(owner_email=imp.owner_email, source=imp.source,
                                                  objet=imp.objet).first()
    if memo and memo.correspondance and all(v in entetes for v in memo.correspondance.values()):
        return dict(memo.correspondance), 'memorisee'
    return detecter(imp.objet, entetes, lignes), 'detectee'


# ── Objets importables : lecture d'une ligne, doublons, création, mise à jour ────────────────
class Gestion:
    """Comportement d'import d'un objet. Le lot stock inscrit `articles` dans GESTIONS."""

    objet = ''

    def valider(self, v: dict) -> tuple[dict, list[str]]:
        raise NotImplementedError

    def doublons(self, owner: str) -> dict:
        raise NotImplementedError

    def doublon(self, index: dict, v: dict):
        raise NotImplementedError

    def creer(self, owner: str, imp: Import, v: dict, rapport: dict):
        raise NotImplementedError

    def mettre_a_jour(self, obj, v: dict, rapport: dict):
        raise NotImplementedError


class GestionPrestations(Gestion):
    objet = 'prestations'

    def valider(self, v):
        erreurs, d = [], {}
        d['nom'] = v.get('nom', '').strip()[:120]
        if not d['nom']:
            erreurs.append('nom vide')
        d['variante'] = v.get('variante', '').strip()[:60]
        d['categorie'] = v.get('categorie', '').strip()[:80]
        try:
            d['prix_ttc'] = lire_prix(v.get('prix_ttc'))
            if d['prix_ttc'] is None:
                erreurs.append('prix manquant')
            elif d['prix_ttc'] < 0:
                erreurs.append('prix négatif')
        except ValueError as exc:
            erreurs.append(str(exc))
        try:
            d['duree_minutes'] = lire_duree(v.get('duree_minutes')) or 30  # DECISIONS.md, D8
            if d['duree_minutes'] <= 0 or d['duree_minutes'] > 24 * 60:
                erreurs.append('durée invalide')
        except ValueError as exc:
            erreurs.append(str(exc))
        try:
            d['taux_tva'] = lire_tva(v.get('taux_tva')) or '20'
        except ValueError as exc:
            erreurs.append(str(exc))
        return d, erreurs

    def doublons(self, owner):
        index = {}
        for p in Prestation.objects.filter(owner_email=owner).prefetch_related('variantes'):
            index[('p', normaliser(p.nom))] = p
            for va in p.variantes.all():
                index[('v', normaliser(p.nom), normaliser(va.libelle))] = va
        return index

    def doublon(self, index, d):
        if d.get('variante'):
            return index.get(('v', normaliser(d['nom']), normaliser(d['variante'])))
        return index.get(('p', normaliser(d['nom'])))

    def _categorie(self, owner, imp, nom, rapport):
        if not nom:
            return None
        for c in CategoriePrestation.objects.filter(owner_email=owner):
            if normaliser(c.nom) == normaliser(nom):
                return c
        c = CategoriePrestation.objects.create(owner_email=owner, nom=nom, import_origine=imp)
        rapport['crees'].setdefault('categorie', []).append(c.pk)
        return c

    def creer(self, owner, imp, d, rapport):
        cat = self._categorie(owner, imp, d['categorie'], rapport)
        parent = None
        if d['variante']:
            parent = next((p for p in Prestation.objects.filter(owner_email=owner) if normaliser(p.nom) == normaliser(d['nom'])),
                          None)
        if d['variante'] and parent is None:
            parent = Prestation.objects.create(owner_email=owner, nom=d['nom'], duree_minutes=d['duree_minutes'],
                                               prix_ttc=d['prix_ttc'], taux_tva=d['taux_tva'], categorie=cat,
                                               import_origine=imp)
            rapport['crees'].setdefault('prestation', []).append(parent.pk)
        if d['variante']:
            va = VariantePrestation.objects.create(prestation=parent, libelle=d['variante'], prix_ttc=d['prix_ttc'],
                                                   duree_minutes=d['duree_minutes'], import_origine=imp)
            rapport['crees'].setdefault('variante', []).append(va.pk)
            return va
        p = Prestation.objects.create(owner_email=owner, nom=d['nom'], duree_minutes=d['duree_minutes'],
                                      prix_ttc=d['prix_ttc'], taux_tva=d['taux_tva'], categorie=cat, import_origine=imp)
        rapport['crees'].setdefault('prestation', []).append(p.pk)
        return p

    def mettre_a_jour(self, obj, d, rapport):
        if isinstance(obj, VariantePrestation):
            avant = {'prix_ttc': str(obj.prix_ttc), 'duree_minutes': obj.duree_minutes}
            rapport['mis_a_jour'].append({'modele': 'variante', 'id': obj.pk, 'avant': avant})
            obj.prix_ttc, obj.duree_minutes = d['prix_ttc'], d['duree_minutes']
            obj.save(update_fields=['prix_ttc', 'duree_minutes'])
            return obj
        avant = {'prix_ttc': str(obj.prix_ttc), 'duree_minutes': obj.duree_minutes, 'taux_tva': obj.taux_tva}
        rapport['mis_a_jour'].append({'modele': 'prestation', 'id': obj.pk, 'avant': avant})
        obj.prix_ttc, obj.duree_minutes, obj.taux_tva = d['prix_ttc'], d['duree_minutes'], d['taux_tva']
        obj.save(update_fields=['prix_ttc', 'duree_minutes', 'taux_tva'])
        return obj


class GestionClients(Gestion):
    objet = 'clients'
    CHAMPS = ('nom', 'prenom', 'telephone', 'email', 'notes')

    def valider(self, v):
        erreurs = []
        d = {k: v.get(k, '').strip() for k in ('nom', 'prenom', 'telephone', 'email', 'adresse', 'code_postal',
                                                 'ville', 'notes')}
        d['nom'], d['prenom'] = d['nom'][:120], d['prenom'][:120]
        d['telephone'] = d['telephone'][:30]
        if not d['nom'] and not d['prenom']:
            erreurs.append('nom vide')
        elif not d['nom']:
            d['nom'], d['prenom'] = d['prenom'], ''
        if d['email'] and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[A-Za-z]{2,}', d['email']):
            erreurs.append(f'email invalide « {d["email"]} »')
        return d, erreurs

    def doublons(self, owner):
        index = {}
        for c in Client.objects.filter(owner_email=owner):
            index[('n', normaliser(f'{c.nom} {c.prenom}'))] = c
            if c.telephone:
                index[('t', telephone_normalise(c.telephone))] = c
            if c.email:
                index[('e', c.email.lower())] = c
        return index

    def doublon(self, index, d):
        return (index.get(('n', normaliser(f"{d['nom']} {d['prenom']}")))
                or (d['telephone'] and index.get(('t', telephone_normalise(d['telephone']))))
                or (d['email'] and index.get(('e', d['email'].lower()))) or None)

    def _adresse(self, c, d):
        if d['adresse']:
            AdresseClient.objects.create(client=c, adresse=d['adresse'][:255], code_postal=d['code_postal'][:10],
                                         ville=d['ville'][:120], par_defaut=not c.adresses.exists())

    def creer(self, owner, imp, d, rapport):
        c = Client.objects.create(owner_email=owner, import_origine=imp, source='import',
                                  **{k: d[k] for k in self.CHAMPS})
        self._adresse(c, d)
        rapport['crees'].setdefault('client', []).append(c.pk)
        return c

    def mettre_a_jour(self, obj, d, rapport):
        avant = {k: getattr(obj, k) for k in self.CHAMPS}
        rapport['mis_a_jour'].append({'modele': 'client', 'id': obj.pk, 'avant': avant})
        for k in self.CHAMPS:
            if d[k]:
                setattr(obj, k, d[k])
        obj.save(update_fields=list(self.CHAMPS))
        if d['adresse'] and not obj.adresses.filter(adresse__iexact=d['adresse']).exists():
            self._adresse(obj, d)
        return obj


GESTIONS: dict[str, Gestion] = {'prestations': GestionPrestations(), 'clients': GestionClients()}
MSG_ARTICLES = ('Les articles s’importeront avec le module stock (il n’est pas encore disponible) : '
                'vous pouvez déjà préparer votre fichier avec le gabarit.')


def gestion(objet: str) -> Gestion:
    g = GESTIONS.get(objet)
    if g is None:
        raise Conflit(MSG_ARTICLES if objet == 'articles' else 'Objet d’import inconnu.')
    return g


# ── Analyse (tâche de fond) ──────────────────────────────────────────────────
def analyser(imp: Import) -> dict:
    """Lit, détecte les colonnes, repère doublons et erreurs ; écrit `apercu` ; n'écrit aucune donnée métier."""
    try:
        entetes, lignes = lire_source(imp)
        corr, origine = correspondance_de(imp, entetes, lignes)
        g = gestion(imp.objet)
    except (ErreurLecture, storage_client.StorageIndisponible, Conflit) as exc:
        imp.apercu = {'erreur': getattr(exc, 'message', None) or str(exc), 'lignes': [], 'resume': {}}
        imp.statut = 'a_valider'
        imp.save(update_fields=['apercu', 'statut'])
        return imp.apercu
    index = g.doublons(imp.owner_email)
    position = {e: i for i, e in enumerate(entetes)}
    sortie, vus = [], {}
    for n, rang in enumerate(lignes, start=2):  # n° de ligne du fichier (en-tête = 1)
        brut = {champ: (rang[position[e]] if position[e] < len(rang) else '') for champ, e in corr.items()}
        d, erreurs = g.valider(brut)
        existant = None if erreurs else g.doublon(index, d)
        cle = normaliser(d.get('nom', '')) + '|' + normaliser(d.get('variante', '') or d.get('prenom', ''))
        if not erreurs and cle in vus:
            erreurs.append(f'doublon de la ligne {vus[cle]} du fichier')
        vus.setdefault(cle, n)
        action = 'erreur' if erreurs else ('ignorer' if existant is not None else 'creer')
        sortie.append({'ligne': n, 'valeurs': {k: (str(v) if v is not None else '') for k, v in d.items()},
                       'erreurs': erreurs, 'action': action,
                       'doublon': None if existant is None else {'id': existant.pk, 'nom': str(existant)}})
    manquants = [c.champ for c in COLONNES[imp.objet] if c.requis and c.champ not in corr]
    resume = {'total': len(sortie), 'creer': sum(1 for x in sortie if x['action'] == 'creer'),
              'doublons': sum(1 for x in sortie if x['doublon']), 'erreurs': sum(1 for x in sortie if x['erreurs'])}
    imp.apercu = {'entetes': entetes, 'correspondance': corr, 'origine_correspondance': origine,
                  'colonnes_attendues': [{'champ': c.champ, 'entete': c.entete, 'requis': c.requis}
                                         for c in COLONNES[imp.objet]],
                  'colonnes_manquantes': manquants, 'lignes': sortie, 'resume': resume}
    if manquants:
        imp.apercu['erreur'] = f"Colonne obligatoire non reconnue : {', '.join(manquants)}. Indiquez-la dans la correspondance."
    imp.statut = 'a_valider'
    imp.save(update_fields=['apercu', 'statut'])
    return imp.apercu


# ── Application ──────────────────────────────────────────────────────────────
@transaction.atomic
def appliquer(imp: Import, decisions: dict) -> dict:
    imp = Import.objects.select_for_update().get(pk=imp.pk)
    if imp.statut != 'a_valider':
        raise Conflit(f'Action impossible : l’import est « {imp.get_statut_display().lower()} » '
                      '(attendu : à valider après l’analyse).', statut=imp.statut)
    if imp.apercu.get('erreur'):
        raise Conflit(imp.apercu['erreur'])
    g = gestion(imp.objet)
    decisions = {str(k): v for k, v in (decisions or {}).items()}
    inconnues = {v for v in decisions.values() if v not in DECISIONS}
    if inconnues:
        from rest_framework.exceptions import ValidationError
        raise ValidationError({'decisions': f'Décision attendue : {", ".join(DECISIONS)}.'})
    rapport = {'crees': {}, 'mis_a_jour': [], 'ignores': [], 'erreurs': []}
    index = g.doublons(imp.owner_email)  # relu : l'état a pu changer depuis l'analyse
    for x in imp.apercu.get('lignes', []):
        if x['erreurs']:
            rapport['erreurs'].append({'ligne': x['ligne'], 'erreurs': x['erreurs']})
            continue
        d, erreurs = g.valider(x['valeurs'])
        if erreurs:
            rapport['erreurs'].append({'ligne': x['ligne'], 'erreurs': erreurs})
            continue
        existant = g.doublon(index, d)
        choix = decisions.get(str(x['ligne']), 'ignorer' if existant is not None else 'creer')
        if existant is not None and choix == 'mettre_a_jour':
            g.mettre_a_jour(existant, d, rapport)
        elif existant is None or choix == 'creer':
            if existant is None and choix == 'ignorer':
                rapport['ignores'].append(x['ligne'])
                continue
            g.creer(imp.owner_email, imp, d, rapport)
            index = g.doublons(imp.owner_email)
        else:
            rapport['ignores'].append(x['ligne'])
    rapport['resume'] = {'crees': sum(len(v) for v in rapport['crees'].values()),
                         'mis_a_jour': len(rapport['mis_a_jour']), 'ignores': len(rapport['ignores']),
                         'erreurs': len(rapport['erreurs'])}
    imp.rapport, imp.statut, imp.applique_le = rapport, 'applique', timezone.now()
    imp.save(update_fields=['rapport', 'statut', 'applique_le'])
    return rapport


# ── Annulation ───────────────────────────────────────────────────────────────
MODELES = {'prestation': Prestation, 'variante': VariantePrestation, 'categorie': CategoriePrestation,
           'client': Client}  # le lot stock y inscrit « article »
# fn(rapport) -> list[str] : éléments créés par l'import qui ont servi (le lot stock s'y inscrit).
UTILISATIONS_IMPORT: list = []


def utilisations(rapport: dict) -> list[str]:
    from ..models import LigneRdv, RendezVous
    out = []
    crees = rapport.get('crees', {})
    for p in Prestation.objects.filter(pk__in=crees.get('prestation', [])):
        out += [f'Prestation « {p.nom} » : {u}' for fn in crochets.UTILISATIONS_PRESTATION for u in fn(p)]
    for va in VariantePrestation.objects.filter(pk__in=crees.get('variante', [])).select_related('prestation'):
        if LigneRdv.objects.filter(variante=va).exists():
            out.append(f'Variante « {va.prestation.nom} — {va.libelle} » : utilisée dans des rendez-vous')
    for c in Client.objects.filter(pk__in=crees.get('client', [])):
        if RendezVous.objects.filter(client=c).exists():
            out.append(f'Client « {c} » : a des rendez-vous')
        if c.factures.exists():
            out.append(f'Client « {c} » : a des factures')
    for fn in UTILISATIONS_IMPORT:
        out += fn(rapport)
    return out


@transaction.atomic
def annuler(imp: Import) -> Import:
    imp = Import.objects.select_for_update().get(pk=imp.pk)
    if imp.statut not in ('depose', 'a_valider', 'applique'):
        raise Conflit(f'Action impossible : l’import est « {imp.get_statut_display().lower()} ».', statut=imp.statut)
    if imp.statut == 'applique':
        utilises = utilisations(imp.rapport)
        if utilises:
            raise Conflit('Annulation impossible : des éléments créés par cet import ont déjà servi.',
                          elements_utilises=utilises)
        crees = imp.rapport.get('crees', {})
        for modele in ('variante', 'prestation', 'categorie', 'client', 'article'):
            if modele in MODELES:
                MODELES[modele].objects.filter(pk__in=crees.get(modele, []), import_origine=imp).delete()
        for m in imp.rapport.get('mis_a_jour', []):
            obj = MODELES[m['modele']].objects.filter(pk=m['id']).first()
            if obj is not None:
                for k, v in m['avant'].items():
                    setattr(obj, k, v)
                obj.save(update_fields=list(m['avant']))
    imp.statut, imp.annule_le = 'annule', timezone.now()
    imp.save(update_fields=['statut', 'annule_le'])
    return imp


# ── Gabarit et export (même format) ──────────────────────────────────────────
EXEMPLES = {
    'prestations': ['Soin du visage', '', '60', '55.00', '20', 'Soins visage'],
    'clients': ['Martin', 'Julie', '06 12 34 56 78', 'julie.martin@exemple.fr', '1 rue de la Paix', '75002', 'Paris', ''],
    'articles': ['Crème hydratante 50 ml', 'CR-50', 'flacon', '12.50', '20'],
}


def _csv(entetes: list[str], lignes: list[list]) -> str:
    sortie = io.StringIO()
    w = csv.writer(sortie, delimiter=';', lineterminator='\r\n')
    w.writerow(entetes)
    w.writerows(lignes)
    return '﻿' + sortie.getvalue()


def gabarit(objet: str) -> str:
    return _csv(entetes_gabarit(objet), [EXEMPLES[objet]])


def exporter(owner: str, objet: str) -> str:
    """Export au format exact de l'import (réimportable sans retouche). Jamais la fiche santé."""
    lignes = []
    if objet == 'prestations':
        for p in Prestation.objects.filter(owner_email=owner, archivee=False).select_related('categorie') \
                .prefetch_related('variantes').order_by('nom'):
            cat = p.categorie.nom if p.categorie_id else ''
            lignes.append([p.nom, '', p.duree_minutes, p.prix_ttc, p.taux_tva, cat])
            for va in p.variantes.filter(archivee=False):
                lignes.append([p.nom, va.libelle, va.duree_minutes, va.prix_ttc, p.taux_tva, cat])
    elif objet == 'clients':
        for c in Client.objects.filter(owner_email=owner, archive=False).prefetch_related('adresses').order_by('nom'):
            a = next((x for x in c.adresses.all() if x.par_defaut), None) or next(iter(c.adresses.all()), None)
            lignes.append([c.nom, c.prenom, c.telephone, c.email, a.adresse if a else '', a.code_postal if a else '',
                           a.ville if a else '', c.notes])
    else:
        lignes = [l for fn in EXPORTS_SUPPLEMENTAIRES.get(objet, []) for l in fn(owner)]
    return _csv(entetes_gabarit(objet), lignes)


# Le lot stock y inscrit l'export des articles : objet → [fn(owner) -> lignes].
EXPORTS_SUPPLEMENTAIRES: dict[str, list] = {}
