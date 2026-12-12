"""Nettoyage du HTML et du CSS des sites publiés (contrat « pro-domicile-pages » I4).

Appliqué à l'enregistrement du brouillon **et** à la publication. Le frontend applique la même
règle (DOMPurify) ; les cas communs sont dans `api/tests/nettoyage_cas.json`.

- HTML : `nh3` (ammonia, analyseur html5ever) fait la sûreté. Ce module y ajoute ce qu'ammonia ne
  sait pas exprimer : URL permises par attribut, CSS des attributs `style`, `iframe` limitée à
  YouTube/Vimeo, `<button>` → `<a class="bouton">`, `rel="noopener"` sur `target="_blank"`. Après ces
  réécritures, le résultat repasse dans `nh3` avec la liste finale : ce qui sort a toujours été
  validé par lui.
- CSS : filtre maison (déclaration par déclaration), testé par la même table.

`retire` (rendu à l'enregistrement, I1 `nettoye`) est une liste de libellés courts et lisibles :
`<script>` (balise), `attribut onclick`, `href : adresse refusée`, `css : expression()`… Elle sert
à informer l'utilisateur ; la sûreté ne dépend pas d'elle.
"""
from __future__ import annotations

import html as html_mod
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

import nh3

# ── Listes du contrat ───────────────────────────────────────────────────────────

BALISES = frozenset("""
section header footer main nav article aside div span p h1 h2 h3 h4 h5 h6 strong em b i u s small
mark blockquote q cite code pre br hr ul ol li dl dt dd figure figcaption table thead tbody tfoot tr
th td caption a img picture source video audio track iframe
""".split())
# Retirées avec leur contenu (le reste des balises refusées garde son texte).
BALISES_ET_CONTENU = frozenset("""
script style svg math template noscript object embed title head textarea select option iframe-x
noembed noframes xmp plaintext
""".split()) - {'iframe-x'}
ATTRIBUTS = frozenset("""
id class style title lang dir alt href src srcset sizes width height controls autoplay muted loop
playsinline poster preload target rel colspan rowspan scope allow allowfullscreen loading
""".split())
ATTRIBUTS_URL = frozenset({'href', 'src', 'poster'})
IFRAMES_PERMISES = ('https://www.youtube-nocookie.com/embed/', 'https://www.youtube.com/embed/',
                    'https://player.vimeo.com/video/')
PREFIXE_GJS = 'data-gjs-'
# Balises de structure de document qu'un export GrapesJS peut contenir : retirées sans le signaler.
_SILENCIEUSES = frozenset({'html', 'body'})

RE_MEDIA = re.compile(r'^media:([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$')
_RE_SCHEMA = re.compile(r'^([a-zA-Z][a-zA-Z0-9+.\-]*):')
_RE_CTRL = re.compile(r'[\x00-\x20\x7f]+')


class MediaInconnu(Exception):
    """Une référence `media:<uuid>` ne désigne aucun média du site (publication)."""

    def __init__(self, media_id: str):
        super().__init__(media_id)
        self.media_id = media_id


@dataclass
class Resultat:
    texte: str
    retire: list[str] = field(default_factory=list)
    medias: set[str] = field(default_factory=set)   # uuid référencés (media:<uuid>)


class _Contexte:
    """État d'un nettoyage : mode, médias, ce qui a été retiré."""

    def __init__(self, publication: bool, medias: dict[str, str] | None):
        self.publication = publication
        self.table = medias            # uuid → nom_publie (publication seulement)
        self.retire: list[str] = []
        self.medias: set[str] = set()
        self.inconnus: set[str] = set()
        self.signaler = True

    def note(self, libelle: str):
        if self.signaler and libelle not in self.retire:
            self.retire.append(libelle)

    def media(self, uuid: str) -> str | None:
        """Référence `media:<uuid>` : notée ; à la publication, réécrite en `assets/<nom_publie>`.
        Un média inconnu est noté (la levée se fait après nh3 : une exception levée dans son
        filtre serait ignorée)."""
        self.medias.add(uuid)
        if not self.publication:
            return f'media:{uuid}'
        if self.table is None or uuid not in self.table:
            self.inconnus.add(uuid)
            return None
        return f'assets/{self.table[uuid]}'

    def verifier(self):
        if self.publication and self.inconnus:
            raise MediaInconnu(sorted(self.inconnus)[0])


# ── URL ─────────────────────────────────────────────────────────────────────────

def url_permise(url: str, attribut: str, ctx: _Contexte | None = None) -> str | None:
    """Rend l'URL (éventuellement réécrite) si elle est permise, sinon None.

    Permises : `https:`, `mailto:`, `tel:`, `#…`, relatives sans `..` (ni `//hôte`, ni `\\`),
    `media:<uuid>` ; `http:` pour `href` seulement."""
    if not isinstance(url, str):
        return None
    brute = url.strip()
    compacte = _RE_CTRL.sub('', brute)      # « java\tscript: » est lu « javascript: » par un navigateur
    if not compacte:
        return None
    m = RE_MEDIA.match(compacte.lower()) if compacte.lower().startswith('media:') else None
    if m:
        return ctx.media(m.group(1)) if ctx else f'media:{m.group(1)}'   # None : média inconnu
    if compacte.startswith('#'):
        return brute
    schema = _RE_SCHEMA.match(compacte)
    if schema:
        nom = schema.group(1).lower()
        if nom in ('https', 'mailto', 'tel') or (nom == 'http' and attribut == 'href'):
            return brute
        return None
    if compacte.startswith('//') or '\\' in compacte:
        return None
    chemin = compacte.split('?', 1)[0].split('#', 1)[0]
    if '..' in chemin.split('/') or '%2e%2e' in chemin.lower():
        return None
    if ':' in chemin.split('/', 1)[0]:
        return None
    return brute


def _srcset(valeur: str, ctx: _Contexte) -> str | None:
    morceaux = []
    for candidat in valeur.split(','):
        parties = candidat.strip().split()
        if not parties:
            continue
        u = url_permise(parties[0], 'src', ctx)
        if u is None:
            return None
        morceaux.append(' '.join([u, *parties[1:]]))
    return ', '.join(morceaux) if morceaux else None


# ── CSS ─────────────────────────────────────────────────────────────────────────

AT_REGLES_PERMISES = frozenset({'media', 'font-face', 'keyframes', '-webkit-keyframes', 'supports'})
_AT_A_REGLES = frozenset({'media', 'supports', 'keyframes', '-webkit-keyframes'})   # blocs de règles
_PROPRIETES_INTERDITES = frozenset({'behavior', '-moz-binding'})
_RE_PROPRIETE = re.compile(r'^(--[A-Za-z0-9_-]+|-?[a-z][a-z0-9-]*)$')
_RE_URL = re.compile(r'url\(\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s\'")]*))\s*\)', re.IGNORECASE)


def _sans_commentaires(css: str) -> str:
    out, i, n, quote = [], 0, len(css), None
    while i < n:
        c = css[i]
        if quote:
            out.append(c)
            if c == '\\' and i + 1 < n:
                out.append(css[i + 1])
                i += 2
                continue
            if c == quote:
                quote = None
        elif c in '"\'':
            quote = c
            out.append(c)
        elif c == '/' and css.startswith('/*', i):
            fin = css.find('*/', i + 2)
            # Remplacé par rien : « expr/**/ession( » doit rester visible comme « expression( ».
            i = n if fin < 0 else fin + 2
            continue
        else:
            out.append(c)
        i += 1
    return ''.join(out)


def _jusqua(s: str, i: int, arrets: str) -> int:
    """Premier caractère de `arrets` à partir de `i`, hors chaînes et parenthèses (len(s) sinon)."""
    quote, prof = None, 0
    while i < len(s):
        c = s[i]
        if quote:
            if c == '\\':
                i += 2
                continue
            if c == quote:
                quote = None
        elif c in '"\'':
            quote = c
        elif c == '(':
            prof += 1
        elif c == ')':
            prof = max(0, prof - 1)
        elif prof == 0 and c in arrets:
            return i
        i += 1
    return len(s)


def _bloc(s: str, i: int) -> tuple[str, int]:
    """`s[i] == '{'` : rend (contenu, indice après l'accolade fermante correspondante)."""
    quote, prof, j = None, 0, i
    while j < len(s):
        c = s[j]
        if quote:
            if c == '\\':
                j += 2
                continue
            if c == quote:
                quote = None
        elif c in '"\'':
            quote = c
        elif c == '{':
            prof += 1
        elif c == '}':
            prof -= 1
            if prof == 0:
                return s[i + 1:j], j + 1
        j += 1
    return s[i + 1:], len(s)


def _declaration(decl: str, ctx: _Contexte) -> str | None:
    if ':' not in decl:
        return None
    prop, valeur = decl.split(':', 1)
    prop, valeur = prop.strip(), valeur.strip()
    if not prop or not valeur:
        return None
    if prop.lower() in _PROPRIETES_INTERDITES:
        ctx.note(f'css : {prop.lower()}')
        return None
    if not _RE_PROPRIETE.match(prop if prop.startswith('--') else prop.lower()):
        ctx.note('css : propriété illisible')
        return None
    compacte = _RE_CTRL.sub('', valeur.lower())
    if '\\' in valeur:
        ctx.note('css : échappement')
        return None
    if '<' in valeur or '{' in valeur or '}' in valeur:
        ctx.note('css : caractère interdit')
        return None
    if 'expression(' in compacte:
        ctx.note('css : expression()')
        return None
    for mot in ('javascript:', 'vbscript:'):
        if mot in compacte:
            ctx.note(f'css : {mot}')
            return None
    if 'image-set(' in compacte or re.search(r'(^|[^a-z-])src\(', compacte):
        ctx.note('css : image-set()')
        return None
    refus = []

    def remplacer(m):
        u = m.group(1) if m.group(1) is not None else (m.group(2) if m.group(2) is not None else m.group(3))
        permise = url_permise(u, 'css', ctx)
        if permise is None or '"' in permise:
            refus.append(u)
            return ''
        return f'url("{permise}")'

    nouvelle = _RE_URL.sub(remplacer, valeur)
    if refus or 'url(' in _RE_CTRL.sub('', nouvelle.lower()).replace('url("', ''):
        ctx.note('css : url() refusée')
        return None
    return f'{prop}: {nouvelle}'


def _declarations(corps: str, ctx: _Contexte) -> str:
    gardees, i = [], 0
    while i < len(corps):
        j = _jusqua(corps, i, ';')
        d = corps[i:j].strip()
        if d:
            propre = _declaration(d, ctx)
            if propre:
                gardees.append(propre)
        i = j + 1
    return '; '.join(gardees)


def _regles(s: str, ctx: _Contexte, *, dans_keyframes: bool = False) -> str:
    out, i = [], 0
    while i < len(s):
        while i < len(s) and s[i] in ' \t\r\n\f;':
            i += 1
        if i >= len(s):
            break
        if s[i] == '}':           # accolade orpheline
            i += 1
            continue
        if s[i] == '@':
            m = re.match(r'@([A-Za-z0-9_-]*)', s[i:])
            nom = m.group(1).lower()
            j = _jusqua(s, i, ';{')
            prelude = s[i + len(m.group(0)):j].strip()
            if j >= len(s) or s[j] == ';':
                ctx.note(f'css : @{nom}')
                i = j + 1
                continue
            corps, i = _bloc(s, j)
            if nom not in AT_REGLES_PERMISES or '<' in prelude or '\\' in prelude or 'url(' in prelude.lower():
                ctx.note(f'css : @{nom}')
                continue
            if nom in _AT_A_REGLES:
                interieur = _regles(corps, ctx, dans_keyframes=nom.endswith('keyframes'))
            else:
                interieur = _declarations(corps, ctx)
            out.append(f'@{nom} {prelude}{{{interieur}}}' if prelude else f'@{nom}{{{interieur}}}')
            continue
        j = _jusqua(s, i, '{;}')
        selecteur = s[i:j].strip()
        if j >= len(s) or s[j] != '{':
            if selecteur:
                ctx.note('css : règle illisible')
            i = j + 1
            continue
        corps, i = _bloc(s, j)
        if '<' in selecteur or '{' in corps:
            ctx.note('css : règle illisible')
            continue
        out.append(f'{selecteur}{{{_declarations(corps, ctx)}}}')
    return '\n'.join(out)


def _css(css: str, ctx: _Contexte) -> str:
    propre = _regles(_sans_commentaires(css or ''), ctx)
    return propre.replace('<', '\\3c ')   # filet : jamais « </style> » dans la feuille publiée


def nettoyer_css(css: str, *, publication: bool = False, medias: dict[str, str] | None = None) -> Resultat:
    ctx = _Contexte(publication, medias)
    texte = _css(css, ctx)
    ctx.verifier()
    return Resultat(texte, ctx.retire, ctx.medias)


def nettoyer_style(valeur: str, *, publication: bool = False,
                   medias: dict[str, str] | None = None) -> Resultat:
    """Valeur d'un attribut `style` (liste de déclarations)."""
    ctx = _Contexte(publication, medias)
    texte = _declarations(_sans_commentaires(valeur or ''), ctx)
    ctx.verifier()
    return Resultat(texte, ctx.retire, ctx.medias)


# ── HTML ────────────────────────────────────────────────────────────────────────

class _Releve(HTMLParser):
    """Relevé (informatif) des balises et attributs que nh3 va retirer."""

    def __init__(self, ctx: _Contexte, publication: bool):
        super().__init__(convert_charrefs=True)
        self.ctx, self.publication = ctx, publication

    def handle_starttag(self, tag, attrs):
        if tag == 'button':
            self.ctx.note('<button> → lien « bouton »')
        elif tag not in BALISES:
            if tag not in _SILENCIEUSES:
                self.ctx.note(f'<{tag}>')
            return
        for nom, valeur in attrs:
            if nom in ATTRIBUTS:
                # nh3 retire lui-même certains schémas (javascript:, data:…) avant le filtre :
                # le relevé les signale ici.
                if nom in ATTRIBUTS_URL and not (tag == 'iframe' and nom == 'src') \
                        and url_permise(valeur or '', nom) is None:
                    self.ctx.note(f'{nom} : adresse refusée')
                continue
            if nom.startswith(PREFIXE_GJS) and not self.publication:
                continue
            if nom.startswith(PREFIXE_GJS) or (tag == 'button' and nom == 'type'):
                continue
            self.ctx.note(f'attribut {nom}')

    handle_startendtag = handle_starttag


def _filtre(ctx: _Contexte):
    def filtre(balise, attribut, valeur):
        if attribut == 'style':
            texte = _declarations(_sans_commentaires(valeur), ctx)
            return texte or None
        if attribut in ATTRIBUTS_URL:
            if balise == 'iframe' and attribut == 'src':
                if not valeur.strip().startswith(IFRAMES_PERMISES):
                    ctx.note('<iframe> hors YouTube/Vimeo')
                    return None
                return valeur.strip()
            propre = url_permise(valeur, attribut, ctx)
            if propre is None:
                ctx.note(f'{attribut} : adresse refusée')
            return propre
        if attribut == 'srcset':
            propre = _srcset(valeur, ctx)
            if propre is None:
                ctx.note('srcset : adresse refusée')
            return propre
        return valeur
    return filtre


def _nh3(texte: str, ctx: _Contexte, balises, gjs: bool) -> str:
    return nh3.clean(
        texte,
        tags=set(balises),
        clean_content_tags=set(BALISES_ET_CONTENU),
        attributes={'*': set(ATTRIBUTS)},
        attribute_filter=_filtre(ctx),
        strip_comments=True,
        link_rel=None,
        generic_attribute_prefixes={PREFIXE_GJS} if gjs else set(),
        url_schemes={'https', 'http', 'mailto', 'tel', 'media'},
    )


# Balise ouvrante telle que la sérialise html5ever : attributs `nom="valeur"` (`"` échappé).
_RE_OUVRANTE = re.compile(r'<(button|a|iframe)((?:\s+[^\s=>/"]+(?:="[^"]*")?)*)\s*(/?)>')
_RE_ATTR = re.compile(r'([^\s=>/"]+)(?:="([^"]*)")?')
_RE_IFRAME = re.compile(r'<iframe((?:\s+[^\s=>/"]+(?:="[^"]*")?)*)\s*>(.*?)</iframe>', re.DOTALL)


def _attrs(chaine: str) -> list[list[str]]:
    return [[m.group(1), m.group(2) if m.group(2) is not None else ''] for m in _RE_ATTR.finditer(chaine)]


def _serialise(balise: str, attrs: list[list[str]], auto: str) -> str:
    corps = ''.join(f' {n}="{v}"' for n, v in attrs)
    return f'<{balise}{corps}{auto}>'


def _reecrire(texte: str, ctx: _Contexte) -> str:
    # Iframe sans src permise : retirée avec son contenu.
    def iframe(m):
        return m.group(0) if any(n == 'src' for n, _ in _attrs(m.group(1))) else ''
    texte = _RE_IFRAME.sub(iframe, texte)

    def ouvrante(m):
        balise, attrs, auto = m.group(1), _attrs(m.group(2)), m.group(3)
        if balise == 'button':
            classes = next((v for n, v in attrs if n == 'class'), '')
            attrs = [[n, v] for n, v in attrs if n != 'class']
            attrs.insert(0, ['class', ('bouton ' + classes).strip()])
            balise = 'a'
        if balise == 'a':
            cible = next((v for n, v in attrs if n == 'target'), '')
            if cible.strip().lower() == '_blank':
                rel = next((a for a in attrs if a[0] == 'rel'), None)
                if rel is None:
                    attrs.append(['rel', 'noopener'])
                elif 'noopener' not in rel[1].lower().split():
                    rel[1] = (rel[1] + ' noopener').strip()
        return _serialise(balise, attrs, auto)
    texte = _RE_OUVRANTE.sub(ouvrante, texte)
    return texte.replace('</button>', '</a>')


def nettoyer_html(texte: str, *, publication: bool = False,
                  medias: dict[str, str] | None = None) -> Resultat:
    """Fragment HTML nettoyé. `publication` : `data-gjs-*` retirés et `media:<uuid>` réécrits en
    `assets/<nom_publie>` (`medias` : uuid → nom_publie ; uuid absent ⇒ `MediaInconnu`)."""
    ctx = _Contexte(publication, medias)
    _Releve(ctx, publication).feed(texte or '')
    premier = _nh3(texte or '', ctx, BALISES | {'button'}, gjs=not publication)
    reecrit = _reecrire(premier, ctx)
    # Seconde passe avec la liste finale : ce qui sort a toujours été validé par nh3.
    ctx.signaler = False
    final = _nh3(reecrit, ctx, BALISES, gjs=not publication)
    final = _RE_IFRAME.sub(lambda m: m.group(0) if any(n == 'src' for n, _ in _attrs(m.group(1))) else '',
                           final)
    ctx.verifier()
    return Resultat(final, ctx.retire, ctx.medias)


def references_media(texte: str) -> set[str]:
    """uuid des `media:<uuid>` cités dans un texte (HTML ou CSS), sans rien nettoyer."""
    return set(re.findall(r'media:([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})',
                          (texte or '').lower()))


def echapper(texte: str) -> str:
    return html_mod.escape(texte or '', quote=True)
