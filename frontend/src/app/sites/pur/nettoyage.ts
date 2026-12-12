/**
 * Nettoyage du HTML et du CSS d'un site (contrat « pro-domicile-pages » I4).
 *
 * Même règle que le serveur (qui nettoie à l'enregistrement et à la publication) : ici, elle
 * s'applique à l'import, au collage et à chaque action de l'assistant, pour que rien de dangereux
 * n'entre jamais dans l'éditeur (le canevas de GrapesJS a la même origine que l'app).
 *
 * Sans Angular ni GrapesJS : testé sous Node avec jsdom (`nettoyage.spec.ts`). L'instance
 * DOMPurify est fournie par l'appelant (`DOMPurify(window)` dans le navigateur).
 */
import type { DOMPurify } from 'dompurify';

/** Balises gardées (I4). `iframe` : seulement vers YouTube ou Vimeo (voir `IFRAME_PREFIXES`). */
export const BALISES = [
  'section', 'header', 'footer', 'main', 'nav', 'article', 'aside', 'div', 'span', 'p',
  'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'strong', 'em', 'b', 'i', 'u', 's', 'small', 'mark',
  'blockquote', 'q', 'cite', 'code', 'pre', 'br', 'hr', 'ul', 'ol', 'li', 'dl', 'dt', 'dd',
  'figure', 'figcaption', 'table', 'thead', 'tbody', 'tfoot', 'tr', 'th', 'td', 'caption', 'a',
  'img', 'picture', 'source', 'video', 'audio', 'track', 'iframe',
] as const;

/** Attributs gardés (I4). `data-gjs-*` en plus, en brouillon seulement. Jamais `on*`. */
export const ATTRIBUTS = [
  'id', 'class', 'style', 'title', 'lang', 'dir', 'alt', 'href', 'src', 'srcset', 'sizes', 'width',
  'height', 'controls', 'autoplay', 'muted', 'loop', 'playsinline', 'poster', 'preload', 'target',
  'rel', 'colspan', 'rowspan', 'scope', 'allow', 'allowfullscreen', 'loading',
] as const;

export const IFRAME_PREFIXES = [
  'https://www.youtube-nocookie.com/embed/',
  'https://www.youtube.com/embed/',
  'https://player.vimeo.com/video/',
] as const;

const ATTRS_URL = new Set(['href', 'src', 'poster']);
const RE_UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
/** Blancs et caractères de contrôle qu'un navigateur ignore dans une URL (`java\tscript:`). */
function sansBlancs(v: string): string {
  let o = '';
  for (const ch of v) {
    const c = ch.codePointAt(0) ?? 0;
    if (c <= 0x20 || (c >= 0x7f && c <= 0x9f) || c === 0xa0 || c === 0x1680 || c === 0x180e
      || (c >= 0x2000 && c <= 0x200f) || c === 0x2028 || c === 0x2029 || c === 0x205f || c === 0x3000 || c === 0xfeff) continue;
    o += ch;
  }
  return o;
}

/**
 * Une URL est-elle permise pour cet attribut ? `https:`, `mailto:`, `tel:`, `#…`, relative sans
 * `..`, `media:<uuid>` ; `http:` pour `href` seulement. Tout le reste (`javascript:`, `data:`,
 * `blob:`, `//hôte`…) est refusé.
 */
export function urlPermise(valeur: string, attribut = 'src'): boolean {
  if (typeof valeur !== 'string') return false;
  const v = sansBlancs(valeur);
  if (v === '') return false;
  if (v.startsWith('#')) return true;
  const schema = /^([a-z][a-z0-9+.-]*):/i.exec(v);
  if (schema) {
    const s = schema[1].toLowerCase();
    if (s === 'media') return RE_UUID.test(v.slice(6));
    if (s === 'https' || s === 'mailto' || s === 'tel') return !v.includes('\\');
    if (s === 'http') return attribut === 'href' && !v.includes('\\');
    return false;
  }
  // Relative : ni « // » (autre hôte), ni « \ », ni remontée, même encodée.
  if (v.startsWith('//') || v.includes('\\')) return false;
  let decodee = v;
  try { decodee = decodeURIComponent(v); } catch { return false; }
  if (decodee.includes('..') || v.includes('..') || decodee.includes('\\') || /^[a-z][a-z0-9+.-]*:/i.test(decodee)) return false;
  return true;
}

/** `srcset` : chaque candidat doit avoir une URL permise. */
export function srcsetPermis(valeur: string): boolean {
  const candidats = valeur.split(',').map(c => c.trim()).filter(Boolean);
  return candidats.length > 0 && candidats.every(c => urlPermise(c.split(/\s+/)[0], 'src'));
}

export function iframePermise(src: string): boolean {
  const v = sansBlancs(src ?? '');
  return urlPermise(v, 'src') && IFRAME_PREFIXES.some(p => v.startsWith(p)) && !v.includes('..');
}

// ─── CSS ────────────────────────────────────────────────────────────────────

/** Décode les échappements CSS (`\75 rl(` = `url(`) pour juger ce que verra le navigateur. */
export function desechapperCss(texte: string): string {
  return texte.replace(/\\([0-9a-f]{1,6})\s?|\\([\s\S])/gi, (_m, hex: string | undefined, c: string | undefined) => {
    if (hex) {
      const n = parseInt(hex, 16);
      return n > 0 && n <= 0x10ffff ? String.fromCodePoint(n) : String.fromCharCode(0xfffd);
    }
    return c === '\n' ? '' : (c ?? '');
  });
}

/** Retire les commentaires `/* … *\/` hors des chaînes. */
function sansCommentaires(css: string): string {
  let out = '';
  let i = 0;
  let quote: string | null = null;
  while (i < css.length) {
    const c = css[i];
    if (quote) {
      out += c;
      if (c === '\\' && i + 1 < css.length) { out += css[i + 1]; i += 2; continue; }
      if (c === quote) quote = null;
      i++;
      continue;
    }
    if (c === '"' || c === "'") { quote = c; out += c; i++; continue; }
    if (c === '/' && css[i + 1] === '*') {
      const fin = css.indexOf('*/', i + 2);
      // Supprimé sans espace (même règle que le serveur) : « expr/**/ession( » reste repérable.
      i = fin < 0 ? css.length : fin + 2;
      continue;
    }
    out += c;
    i++;
  }
  return out;
}

/**
 * Découpe `texte` sur `sep` au niveau 0 (hors chaînes, parenthèses et accolades).
 */
function decouper(texte: string, sep: string): string[] {
  const parts: string[] = [];
  let cur = '';
  let prof = 0;
  let quote: string | null = null;
  for (let i = 0; i < texte.length; i++) {
    const c = texte[i];
    if (quote) {
      cur += c;
      if (c === '\\' && i + 1 < texte.length) { cur += texte[++i]; continue; }
      if (c === quote) quote = null;
      continue;
    }
    if (c === '"' || c === "'") { quote = c; cur += c; continue; }
    if (c === '(' || c === '{' || c === '[') prof++;
    if ((c === ')' || c === '}' || c === ']') && prof > 0) prof--;
    if (c === sep && prof === 0) { parts.push(cur); cur = ''; continue; }
    cur += c;
  }
  parts.push(cur);
  return parts;
}

const RE_PROPRIETE = /^-{0,2}[a-z][a-z0-9-]*$/i;
const MOTS_INTERDITS = ['expression(', '-moz-binding', 'javascript:', 'vbscript:', '@import', '</', '<!--', 'image-set(', '-webkit-image-set(', 'image(', 'element(', 'src(', 'paint('];

/**
 * Une déclaration CSS `propriété: valeur` est-elle gardée ? Rend la déclaration normalisée, ou
 * `null` si elle est retirée (I4 : `expression(`, `behavior`, `-moz-binding`, `url()` non permis…).
 */
export function declarationPermise(propriete: string, valeur: string): string | null {
  const p = propriete.trim();
  const v = valeur.trim();
  if (!RE_PROPRIETE.test(p) || v === '' || v.length > 2000) return null;
  if (/[<>]/.test(v) || /[{};]/.test(desechapperCss(v).replace(/(["'])(?:\\.|(?!\1).)*\1/g, ''))) return null;
  const brut = desechapperCss(`${p}:${v}`).toLowerCase().replace(/\s+/g, '');
  if (MOTS_INTERDITS.some(m => brut.includes(m))) return null;
  if (p.toLowerCase() === 'behavior' || p.toLowerCase() === '-moz-binding') return null;
  // Chaque url(…) doit désigner une URL permise ; une url() dans une valeur échappée est refusée.
  const vDec = desechapperCss(v);
  if (/url\s*\(/i.test(vDec)) {
    if (v.includes('\\')) return null;
    const re = /url\s*\(\s*(?:"([^"]*)"|'([^']*)'|([^)\s]*))\s*\)/gi;
    let nb = 0;
    let m: RegExpExecArray | null;
    while ((m = re.exec(vDec))) {
      nb++;
      if (!urlPermise(m[1] ?? m[2] ?? m[3] ?? '', 'src')) return null;
    }
    const total = (vDec.match(/url\s*\(/gi) ?? []).length;
    if (nb !== total) return null;
  }
  return `${p}:${v}`;
}

/** Contenu d'un attribut `style` : chaque déclaration filtrée ; rend `''` si rien ne reste. */
export function filtrerDeclarations(texte: string, retire: string[] = []): string {
  const gardees: string[] = [];
  for (const brut of decouper(sansCommentaires(texte), ';')) {
    if (!brut.trim()) continue;
    const i = brut.indexOf(':');
    const decl = i > 0 ? declarationPermise(brut.slice(0, i), brut.slice(i + 1)) : null;
    if (decl) gardees.push(decl);
    else retire.push(`css:${brut.trim().slice(0, 60)}`);
  }
  return gardees.join(';');
}

const AT_REGLES_BLOC = new Set(['media', 'supports']);
const AT_REGLES_KEYFRAMES = new Set(['keyframes', '-webkit-keyframes']);

/**
 * Feuille de style d'une page : retire `@import`, `@charset` (et toute autre règle @ que `@media`,
 * `@supports`, `@font-face`, `@keyframes`), et dans chaque règle les déclarations refusées.
 * Un sélecteur qui contient `<` est retiré (il fermerait la balise `<style>` à la publication).
 */
export function filtrerCss(css: string, retire: string[] = []): string {
  return reglesFiltrees(sansCommentaires(css ?? ''), retire, 0);
}

function reglesFiltrees(texte: string, retire: string[], profondeur: number): string {
  const out: string[] = [];
  let i = 0;
  let debut = 0;
  let quote: string | null = null;
  let prof = 0;
  while (i < texte.length) {
    const c = texte[i];
    if (quote) {
      if (c === '\\') { i += 2; continue; }
      if (c === quote) quote = null;
      i++;
      continue;
    }
    if (c === '"' || c === "'") { quote = c; i++; continue; }
    if (c === '(') prof++;
    else if (c === ')' && prof > 0) prof--;
    else if (c === ';' && prof === 0) {
      // Instruction sans bloc (@import, @charset…) : toujours retirée.
      const instr = texte.slice(debut, i).trim();
      if (instr) retire.push(`css:${instr.slice(0, 60)}`);
      debut = i + 1;
    } else if (c === '{' && prof === 0) {
      const prelude = texte.slice(debut, i).trim();
      const fin = finDeBloc(texte, i + 1);
      const corps = texte.slice(i + 1, fin);
      i = fin + 1;
      debut = i;
      const regle = regleFiltree(prelude, corps, retire, profondeur);
      if (regle) out.push(regle);
      continue;
    } else if (c === '}' && prof === 0) {
      // Accolade orpheline : ignorée.
      debut = i + 1;
    }
    i++;
  }
  const reste = texte.slice(debut).trim();
  if (reste) retire.push(`css:${reste.slice(0, 60)}`);
  return out.join('\n');
}

/** Indice de l'accolade fermante correspondant à un bloc ouvert juste avant `depart`. */
function finDeBloc(texte: string, depart: number): number {
  let prof = 1;
  let quote: string | null = null;
  for (let i = depart; i < texte.length; i++) {
    const c = texte[i];
    if (quote) {
      if (c === '\\') { i++; continue; }
      if (c === quote) quote = null;
      continue;
    }
    if (c === '"' || c === "'") { quote = c; continue; }
    if (c === '{') prof++;
    else if (c === '}' && --prof === 0) return i;
  }
  return texte.length;
}

function regleFiltree(prelude: string, corps: string, retire: string[], profondeur: number): string | null {
  if (!prelude || prelude.includes('<') || prelude.length > 1000) {
    retire.push(`css:${prelude.slice(0, 60) || '{…}'}`);
    return null;
  }
  const preludeDec = desechapperCss(prelude).toLowerCase();
  if (MOTS_INTERDITS.some(m => preludeDec.replace(/\s+/g, '').includes(m))) {
    retire.push(`css:${prelude.slice(0, 60)}`);
    return null;
  }
  if (prelude.startsWith('@')) {
    const nom = (/^@([a-z-]+)/i.exec(prelude)?.[1] ?? '').toLowerCase();
    if (AT_REGLES_BLOC.has(nom) && profondeur < 4) {
      const interieur = reglesFiltrees(corps, retire, profondeur + 1);
      return interieur ? `${prelude}{${interieur}}` : null;
    }
    if (AT_REGLES_KEYFRAMES.has(nom) && profondeur < 4) {
      const etapes = reglesFiltrees(corps, retire, profondeur + 1);
      return etapes ? `${prelude}{${etapes}}` : null;
    }
    if (nom === 'font-face') {
      const decl = filtrerDeclarations(corps, retire);
      return decl ? `${prelude}{${decl}}` : null;
    }
    retire.push(`css:@${nom}`);
    return null;
  }
  const decl = filtrerDeclarations(corps, retire);
  return `${prelude}{${decl}}`;
}

// ─── HTML ───────────────────────────────────────────────────────────────────

export interface Nettoye {
  html: string;
  /** Ce qui a été retiré : `<balise>`, `attribut`, `css:…` (pour le dire à l'utilisateur). */
  retire: string[];
}

export interface Nettoyeur {
  /** Fragment HTML (corps d'une page, ou morceau inséré). `brouillon` garde les `data-gjs-*`. */
  html(fragment: string, brouillon?: boolean): Nettoye;
  css(feuille: string): { css: string; retire: string[] };
  declarations(texte: string): string;
}

/**
 * Nettoyeur lié à une instance DOMPurify. Une instance par nettoyeur : les crochets (hooks)
 * posés ici ne touchent aucun autre usage de DOMPurify.
 */
export function creerNettoyeur(purify: DOMPurify): Nettoyeur {
  let brouillon = true;
  let retireCss: string[] = [];

  purify.addHook('uponSanitizeAttribute', (node, data) => {
    const nom = data.attrName;
    const tag = (node as Element).nodeName.toLowerCase();
    if (nom.startsWith('data-gjs-')) {
      if (brouillon && /^data-gjs-[a-z0-9-]+$/.test(nom)) data.forceKeepAttr = true;
      else data.keepAttr = false;
      return;
    }
    if (nom.startsWith('on')) { data.keepAttr = false; return; }
    if (ATTRS_URL.has(nom)) {
      const ok = tag === 'iframe' && nom === 'src' ? iframePermise(data.attrValue) : urlPermise(data.attrValue, nom);
      if (!ok) data.keepAttr = false;
      return;
    }
    if (nom === 'srcset') {
      if (!srcsetPermis(data.attrValue)) data.keepAttr = false;
      return;
    }
    if (nom === 'style') {
      const filtre = filtrerDeclarations(data.attrValue, retireCss);
      if (filtre) data.attrValue = filtre;
      else data.keepAttr = false;
    }
  });

  purify.addHook('afterSanitizeAttributes', node => {
    const el = node as Element;
    if (el.nodeType !== 1) return;
    const tag = el.nodeName.toLowerCase();
    if (tag === 'iframe' && !el.getAttribute('src')) {
      el.parentNode?.removeChild(el);
      retireCss.push('<iframe>');
      return;
    }
    if (el.getAttribute('target') === '_blank') {
      const rel = (el.getAttribute('rel') ?? '').split(/\s+/).filter(Boolean);
      if (!rel.includes('noopener')) el.setAttribute('rel', [...rel, 'noopener'].join(' '));
    }
  });

  const config = {
    ALLOWED_TAGS: [...BALISES, 'button'],
    ALLOWED_ATTR: [...ATTRIBUTS],
    ALLOW_DATA_ATTR: false,
    ALLOW_ARIA_ATTR: false,
    ALLOW_UNKNOWN_PROTOCOLS: false,
    ADD_DATA_URI_TAGS: [] as string[],
    ALLOWED_URI_REGEXP: /^(?:(?:https?|mailto|tel|media):|[^a-z]|[a-z+.-]+(?:[^a-z+.\-:]|$))/i,
    // Un <style> ou <link> en tête resterait sinon dans <head>, hors du nettoyage et du compte rendu.
    FORCE_BODY: true,
    RETURN_DOM_FRAGMENT: true as const,
  };

  function html(fragment: string, enBrouillon = true): Nettoye {
    brouillon = enBrouillon;
    retireCss = [];
    const frag = purify.sanitize(String(fragment ?? ''), config) as DocumentFragment;
    const retire: string[] = [];
    for (const r of purify.removed) {
      if ('attribute' in r && r.attribute) retire.push(r.attribute.name);
      else if ('element' in r && r.element && r.element.nodeType === 1) {
        const tag = r.element.nodeName.toLowerCase();
        if (!['body', 'html', 'head', 'remove'].includes(tag)) retire.push(`<${tag}>`);
      }
    }
    // <button> de l'éditeur ⇒ <a class="bouton"> (contenu et attributs déjà nettoyés).
    const doc = frag.ownerDocument as Document;
    const boutons = Array.from(frag.querySelectorAll('button'));
    if (boutons.length) retire.push('<button>');
    for (const b of boutons) {
      const a = doc.createElement('a');
      for (const at of Array.from(b.attributes)) a.setAttribute(at.name, at.value);
      a.classList.add('bouton');
      while (b.firstChild) a.appendChild(b.firstChild);
      b.replaceWith(a);
    }
    const boite = doc.createElement('div');
    boite.appendChild(frag);
    return { html: boite.innerHTML, retire: [...new Set([...retire, ...retireCss])] };
  }

  return {
    html,
    css(feuille: string) {
      const retire: string[] = [];
      return { css: filtrerCss(feuille, retire), retire };
    },
    declarations(texte: string) {
      return filtrerDeclarations(texte);
    },
  };
}
