"""Assistant de l'éditeur de sites (contrat « pro-domicile-pages » I3).

Serveur sans état : le frontend garde la conversation, exécute les actions (`tool_calls`) dans
l'éditeur et relance. Ici : invite système, liste **fermée** d'outils (schémas JSON ci-dessous),
appel au modèle du compte Modal de l'utilisateur (`lab_ai.chat`, jeton de la requête), et
vérification de chaque action proposée — une action hors liste ou mal formée est retirée, et une
phrase le dit dans `content`. Le HTML proposé est nettoyé (I4) ; un média doit exister dans le site.
"""
from __future__ import annotations

import json
import re

from .. import lab_ai
from . import nettoyage

MAX_MESSAGES = 40
MAX_CARACTERES = 60_000
MAX_HTML_CONTEXTE = 30_000
MAX_MEDIAS = 100
MAX_HTML_OUTIL = 30_000

_CIBLE = {'type': 'string', 'pattern': r'^[A-Za-z_][A-Za-z0-9_:.-]{0,99}$',
          'description': 'id du composant (attribut id dans le HTML de la page)'}
_CIBLE_OU_NULL = {'type': ['string', 'null'], 'pattern': _CIBLE['pattern'],
                  'description': 'id du composant de référence, ou null pour la page entière'}
_POSITION = {'type': 'string', 'enum': ['avant', 'apres', 'debut', 'fin'],
             'description': 'avant/après la cible, ou au début/à la fin de son contenu'}
_CHEMIN_PAGE = r'^(index|[a-z0-9][a-z0-9-]{0,62})\.html$'
ATTRIBUTS_PERMIS = ['href', 'src', 'alt', 'title', 'target', 'rel', 'width', 'height', 'controls', 'autoplay',
                    'muted', 'loop', 'poster', 'class']


def _outil(nom: str, description: str, proprietes: dict, requis: list[str]) -> dict:
    return {'type': 'function', 'function': {
        'name': nom, 'description': description,
        'parameters': {'type': 'object', 'properties': proprietes, 'required': requis,
                       'additionalProperties': False}}}


OUTILS = [
    _outil('ajouter', 'Insère un fragment HTML (balises de texte, médias, sections, liens).',
           {'html': {'type': 'string', 'minLength': 1, 'maxLength': MAX_HTML_OUTIL},
            'cible': _CIBLE_OU_NULL, 'position': _POSITION}, ['html']),
    _outil('remplacer', 'Remplace un composant par un fragment HTML.',
           {'cible': _CIBLE, 'html': {'type': 'string', 'minLength': 1, 'maxLength': MAX_HTML_OUTIL}},
           ['cible', 'html']),
    _outil('modifier_texte', 'Remplace le texte d’un composant (texte brut, sans HTML).',
           {'cible': _CIBLE, 'texte': {'type': 'string', 'maxLength': 5000}}, ['cible', 'texte']),
    _outil('modifier_style', 'Applique des propriétés CSS à un composant, pour tous les écrans ou un seul.',
           {'cible': _CIBLE,
            'styles': {'type': 'object', 'minProperties': 1, 'maxProperties': 40,
                       'propertyNames': {'pattern': r'^-?[a-z][a-z0-9-]{0,40}$'},
                       'additionalProperties': {'type': 'string', 'maxLength': 300}},
            'ecran': {'type': 'string', 'enum': ['tous', 'tablette', 'mobile']}},
           ['cible', 'styles']),
    _outil('modifier_attributs', 'Modifie des attributs d’un composant (null pour en retirer un).',
           {'cible': _CIBLE,
            'attributs': {'type': 'object', 'minProperties': 1, 'maxProperties': 14,
                          'propertyNames': {'enum': ATTRIBUTS_PERMIS},
                          'additionalProperties': {'type': ['string', 'null'], 'maxLength': 2000}}},
           ['cible', 'attributs']),
    _outil('deplacer', 'Déplace un composant par rapport à un autre.',
           {'cible': _CIBLE, 'vers': _CIBLE, 'position': _POSITION}, ['cible', 'vers', 'position']),
    _outil('supprimer', 'Supprime un composant.', {'cible': _CIBLE}, ['cible']),
    _outil('inserer_media', 'Insère un média du site (image, vidéo, audio ou lien vers un PDF).',
           {'media_id': {'type': 'string', 'pattern': r'^[0-9a-f-]{36}$'}, 'cible': _CIBLE_OU_NULL,
            'position': _POSITION, 'alt': {'type': 'string', 'maxLength': 300}}, ['media_id']),
    _outil('page', 'Crée ou ouvre une page du site ; « renommer » change le titre de la page `chemin` '
           '(`titre` obligatoire), jamais son chemin.',
           {'action': {'type': 'string', 'enum': ['creer', 'ouvrir', 'renommer']},
            'chemin': {'type': 'string', 'pattern': _CHEMIN_PAGE},
            'titre': {'type': 'string', 'maxLength': 120}}, ['action', 'chemin']),
    _outil('meta', 'Modifie le titre, la description ou la langue de la page courante.',
           {'titre': {'type': 'string', 'maxLength': 120}, 'description': {'type': 'string', 'maxLength': 300},
            'langue': {'type': 'string', 'maxLength': 10}}, []),
]
_SCHEMAS = {o['function']['name']: o['function']['parameters'] for o in OUTILS}
# Arguments facultatifs complétés avant d'être rendus au frontend (il reçoit toujours la forme entière).
_DEFAUTS = {'ajouter': {'cible': None, 'position': 'fin'}, 'inserer_media': {'cible': None, 'position': 'fin'},
            'modifier_style': {'ecran': 'tous'}}

INVITE = """Tu es l'assistant de l'éditeur de pages web de « Pro à domicile ». Tu aides un professionnel \
indépendant (souvent peu à l'aise avec l'informatique) à construire le site de son activité, publié \
ensuite sur GitHub Pages. Réponds en français, simplement, sans jargon.

Comment agir :
- Tu modifies la page uniquement par les outils fournis. Propose une seule action à la fois, puis \
attends le résultat (message « tool ») avant la suivante.
- Une action vise un composant par son `id`, tel qu'il apparaît dans le HTML de la page fourni plus \
bas. N'invente jamais un id : si le composant voulu est ambigu ou absent, demande plutôt que deviner.
- Pour un média hébergé, utilise `inserer_media` avec l'id d'un média de la liste, ou `src="media:<id>"` \
dans un fragment HTML. N'invente jamais d'adresse d'image.
- Si la demande est floue (couleurs, textes, structure), pose une question courte avant d'agir.

Règles du HTML et du CSS (tout le reste est retiré automatiquement) :
- Balises permises : sections, titres, paragraphes, listes, liens, citations, tableaux simples, \
images, vidéos, audio, et iframe YouTube ou Vimeo uniquement. Pas de script, de formulaire, de bouton \
(un bouton est un lien avec la classe « bouton »), ni de SVG.
- Pas d'attribut d'événement (onclick…). Adresses permises : https:, mailto:, tel:, #ancre, chemins \
relatifs (autre-page.html) et media:<id>.
- Mise en page avec flex ou grid, marges, remplissages, tailles, positionnement (relatif, absolu, \
fixe), couleurs, fonds, bordures, coins arrondis, ombres, typographie système. Pour adapter à un écran, \
utilise `modifier_style` avec `ecran` tablette ou mobile.

Quand tu as fini, résume en une ou deux phrases ce que tu as fait."""


class RequeteInvalide(Exception):
    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


# ── Validation d'un schéma JSON (sous-ensemble utilisé par OUTILS) ─────────────

def _conforme(valeur, schema) -> bool:
    types = schema.get('type')
    if types is not None:
        types = types if isinstance(types, list) else [types]
        if not any(_du_type(valeur, t) for t in types):
            return False
    if valeur is None:
        return True
    if 'enum' in schema and valeur not in schema['enum']:
        return False
    if isinstance(valeur, str):
        if len(valeur) < schema.get('minLength', 0) or len(valeur) > schema.get('maxLength', 10 ** 9):
            return False
        if 'pattern' in schema and not re.search(schema['pattern'], valeur):
            return False
    if isinstance(valeur, dict):
        props = schema.get('properties', {})
        if any(r not in valeur for r in schema.get('required', [])):
            return False
        if not schema.get('minProperties', 0) <= len(valeur) <= schema.get('maxProperties', 10 ** 9):
            return False
        noms = schema.get('propertyNames')
        for cle, v in valeur.items():
            if noms and not _conforme(cle, {'type': 'string', **noms}):
                return False
            if cle in props:
                if not _conforme(v, props[cle]):
                    return False
            else:
                extra = schema.get('additionalProperties', True)
                if extra is False or (isinstance(extra, dict) and not _conforme(v, extra)):
                    return False
    return True


def _du_type(v, t) -> bool:
    return {'string': isinstance(v, str), 'null': v is None, 'object': isinstance(v, dict),
            'boolean': isinstance(v, bool), 'array': isinstance(v, list),
            'integer': isinstance(v, int) and not isinstance(v, bool)}.get(t, False)


def verifier_action(nom: str, args, medias_du_site: set[str]):
    """Rend les arguments (complétés, HTML nettoyé) d'une action valide, sinon None."""
    schema = _SCHEMAS.get(nom)
    if schema is None or not isinstance(args, dict) or not _conforme(args, schema):
        return None
    args = {**_DEFAUTS.get(nom, {}), **args}
    if nom in ('ajouter', 'remplacer'):
        propre = nettoyage.nettoyer_html(args['html'])
        if not propre.texte.strip() or not propre.medias <= medias_du_site:
            return None
        args['html'] = propre.texte
    elif nom == 'modifier_style':
        for prop, val in args['styles'].items():
            if not nettoyage.nettoyer_style(f'{prop}: {val}').texte:
                return None
    elif nom == 'modifier_attributs':
        for attr, val in args['attributs'].items():
            if val is not None and attr in ('href', 'src', 'poster') \
                    and nettoyage.url_permise(val, attr) is None:
                return None
            if val is not None and attr == 'target' and val not in ('_blank', '_self'):
                return None
        if args['attributs'].get('src', '') and args['attributs']['src'].lower().startswith('media:') \
                and args['attributs']['src'].lower()[6:] not in medias_du_site:
            return None
    elif nom == 'inserer_media':
        if args['media_id'] not in medias_du_site:
            return None
    elif nom == 'meta':
        if not args:
            return None
    elif nom == 'deplacer' and args['cible'] == args['vers']:
        return None
    return args


# ── Requête ──────────────────────────────────────────────────────────────────────

def _texte(v, maxi=None) -> bool:
    return isinstance(v, str) and (maxi is None or len(v) <= maxi)


def valider(corps) -> tuple[list, dict]:
    if not isinstance(corps, dict):
        raise RequeteInvalide('Le corps de la requête doit être un objet JSON.')
    messages, contexte = corps.get('messages'), corps.get('contexte')
    if not isinstance(messages, list) or not messages:
        raise RequeteInvalide('« messages » doit être une liste non vide.')
    if len(messages) > MAX_MESSAGES:
        raise RequeteInvalide(f'Conversation trop longue ({MAX_MESSAGES} messages au plus) : '
                              'recommencez une nouvelle demande.')
    total = 0
    for m in messages:
        if not isinstance(m, dict) or m.get('role') not in ('user', 'assistant', 'tool'):
            raise RequeteInvalide('Chaque message doit avoir un rôle « user », « assistant » ou « tool ».')
        contenu = m.get('content')
        if contenu is not None and not isinstance(contenu, str):
            raise RequeteInvalide('Le contenu d’un message doit être un texte ou null.')
        total += len(contenu or '')
        if m['role'] == 'tool' and not _texte(m.get('tool_call_id'), 100):
            raise RequeteInvalide('Un message « tool » doit porter « tool_call_id ».')
        appels = m.get('tool_calls')
        if appels is not None:
            if m['role'] != 'assistant' or not isinstance(appels, list) or len(appels) > 8:
                raise RequeteInvalide('« tool_calls » n’est permis que dans un message « assistant ».')
            for a in appels:
                if not (isinstance(a, dict) and _texte(a.get('id'), 100) and _texte(a.get('name'), 40)
                        and isinstance(a.get('arguments'), dict)):
                    raise RequeteInvalide('Action précédente mal formée (id, name, arguments).')
                total += len(json.dumps(a['arguments'], ensure_ascii=False))
    if total > MAX_CARACTERES:
        raise RequeteInvalide(f'Conversation trop longue ({MAX_CARACTERES} caractères au plus) : '
                              'recommencez une nouvelle demande.')
    if not isinstance(contexte, dict):
        raise RequeteInvalide('« contexte » doit être un objet.')
    if not _texte(contexte.get('page'), 80) or not _texte(contexte.get('html'), MAX_HTML_CONTEXTE):
        raise RequeteInvalide(f'« contexte.page » et « contexte.html » ({MAX_HTML_CONTEXTE} caractères au plus) '
                              'sont requis.')
    sel = contexte.get('selection')
    if sel is not None and not _texte(sel, 100):
        raise RequeteInvalide('« contexte.selection » doit être un id ou null.')
    medias = contexte.get('medias', [])
    if not isinstance(medias, list) or len(medias) > MAX_MEDIAS or not all(
            isinstance(x, dict) and _texte(x.get('id'), 36) and _texte(x.get('nom'), 255) and _texte(x.get('mime'), 40)
            for x in medias):
        raise RequeteInvalide(f'« contexte.medias » : {MAX_MEDIAS} médias au plus, chacun avec id, nom et mime.')
    return messages, contexte


def messages_modele(messages: list, contexte: dict) -> list:
    medias = '\n'.join(f'- {m["id"]} : {m["nom"]} ({m["mime"]})' for m in contexte.get('medias', [])) or '(aucun)'
    situation = (f'Page courante : {contexte["page"]}\n'
                 f'Composant sélectionné : {contexte.get("selection") or "aucun"}\n'
                 f'Médias du site :\n{medias}\n\nHTML de la page :\n{contexte["html"]}')
    out = [{'role': 'system', 'content': INVITE}, {'role': 'system', 'content': situation}]
    for m in messages:
        if m['role'] == 'assistant':
            msg = {'role': 'assistant', 'content': m.get('content')}
            if m.get('tool_calls'):
                msg['tool_calls'] = [{'id': a['id'], 'type': 'function',
                                      'function': {'name': a['name'],
                                                   'arguments': json.dumps(a['arguments'], ensure_ascii=False)}}
                                     for a in m['tool_calls']]
            out.append(msg)
        elif m['role'] == 'tool':
            out.append({'role': 'tool', 'tool_call_id': m['tool_call_id'], 'content': m.get('content') or ''})
        else:
            out.append({'role': 'user', 'content': m.get('content') or ''})
    return out


def repondre(corps, *, user_token: str, medias_du_site: set[str]) -> dict:
    """Un tour de l'assistant. Lève `RequeteInvalide` ou `lab_ai.LabAIError`."""
    messages, contexte = valider(corps)
    reponse = lab_ai.chat(messages_modele(messages, contexte), tools=OUTILS, user_token=user_token,
                          max_tokens=2048, temperature=0.2)
    gardees, retirees = [], []
    for appel in reponse['tool_calls']:
        args = verifier_action(appel['name'], appel['arguments'], medias_du_site)
        if args is None:
            retirees.append(appel['name'])
        else:
            gardees.append({'id': appel['id'] or f'appel-{len(gardees) + 1}', 'name': appel['name'],
                            'arguments': args})
    contenu = reponse['content']
    if retirees:
        phrase = ('Une action proposée était invalide et a été ignorée'
                  if len(retirees) == 1 else f'{len(retirees)} actions proposées étaient invalides et ont été ignorées')
        noms = ', '.join(sorted(set(n if isinstance(n, str) and len(n) <= 40 else '?' for n in retirees)))
        contenu = f'{contenu}\n\n({phrase} : {noms}.)' if contenu else f'({phrase} : {noms}.)'
    finish = 'tool_calls' if gardees else ('stop' if reponse['finish_reason'] == 'tool_calls'
                                          else reponse['finish_reason'])
    return {'content': contenu, 'tool_calls': gardees, 'finish_reason': finish}
