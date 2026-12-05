"""Aide : complétude des guides de connecteur (lot 2), rendu markdown assaini, recherche, ordre de la
page d'aide, aide en contexte et diagnostic par connexion (lot 17, DECISIONS.md D23)."""
from __future__ import annotations

import html
import re
import unicodedata
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from ..models.aide import SECTIONS_GUIDE

LIBELLES_SECTIONS = {
    'a_quoi_ca_sert': 'À quoi ça sert', 'avant_de_commencer': 'Avant de commencer', 'brancher': 'Brancher',
    'quoi_saisir_pour_l_affectation': "Quoi saisir pour l'affectation", 'verifier': 'Vérifier',
    'problemes_frequents': 'Problèmes fréquents',
}


def sections_manquantes(sections) -> list[str]:
    """Identifiants des sections obligatoires absentes ou vides dans une liste de sections."""
    pleines = {s.get('id') for s in (sections or []) if isinstance(s, dict) and str(s.get('contenu') or '').strip()}
    return [s for s in SECTIONS_GUIDE if s not in pleines]


def defauts_guide(guide) -> list[str]:
    """Ce qui empêche un connecteur d'être « disponible » avec ce guide (liste vide : rien)."""
    if guide is None:
        return ["le connecteur n'a pas de guide"]
    defauts = []
    if not guide.publie:
        defauts.append("le guide n'est pas publié")
    if guide.categorie != 'connecteur':
        defauts.append("le guide n'est pas dans la catégorie « connecteur »")
    manquantes = sections_manquantes(guide.sections)
    if manquantes:
        defauts.append('sections manquantes ou vides : ' + ', '.join(manquantes))
    return defauts


def slug_guide(slug_connecteur: str) -> str:
    return f"guide-{slug_connecteur.replace('_', '-')}"


# ── Règle « Markdown d'aide assaini » ────────────────────────────────────────
MOTIF_ANCRE = re.compile(r'^[a-z0-9][a-z0-9_-]{0,59}$')
# Refusés à l'écriture avec un message clair (ils seraient de toute façon échappés au rendu).
INTERDITS = [
    (re.compile(r'<\s*/?\s*(script|iframe|object|embed|style|form|input|svg|img|link|meta)\b', re.I),
     'balise HTML interdite ({0}) : écrivez en markdown, sans HTML'),
    (re.compile(r'\bon[a-z]+\s*=', re.I), 'attribut d’événement HTML interdit ({0})'),
    (re.compile(r'(javascript|vbscript|data)\s*:', re.I), 'lien « {0} » interdit : http(s), mailto ou lien interne seulement'),
]


def defauts_markdown(texte: str) -> list[str]:
    out = []
    for motif, message in INTERDITS:
        m = motif.search(texte or '')
        if m:
            out.append(message.format(m.group(0).strip()))
    return out


_LIEN = re.compile(r'\[([^\]\n]+)\]\(([^)\s]+)\)')
_GRAS = re.compile(r'\*\*(.+?)\*\*')
_ITALIQUE = re.compile(r'(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])')
_CODE = re.compile(r'`([^`\n]+)`')


def _href(url: str) -> tuple[str, bool] | None:
    """(adresse sûre, externe ?) ou None si le lien est refusé. `url` est déjà échappé."""
    brut = html.unescape(url).strip()
    if re.match(r'^https?://[^\s]+$', brut, re.I):
        return html.escape(brut, quote=True), True
    if re.match(r'^mailto:[^\s@]+@[^\s@]+$', brut, re.I):
        return html.escape(brut, quote=True), True
    if re.match(r'^/aide(/[a-z0-9-]+)?(#[a-z0-9_-]+)?$', brut):
        return html.escape(brut[1:], quote=True), False  # relatif à la base de l'app
    if re.match(r'^#[a-z0-9_-]+$', brut):
        return html.escape(brut, quote=True), False
    return None


def _en_ligne(texte: str) -> str:
    """Texte d'une ligne → HTML ; le texte est échappé AVANT toute mise en forme."""
    t = html.escape(texte, quote=True)
    codes: list[str] = []

    def garder_code(m):
        codes.append(f'<code>{m.group(1)}</code>')
        return f'\x00{len(codes) - 1}\x00'
    t = _CODE.sub(garder_code, t)

    def lien(m):
        cible = _href(m.group(2))
        if cible is None:
            return m.group(1)
        adresse, externe = cible
        if externe:
            return f'<a href="{adresse}" target="_blank" rel="noopener noreferrer">{m.group(1)}</a>'
        return f'<a href="{adresse}" class="lien-interne">{m.group(1)}</a>'
    t = _LIEN.sub(lien, t)
    t = _GRAS.sub(r'<strong>\1</strong>', t)
    t = _ITALIQUE.sub(r'<em>\1</em>', t)
    return re.sub('\x00(\\d+)\x00', lambda m: codes[int(m.group(1))], t)


def rendre_markdown(texte: str) -> str:
    """Markdown d'aide → HTML sans HTML brut : paragraphes, listes (- ou 1.), titres ###, gras,
    italique, code, liens sûrs. Aucune balise ni attribut ne vient du texte : tout est échappé."""
    blocs, liste, para = [], None, []

    def fermer_para():
        if para:
            blocs.append('<p>' + '<br>'.join(_en_ligne(l) for l in para) + '</p>')
            para.clear()

    def fermer_liste():
        nonlocal liste
        if liste:
            balise, items = liste
            blocs.append(f'<{balise}>' + ''.join(f'<li>{_en_ligne(i)}</li>' for i in items) + f'</{balise}>')
            liste = None

    for ligne in (texte or '').replace('\r\n', '\n').split('\n'):
        s = ligne.strip()
        puce = re.match(r'^[-*]\s+(.*)$', s)
        num = re.match(r'^\d+[.)]\s+(.*)$', s)
        titre = re.match(r'^(#{2,4})\s+(.*)$', s)
        if not s:
            fermer_para()
            fermer_liste()
        elif titre:
            fermer_para()
            fermer_liste()
            niveau = min(len(titre.group(1)) + 1, 5)
            blocs.append(f'<h{niveau}>{_en_ligne(titre.group(2))}</h{niveau}>')
        elif puce or num:
            fermer_para()
            balise = 'ul' if puce else 'ol'
            if liste and liste[0] != balise:
                fermer_liste()
            if not liste:
                liste = (balise, [])
            liste[1].append((puce or num).group(1))
        else:
            fermer_liste()
            para.append(s)
    fermer_para()
    fermer_liste()
    return ''.join(blocs)


def article_rendu(article) -> dict:
    """Sommaire (ancres des sections) et sections rendues assainies."""
    sections = [s for s in (article.sections or []) if isinstance(s, dict)]
    return {
        'sommaire': [{'id': s['id'], 'titre': s.get('titre') or LIBELLES_SECTIONS.get(s['id'], s['id'])} for s in sections],
        'sections_rendues': [{'id': s['id'], 'titre': s.get('titre') or LIBELLES_SECTIONS.get(s['id'], s['id']),
                              'html': rendre_markdown(str(s.get('contenu') or ''))} for s in sections],
    }


# ── Recherche ────────────────────────────────────────────────────────────────
def normaliser(texte: str) -> str:
    sans_accents = unicodedata.normalize('NFKD', texte or '').encode('ascii', 'ignore').decode()
    return re.sub(r'\s+', ' ', sans_accents.lower()).strip()


def rechercher(articles, q: str) -> list:
    """Recherche plein texte insensible à la casse et aux accents ; chaque mot doit être trouvé.
    Classement : mots trouvés dans le titre, puis dans les mots-clés, puis ailleurs."""
    mots = normaliser(q).split()
    if not mots:
        return list(articles)
    notes = []
    for a in articles:
        titre, cles = normaliser(a.titre), normaliser(a.mots_cles)
        corps = normaliser(' '.join(f"{s.get('titre', '')} {s.get('contenu', '')}" for s in (a.sections or [])
                                    if isinstance(s, dict)))
        tout = f'{titre} {cles} {corps}'
        if not all(m in tout for m in mots):
            continue
        note = sum(3 for m in mots if m in titre) + sum(2 for m in mots if m in cles)
        notes.append((-note, a.titre, a))
    return [a for _, _, a in sorted(notes, key=lambda x: (x[0], x[1]))]


# ── Règle « Ordre de la page d'aide » ────────────────────────────────────────
def accueil(owner_email: str, est_admin: bool) -> dict:
    from ..models import ArticleAide, Connexion, TypeConnecteur
    relies = set(Connexion.objects.filter(owner_email=owner_email).values_list('type_id', flat=True))
    connecteurs = TypeConnecteur.objects.exclude(statut='retire').select_related('guide').order_by('ordre', 'nom')

    def carte(t):
        guide = t.guide if t.guide and (t.guide.publie or est_admin) else None
        return {'id': t.pk, 'slug': t.slug, 'nom': t.nom, 'categorie': t.categorie, 'statut': t.statut,
                'guide': guide.slug if guide else None}
    connectes = [carte(t) for t in connecteurs if t.pk in relies]
    disponibles = [carte(t) for t in connecteurs if t.pk not in relies and t.statut == 'disponible']
    bientot = [carte(t) for t in connecteurs if t.pk not in relies and t.statut == 'bientot']
    guides = set(TypeConnecteur.objects.exclude(guide=None).values_list('guide_id', flat=True))
    qs = ArticleAide.objects.exclude(pk__in=guides).order_by('categorie', 'titre')
    if not est_admin:
        qs = qs.filter(publie=True)
    libelles = dict(ArticleAide.CATEGORIES)
    par_categorie: dict[str, list] = {}
    for a in qs:
        par_categorie.setdefault(a.categorie, []).append(
            {'slug': a.slug, 'titre': a.titre, 'categorie': a.categorie, 'mis_a_jour_le': a.mis_a_jour_le,
             'publie': a.publie})
    ordre = [c for c, _ in ArticleAide.CATEGORIES]
    articles = [{'categorie': c, 'libelle': libelles[c], 'articles': par_categorie[c]} for c in ordre if c in par_categorie]
    return {'connectes': connectes, 'disponibles': disponibles, 'bientot': bientot, 'articles': articles,
            'ecrans': ECRANS}


# ── Règle « Aide en contexte » ───────────────────────────────────────────────
ARTICLE_ECRANS = 'les-ecrans-de-l-app'
ARTICLE_RAPPROCHEMENT = 'pourquoi-un-paiement-n-est-pas-affecte'
# Écran (préfixe de route de l'interface) → ancre d'aide. Le plus long préfixe gagne.
ECRANS = {
    '/aujourdhui': f'{ARTICLE_ECRANS}#accueil', '/agenda': f'{ARTICLE_ECRANS}#agenda',
    '/a-traiter': f'{ARTICLE_ECRANS}#a-traiter', '/rdv': f'{ARTICLE_ECRANS}#rendez-vous',
    '/clients': f'{ARTICLE_ECRANS}#clients',
    '/prestations': f'{ARTICLE_ECRANS}#prestations',
    '/stock': f'{ARTICLE_ECRANS}#stock', '/encaissements': f'{ARTICLE_ECRANS}#encaissements',
    '/rapprochement': f'{ARTICLE_RAPPROCHEMENT}#comment-ca-marche',
    '/reservations-payees': f'{ARTICLE_ECRANS}#encaissements', '/factures': f'{ARTICLE_ECRANS}#factures',
    '/deplacements': f'{ARTICLE_ECRANS}#deplacements',
    '/deplacements/risques': 'risques-sur-les-trajets', '/tva': 'tva-a-l-encaissement',
    '/rentabilite': f'{ARTICLE_ECRANS}#rentabilite', '/reglages': f'{ARTICLE_ECRANS}#reglages',
    '/reglages/connexions': f'{ARTICLE_ECRANS}#connexions', '/imports': 'importer-ses-prestations',
    '/demarrage': 'premiers-pas', '/admin': f'{ARTICLE_ECRANS}#administration',
    '/aide': f'{ARTICLE_ECRANS}#aide',
}
# Raison d'un paiement non affecté (ou d'un RDV mal saisi) → ancre de l'aide qui la corrige.
RAISONS = {
    'sans_code': f'{ARTICLE_RAPPROCHEMENT}#sans-code',
    'montant_different': f'{ARTICLE_RAPPROCHEMENT}#montant-different',
    'plusieurs_candidats': f'{ARTICLE_RAPPROCHEMENT}#plusieurs-candidats',
    'payeur_inconnu': f'{ARTICLE_RAPPROCHEMENT}#payeur-inconnu',
    'hors_fenetre': f'{ARTICLE_RAPPROCHEMENT}#hors-fenetre',
    'rdv_mal_titre': f'{ARTICLE_RAPPROCHEMENT}#rdv-mal-titre',
}
LIBELLES_RAISONS = {
    'sans_code': 'sans code de référence', 'montant_different': 'montant différent de ce qui est dû',
    'plusieurs_candidats': 'plusieurs rendez-vous possibles', 'payeur_inconnu': 'payeur non reconnu',
    'hors_fenetre': 'aucun rendez-vous à cette date',
}


def raison_echec(p) -> str:
    """Pourquoi un paiement encaissé n'a pas été affecté automatiquement (calculé, jamais stocké)."""
    from ..models import Affectation
    from . import paiements as pay
    if Affectation.objects.filter(paiement=p, validee=False, rejetee_le__isnull=True).count() >= 2:
        return 'plusieurs_candidats'
    codes = [r for r in pay.rdv_par_code(p) if r.statut in pay.STATUTS_AFFECTABLES]
    if len(codes) >= 2:
        return 'plusieurs_candidats'
    candidats = pay.candidats_par_score(p)
    if not candidats:
        return 'hors_fenetre'
    montants = [c for c in candidats if any(x.startswith('montant') for x in c[2])]
    if not montants:
        return 'montant_different'
    if len(montants) >= 2 and montants[0][1] == montants[1][1]:
        return 'plusieurs_candidats'
    meilleur = montants[0]
    if not any(x.startswith(('email', 'nom')) for x in meilleur[2]):
        return 'payeur_inconnu'
    return 'sans_code'


def ancre_raison(p) -> str:
    return RAISONS[raison_echec(p)]


# ── Règle « Diagnostic par connexion » ───────────────────────────────────────
SOURCE_DE_CONNECTEUR = {'stripe': ('stripe', None), 'sumup': ('sumup', None), 'wecasa': ('wecasa_releve', None),
                        'virement': ('manuel', 'virement'), 'lydia': ('manuel', 'lydia'), 'paypal': ('manuel', 'paypal'),
                        'especes': ('manuel', 'especes'), 'cheque': ('manuel', 'cheque')}
METHODES_AUTO = ('lien_direct', 'saisie_depuis_rdv', 'code_reference', 'score_auto')


def diagnostic_connexion(connexion, jours: int = 30) -> dict:
    """Sur `jours` jours : paiements, part affectée automatiquement par méthode, raisons des échecs avec
    l'ancre d'aide qui corrige chacune. Calculé à chaque lecture, jamais stocké."""
    from ..models import Paiement
    from . import paiements as pay
    guide = slug_guide(connexion.type.slug)
    par_methode = {m: {'nombre': 0, 'part': 0.0} for m in METHODES_AUTO}
    echecs = {r: {'nombre': 0, 'libelle': LIBELLES_RAISONS[r], 'aide': RAISONS[r]} for r in LIBELLES_RAISONS}
    source = SOURCE_DE_CONNECTEUR.get(connexion.type.slug)
    if source is None:  # agenda, import : pas de paiement
        return {'guide': guide, 'paiements': 0, 'par_methode': par_methode, 'echecs': echecs, 'jours': jours}
    qs = Paiement.objects.filter(owner_email=connexion.owner_email, source=source[0], statut='encaisse',
                                 montant_brut__gt=0, date_encaissement__gte=timezone.now() - timedelta(days=jours))
    if source[1]:
        qs = qs.filter(moyen=source[1])
    qs = qs.exclude(nature__in=pay.NATURES_SANS_RDV).prefetch_related('affectations')
    n = 0
    for p in qs:
        n += 1
        validees = [a for a in p.affectations.all() if a.validee]
        if validees:
            premiere = min(validees, key=lambda a: pay.METHODES_ORDRE.index(a.methode))
            if premiere.methode in par_methode:
                par_methode[premiere.methode]['nombre'] += 1
            continue
        echecs[raison_echec(p)]['nombre'] += 1
    for m in par_methode.values():
        m['part'] = round(m['nombre'] / n, 3) if n else 0.0
    return {'guide': guide, 'paiements': n, 'par_methode': par_methode, 'echecs': echecs, 'jours': jours}


ZERO = Decimal('0')
