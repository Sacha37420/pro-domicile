/**
 * `contexte.html` envoyé à l'assistant (contrat I3) : le HTML de la page ouverte, où chaque
 * composant porte son id d'éditeur (`id="…"`), pour que l'assistant puisse le désigner comme
 * `cible`. Au plus 30 000 caractères : au-delà, on retire d'abord les styles en ligne, puis on
 * raccourcit les textes, puis on coupe (un commentaire final le signale).
 *
 * Sans Angular : testé sous Node (`contexte.spec.ts`). Le port GrapesJS construit l'arbre `Noeud`.
 */
import { echapper } from './medias';

export interface Noeud {
  tag: string;
  id: string;
  attrs: Record<string, string>;
  enfants: (Noeud | string)[];
}

export const MAX_CONTEXTE = 30000;
const VIDES = new Set(['img', 'br', 'hr', 'source', 'track']);

interface Options {
  sansStyle?: boolean;
  texteMax?: number;
}

function texte(t: string, max?: number): string {
  const court = max !== undefined && t.length > max ? `${t.slice(0, max)}…` : t;
  return echapper(court);
}

export function serialiser(n: Noeud | string, opts: Options = {}): string {
  if (typeof n === 'string') return texte(n, opts.texteMax);
  const attrs: string[] = [`id="${echapper(n.id)}"`];
  for (const [k, v] of Object.entries(n.attrs)) {
    if (k === 'id' || (opts.sansStyle && (k === 'style' || k === 'srcset'))) continue;
    attrs.push(v === '' ? k : `${k}="${echapper(opts.texteMax !== undefined && v.length > 200 ? v.slice(0, 200) + '…' : v)}"`);
  }
  const ouv = `<${n.tag} ${attrs.join(' ')}>`;
  if (VIDES.has(n.tag)) return ouv;
  return `${ouv}${n.enfants.map(e => serialiser(e, opts)).join('')}</${n.tag}>`;
}

export function contexteHtml(racines: readonly (Noeud | string)[], max = MAX_CONTEXTE): string {
  const essais: Options[] = [{}, { sansStyle: true }, { sansStyle: true, texteMax: 80 }, { sansStyle: true, texteMax: 20 }];
  let html = '';
  for (const o of essais) {
    html = racines.map(r => serialiser(r, o)).join('\n');
    if (html.length <= max) return html;
  }
  const note = `\n<!-- page tronquée : ${html.length} caractères au total -->`;
  let coupe = html.slice(0, Math.max(0, max - note.length));
  // Ne pas finir au milieu d'une balise.
  const lt = coupe.lastIndexOf('<');
  if (lt > coupe.lastIndexOf('>')) coupe = coupe.slice(0, lt);
  return coupe + note;
}
