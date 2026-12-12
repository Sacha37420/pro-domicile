/**
 * Exécuteur des outils de l'assistant (contrat I3) : liste fermée, arguments vérifiés, tout HTML
 * nettoyé (I4) avant d'entrer dans l'éditeur. L'éditeur est vu à travers `PortEditeur` : GrapesJS
 * dans le navigateur (`editeur/port-grapes.ts`), un faux éditeur dans les tests (`outils.spec.ts`).
 *
 * Chaque appel rend `{ok, erreur?, id?}` — c'est le `content` (JSON) du message `role: "tool"`
 * renvoyé à l'assistant. Une erreur n'arrête pas les appels suivants de la même réponse.
 */
import { MediaInfo, echapper, htmlMedia } from './medias';
import { Nettoyeur, declarationPermise, iframePermise, urlPermise } from './nettoyage';

export type Position = 'avant' | 'apres' | 'debut' | 'fin';
export type Ecran = 'tous' | 'tablette' | 'mobile';

export interface AppelOutil {
  id: string;
  name: string;
  arguments: Record<string, unknown> | string;
}

export interface ResultatOutil {
  ok: boolean;
  erreur?: string;
  id?: string;
}

export interface MetaPage {
  titre?: string;
  description?: string;
  langue?: string;
}

/** Erreur « métier » levée par le port : son message est rendu tel quel à l'assistant. */
export class ErreurOutil extends Error {}

/** Ce que l'exécuteur demande à l'éditeur. Toute méthode peut lever `ErreurOutil`. */
export interface PortEditeur {
  existe(id: string): boolean;
  /** Balise HTML du composant (`div`, `img`…), en minuscules. */
  balise(id: string): string;
  estRacine(id: string): boolean;
  /** `enfant` est-il `parent` lui-même ou l'un de ses descendants ? */
  contient(parent: string, enfant: string): boolean;
  /** Insère un fragment déjà nettoyé ; rend l'id du premier composant inséré. */
  inserer(html: string, cible: string | null, position: Position): string | null;
  remplacer(cible: string, html: string): string | null;
  texte(cible: string, texte: string): void;
  styler(cible: string, styles: Record<string, string | null>, ecran: Ecran): void;
  attribuer(cible: string, attributs: Record<string, string | null>): void;
  deplacer(cible: string, vers: string, position: Position): void;
  supprimer(cible: string): void;
  pages(): string[];
  creerPage(chemin: string, titre: string): void;
  ouvrirPage(chemin: string): void;
  titrerPage(chemin: string, titre: string): void;
  meta(meta: MetaPage): void;
  media(id: string): MediaInfo | null;
}

export const OUTILS = [
  'ajouter', 'remplacer', 'modifier_texte', 'modifier_style', 'modifier_attributs',
  'deplacer', 'supprimer', 'inserer_media', 'page', 'meta',
] as const;

export const ATTRIBUTS_MODIFIABLES = [
  'href', 'src', 'alt', 'title', 'target', 'rel', 'width', 'height', 'controls', 'autoplay',
  'muted', 'loop', 'poster', 'class',
] as const;

const BOOLEENS = new Set(['controls', 'autoplay', 'muted', 'loop']);
const VIDES = new Set(['img', 'br', 'hr', 'source', 'track', 'iframe', 'video', 'audio']);
const POSITIONS: readonly Position[] = ['avant', 'apres', 'debut', 'fin'];
const ECRANS: readonly Ecran[] = ['tous', 'tablette', 'mobile'];
export const MAX_PAGES = 30;
export const RE_CHEMIN = /^(?:index|[a-z0-9][a-z0-9-]{0,59})\.html$/;
const RE_LANGUE = /^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})?$/;

function args(appel: AppelOutil): Record<string, unknown> {
  const a = appel.arguments;
  if (typeof a === 'string') {
    try {
      const v = JSON.parse(a);
      return v && typeof v === 'object' && !Array.isArray(v) ? v : {};
    } catch {
      return {};
    }
  }
  return a && typeof a === 'object' && !Array.isArray(a) ? a : {};
}

function chaine(a: Record<string, unknown>, cle: string): string | null {
  const v = a[cle];
  return typeof v === 'string' ? v : null;
}

function ko(erreur: string): ResultatOutil {
  return { ok: false, erreur };
}

function verifierCible(port: PortEditeur, cible: unknown, nom = 'cible'): string {
  if (typeof cible !== 'string' || !cible) throw new ErreurOutil(`Argument « ${nom} » manquant.`);
  if (!port.existe(cible)) throw new ErreurOutil(`Cible inconnue : « ${cible} » n'existe pas dans la page ouverte.`);
  return cible;
}

function verifierPosition(p: unknown, defaut: Position = 'fin'): Position {
  if (p === undefined || p === null) return defaut;
  if (typeof p !== 'string' || !POSITIONS.includes(p as Position)) {
    throw new ErreurOutil('Position invalide : avant, apres, debut ou fin.');
  }
  return p as Position;
}

function fragmentNettoye(nettoyeur: Nettoyeur, html: unknown): string {
  if (typeof html !== 'string' || !html.trim()) throw new ErreurOutil('Argument « html » manquant.');
  if (html.length > 30000) throw new ErreurOutil('Fragment trop long (30 000 caractères au plus).');
  const propre = nettoyeur.html(html).html.trim();
  if (!propre) throw new ErreurOutil('Le fragment est vide une fois nettoyé (balises ou attributs non permis).');
  return propre;
}

function verifierInsertion(port: PortEditeur, cible: string | null, position: Position): void {
  if (cible === null) return;
  if ((position === 'avant' || position === 'apres') && port.estRacine(cible)) {
    throw new ErreurOutil('On ne peut pas insérer avant ou après la page elle-même : utilisez debut ou fin.');
  }
  if ((position === 'debut' || position === 'fin') && VIDES.has(port.balise(cible))) {
    throw new ErreurOutil(`Un élément <${port.balise(cible)}> ne peut rien contenir : utilisez avant ou apres.`);
  }
}

/** Exécute un appel d'outil. Ne lève jamais : toute erreur devient `{ok: false, erreur}`. */
export function executerOutil(port: PortEditeur, nettoyeur: Nettoyeur, appel: AppelOutil): ResultatOutil {
  try {
    return executer(port, nettoyeur, appel);
  } catch (e) {
    if (e instanceof ErreurOutil) return ko(e.message);
    return ko("L'éditeur a refusé cette action.");
  }
}

/** Exécute dans l'ordre tous les appels d'une réponse (un résultat par appel). */
export function executerReponse(port: PortEditeur, nettoyeur: Nettoyeur, appels: readonly AppelOutil[]): ResultatOutil[] {
  return appels.map(a => executerOutil(port, nettoyeur, a));
}

function executer(port: PortEditeur, nettoyeur: Nettoyeur, appel: AppelOutil): ResultatOutil {
  const a = args(appel);
  switch (appel.name) {
    case 'ajouter': {
      const cible = a['cible'] === null || a['cible'] === undefined ? null : verifierCible(port, a['cible']);
      const position = verifierPosition(a['position']);
      const html = fragmentNettoye(nettoyeur, a['html']);
      verifierInsertion(port, cible, position);
      const id = port.inserer(html, cible, position);
      return id ? { ok: true, id } : ko("Rien n'a été inséré.");
    }
    case 'remplacer': {
      const cible = verifierCible(port, a['cible']);
      if (port.estRacine(cible)) return ko('On ne peut pas remplacer la page entière : supprimez ou modifiez ses éléments.');
      const html = fragmentNettoye(nettoyeur, a['html']);
      const id = port.remplacer(cible, html);
      return id ? { ok: true, id } : ko("Rien n'a été inséré.");
    }
    case 'modifier_texte': {
      const cible = verifierCible(port, a['cible']);
      const texte = chaine(a, 'texte');
      if (texte === null) return ko('Argument « texte » manquant.');
      if (texte.length > 10000) return ko('Texte trop long (10 000 caractères au plus).');
      if (VIDES.has(port.balise(cible)) || port.estRacine(cible)) return ko(`Un élément <${port.balise(cible)}> n'a pas de texte.`);
      port.texte(cible, texte);
      return { ok: true, id: cible };
    }
    case 'modifier_style': {
      const cible = verifierCible(port, a['cible']);
      const ecran = (a['ecran'] ?? 'tous') as Ecran;
      if (!ECRANS.includes(ecran)) return ko('Écran invalide : tous, tablette ou mobile.');
      const styles = a['styles'];
      if (!styles || typeof styles !== 'object' || Array.isArray(styles)) return ko('Argument « styles » manquant.');
      const propres: Record<string, string | null> = {};
      const refuses: string[] = [];
      for (const [prop, val] of Object.entries(styles as Record<string, unknown>)) {
        const p = prop.trim().toLowerCase();
        if (val === null || val === '') {
          if (/^-{0,2}[a-z][a-z0-9-]*$/.test(p)) propres[p] = null;
          else refuses.push(prop);
          continue;
        }
        if (typeof val !== 'string' && typeof val !== 'number') { refuses.push(prop); continue; }
        const d = declarationPermise(p, String(val));
        if (d) propres[p] = d.slice(p.length + 1);
        else refuses.push(prop);
      }
      if (refuses.length) return ko(`Styles refusés : ${refuses.join(', ')} (valeur ou url() non permise).`);
      if (!Object.keys(propres).length) return ko('Aucun style à appliquer.');
      port.styler(cible, propres, ecran);
      return { ok: true, id: cible };
    }
    case 'modifier_attributs': {
      const cible = verifierCible(port, a['cible']);
      const attrs = a['attributs'];
      if (!attrs || typeof attrs !== 'object' || Array.isArray(attrs)) return ko('Argument « attributs » manquant.');
      const tag = port.balise(cible);
      const propres: Record<string, string | null> = {};
      for (const [nomBrut, val] of Object.entries(attrs as Record<string, unknown>)) {
        const nom = nomBrut.toLowerCase();
        if (!(ATTRIBUTS_MODIFIABLES as readonly string[]).includes(nom)) {
          return ko(`Attribut non permis : « ${nomBrut} ». Permis : ${ATTRIBUTS_MODIFIABLES.join(', ')}.`);
        }
        if (val === null || val === false) { propres[nom] = null; continue; }
        if (BOOLEENS.has(nom)) {
          if (val === true || val === '' || val === 'true' || val === nom) propres[nom] = '';
          else if (val === 'false') propres[nom] = null;
          else return ko(`« ${nom} » attend vrai ou faux.`);
          continue;
        }
        if (typeof val !== 'string' && typeof val !== 'number') return ko(`Valeur invalide pour « ${nom} ».`);
        const v = String(val).trim();
        if (v.length > 2000) return ko(`Valeur trop longue pour « ${nom} ».`);
        if (nom === 'href' || nom === 'src' || nom === 'poster') {
          const ok = tag === 'iframe' && nom === 'src' ? iframePermise(v) : urlPermise(v, nom);
          if (!ok) return ko(`Adresse non permise pour « ${nom} » (https:, mailto:, tel:, #…, relative, ou media:<id>).`);
        } else if (nom === 'target') {
          if (!['_blank', '_self'].includes(v)) return ko('« target » : _blank ou _self.');
        } else if (nom === 'width' || nom === 'height') {
          if (!/^\d{1,5}(?:px|%)?$/.test(v)) return ko(`« ${nom} » attend un nombre (px ou %).`);
        } else if (nom === 'class') {
          if (!/^[A-Za-z0-9_ -]*$/.test(v)) return ko('« class » : lettres, chiffres, tirets et espaces seulement.');
        } else if (/[<>]/.test(v)) {
          return ko(`Valeur invalide pour « ${nom} ».`);
        }
        propres[nom] = v;
      }
      if (propres['target'] === '_blank') {
        const rel = (propres['rel'] ?? '').split(/\s+/).filter(Boolean);
        if (!rel.includes('noopener')) propres['rel'] = [...rel, 'noopener'].join(' ');
      }
      if (!Object.keys(propres).length) return ko('Aucun attribut à modifier.');
      port.attribuer(cible, propres);
      return { ok: true, id: cible };
    }
    case 'deplacer': {
      const cible = verifierCible(port, a['cible']);
      const vers = verifierCible(port, a['vers'], 'vers');
      const position = verifierPosition(a['position']);
      if (port.estRacine(cible)) return ko('On ne peut pas déplacer la page elle-même.');
      if (port.contient(cible, vers)) return ko('On ne peut pas déplacer un élément dans lui-même.');
      verifierInsertion(port, vers, position);
      port.deplacer(cible, vers, position);
      return { ok: true, id: cible };
    }
    case 'supprimer': {
      const cible = verifierCible(port, a['cible']);
      if (port.estRacine(cible)) return ko('On ne peut pas supprimer la page elle-même.');
      port.supprimer(cible);
      return { ok: true };
    }
    case 'inserer_media': {
      const mid = chaine(a, 'media_id');
      if (!mid) return ko('Argument « media_id » manquant.');
      const media = port.media(mid);
      if (!media) return ko(`Média inconnu : « ${mid} ». Choisissez-en un dans la liste des médias du site.`);
      const cible = a['cible'] === null || a['cible'] === undefined ? null : verifierCible(port, a['cible']);
      const position = verifierPosition(a['position']);
      const alt = chaine(a, 'alt');
      const brut = htmlMedia(media, alt);
      if (!brut) return ko(`Type de média non pris en charge : ${media.mime}.`);
      const html = fragmentNettoye(nettoyeur, brut);
      verifierInsertion(port, cible, position);
      const id = port.inserer(html, cible, position);
      return id ? { ok: true, id } : ko("Rien n'a été inséré.");
    }
    case 'page': {
      const action = chaine(a, 'action');
      const chemin = chaine(a, 'chemin');
      if (!chemin || !RE_CHEMIN.test(chemin)) {
        return ko('Chemin invalide : « index.html » ou « nom-en-minuscules.html ».');
      }
      const titre = chaine(a, 'titre');
      if (titre !== null && (titre.trim() === '' || titre.length > 120)) return ko('Titre : 1 à 120 caractères.');
      const pages = port.pages();
      if (action === 'creer') {
        if (pages.includes(chemin)) return ko(`La page « ${chemin} » existe déjà.`);
        if (pages.length >= MAX_PAGES) return ko(`Un site a au plus ${MAX_PAGES} pages.`);
        port.creerPage(chemin, titre?.trim() || chemin.replace(/\.html$/, ''));
        return { ok: true, id: chemin };
      }
      if (!pages.includes(chemin)) return ko(`Page inconnue : « ${chemin} ».`);
      if (action === 'ouvrir') {
        port.ouvrirPage(chemin);
        return { ok: true, id: chemin };
      }
      if (action === 'renommer') {
        if (!titre) return ko('« renommer » change le titre de la page : argument « titre » manquant.');
        port.titrerPage(chemin, titre.trim());
        return { ok: true, id: chemin };
      }
      return ko('Action invalide : creer, ouvrir ou renommer.');
    }
    case 'meta': {
      const meta: MetaPage = {};
      const titre = a['titre'];
      const description = a['description'];
      const langue = a['langue'];
      if (titre !== undefined && titre !== null) {
        if (typeof titre !== 'string' || !titre.trim() || titre.length > 120) return ko('Titre : 1 à 120 caractères.');
        meta.titre = titre.trim();
      }
      if (description !== undefined && description !== null) {
        if (typeof description !== 'string' || description.length > 300) return ko('Description : 300 caractères au plus.');
        meta.description = description.trim();
      }
      if (langue !== undefined && langue !== null) {
        if (typeof langue !== 'string' || langue.length > 10 || !RE_LANGUE.test(langue)) return ko('Langue invalide (ex. « fr »).');
        meta.langue = langue;
      }
      if (!Object.keys(meta).length) return ko('Rien à modifier : titre, description ou langue.');
      port.meta(meta);
      return { ok: true };
    }
    default:
      return ko(`Outil inconnu : « ${appel.name} ».`);
  }
}

/** Texte brut sûr pour un composant texte (aucune balise ne passe). */
export function texteBrut(texte: string): string {
  return echapper(texte).replace(/\r?\n/g, '<br>');
}

/** Phrase courte décrivant un appel, pour la liste des actions de l'assistant. */
export function libelleAppel(appel: AppelOutil): string {
  const a = args(appel);
  const c = typeof a['cible'] === 'string' ? ` (${a['cible']})` : '';
  switch (appel.name) {
    case 'ajouter': return `Ajout d'un élément${c}`;
    case 'remplacer': return `Remplacement d'un élément${c}`;
    case 'modifier_texte': return `Texte modifié${c}`;
    case 'modifier_style': return `Style modifié${c}${a['ecran'] && a['ecran'] !== 'tous' ? ` — ${a['ecran']}` : ''}`;
    case 'modifier_attributs': return `Attributs modifiés${c}`;
    case 'deplacer': return `Élément déplacé${c}`;
    case 'supprimer': return `Élément supprimé${c}`;
    case 'inserer_media': return 'Média inséré';
    case 'page': return `Page ${a['action'] === 'creer' ? 'créée' : a['action'] === 'ouvrir' ? 'ouverte' : 'renommée'} : ${a['chemin'] ?? ''}`;
    case 'meta': return 'Titre ou description de la page modifiés';
    default: return `Action inconnue : ${appel.name}`;
  }
}
