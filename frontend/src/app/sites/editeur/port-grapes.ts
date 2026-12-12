/**
 * GrapesJS vu par l'exécuteur d'outils (`pur/outils.ts`, contrat I3) et par l'enregistrement.
 *
 * Tout HTML qui arrive ici est déjà nettoyé (I4) et ses médias sont en `media:<uuid>` ; le port
 * les remplace par l'URL `blob:` chargée (affichage), et fait l'inverse à la lecture.
 */
import type { Component, Editor } from 'grapesjs';
import { Noeud } from '../pur/contexte';
import { MediaInfo, TableMedias } from '../pur/medias';
import { ATTRIBUTS, BALISES, Nettoyeur, urlPermise, iframePermise } from '../pur/nettoyage';
import { Ecran, ErreurOutil, MetaPage, PortEditeur, Position, texteBrut } from '../pur/outils';
import { MEDIA_ECRAN } from './config-grapes';

const BALISES_PERMISES = new Set<string>([...BALISES, 'body']);
const ATTRS_PERMIS = new Set<string>(ATTRIBUTS);
const ATTRS_URL = new Set(['href', 'src', 'poster']);

export interface HoteEditeur {
  editor: Editor;
  table: TableMedias;
  nettoyeur: Nettoyeur;
  medias(): MediaInfo[];
  metas: Map<string, MetaPage & { titre: string; description: string; langue: string }>;
}

export class PortGrapes implements PortEditeur {
  constructor(private h: HoteEditeur) {}

  private get ed(): Editor { return this.h.editor; }

  racine(): Component {
    return this.ed.Pages.getSelected()!.getMainComponent() as unknown as Component;
  }

  chemin(): string {
    return String(this.ed.Pages.getSelected()?.getId() ?? 'index.html');
  }

  trouver(id: string, depuis: Component = this.racine()): Component | null {
    if (depuis.getId() === id) return depuis;
    for (const c of depuis.components().models as Component[]) {
      const r = this.trouver(id, c);
      if (r) return r;
    }
    return null;
  }

  private comp(id: string): Component {
    const c = this.trouver(id);
    if (!c) throw new ErreurOutil(`Cible inconnue : « ${id} » n'existe pas dans la page ouverte.`);
    return c;
  }

  existe(id: string): boolean { return !!this.trouver(id); }
  balise(id: string): string {
    const c = this.comp(id);
    if (c.is('video') && c.get('provider') && c.get('provider') !== 'so') return 'iframe';
    return String(c.get('tagName') || 'div').toLowerCase();
  }
  estRacine(id: string): boolean { return this.racine().getId() === id; }
  contient(parent: string, enfant: string): boolean {
    const p = this.comp(parent);
    return !!this.trouver(enfant, p);
  }

  private premier(res: Component | Component[] | undefined | null): string | null {
    const liste = Array.isArray(res) ? res : res ? [res] : [];
    return liste.length ? liste[0].getId() : null;
  }

  inserer(html: string, cible: string | null, position: Position): string | null {
    const contenu = this.h.table.versBlob(html);
    if (cible === null) return this.premier(this.racine().append(contenu));
    const c = this.comp(cible);
    if (position === 'debut') return this.premier(c.append(contenu, { at: 0 }));
    if (position === 'fin') return this.premier(c.append(contenu));
    const parent = c.parent();
    if (!parent) throw new ErreurOutil('Cet élément n\'a pas de parent.');
    return this.premier(parent.append(contenu, { at: c.index() + (position === 'apres' ? 1 : 0) }));
  }

  remplacer(cible: string, html: string): string | null {
    return this.premier(this.comp(cible).replaceWith(this.h.table.versBlob(html)) as Component[]);
  }

  texte(cible: string, texte: string): void {
    this.comp(cible).components(texteBrut(texte));
  }

  styler(cible: string, styles: Record<string, string | null>, ecran: Ecran): void {
    const c = this.comp(cible);
    const aPoser: Record<string, string> = {};
    const aRetirer: string[] = [];
    for (const [p, v] of Object.entries(styles)) {
      if (v === null) aRetirer.push(p);
      else aPoser[p] = this.h.table.versBlob(v);
    }
    if (ecran === 'tous') {
      if (Object.keys(aPoser).length) c.addStyle(aPoser);
      for (const p of aRetirer) c.removeStyle(p);
      return;
    }
    const sel = `#${c.getId()}`;
    const opts = { atRuleType: 'media', atRuleParams: MEDIA_ECRAN[ecran] };
    const regle = this.ed.Css.getRule(sel, opts) ?? this.ed.Css.setRule(sel, {}, opts);
    if (Object.keys(aPoser).length) regle.addStyle(aPoser);
    for (const p of aRetirer) regle.removeStyle(p);
    c.addAttributes({ id: c.getId() });
  }

  attribuer(cible: string, attributs: Record<string, string | null>): void {
    const c = this.comp(cible);
    const retirer: string[] = [];
    const poser: Record<string, string> = {};
    for (const [nom, v] of Object.entries(attributs)) {
      if (v === null) { retirer.push(nom); continue; }
      const val = ATTRS_URL.has(nom) ? this.h.table.versBlob(v) : v;
      if (nom === 'class') { c.setClass(val.split(/\s+/).filter(Boolean)); continue; }
      if (nom === 'src' && c.is('image')) { c.set('src', val); continue; }
      poser[nom] = val;
    }
    if (Object.keys(poser).length) c.addAttributes(poser);
    if (retirer.includes('class')) c.setClass([]);
    const autres = retirer.filter(n => n !== 'class');
    if (autres.length) c.removeAttributes(autres);
  }

  deplacer(cible: string, vers: string, position: Position): void {
    const c = this.comp(cible);
    const v = this.comp(vers);
    if (position === 'debut') { c.move(v, { at: 0 }); return; }
    if (position === 'fin') { c.move(v, { at: v.components().length }); return; }
    const parent = v.parent();
    if (!parent) throw new ErreurOutil('Destination sans parent.');
    c.move(parent, { at: v.index() + (position === 'apres' ? 1 : 0) });
  }

  supprimer(cible: string): void {
    this.comp(cible).remove();
  }

  pages(): string[] {
    return this.ed.Pages.getAll().map(p => String(p.getId()));
  }

  creerPage(chemin: string, titre: string): void {
    this.ed.Pages.add({ id: chemin, name: titre, component: '' });
    this.h.metas.set(chemin, { titre, description: '', langue: 'fr' });
  }

  ouvrirPage(chemin: string): void {
    this.ed.Pages.select(chemin);
  }

  titrerPage(chemin: string, titre: string): void {
    this.ed.Pages.get(chemin)?.set('name', titre);
    const m = this.h.metas.get(chemin) ?? { titre, description: '', langue: 'fr' };
    this.h.metas.set(chemin, { ...m, titre });
  }

  meta(meta: MetaPage): void {
    const ch = this.chemin();
    const m = this.h.metas.get(ch) ?? { titre: ch, description: '', langue: 'fr' };
    this.h.metas.set(ch, { ...m, ...meta } as typeof m);
    if (meta.titre) this.ed.Pages.get(ch)?.set('name', meta.titre);
  }

  media(id: string): MediaInfo | null {
    return this.h.medias().find(m => m.id.toLowerCase() === id.toLowerCase()) ?? null;
  }

  // ─── Lecture ─────────────────────────────────────────────────────────────

  /** Arbre neutre de la page ouverte (pour `contexte.html`), médias en `media:<uuid>`. */
  arbre(): (Noeud | string)[] {
    return (this.racine().components().models as Component[]).map(c => this.noeud(c));
  }

  private noeud(c: Component): Noeud | string {
    if (c.get('type') === 'textnode') return String(c.get('content') ?? '');
    const attrs: Record<string, string> = {};
    const brut = (c.getAttrToHTML?.() ?? c.getAttributes()) as Record<string, unknown>;
    for (const [k, v] of Object.entries(brut)) {
      if (v === undefined || v === null || v === false) continue;
      const texte = String(v);
      // Image vide de GrapesJS (SVG en data:) : rien à montrer à l'assistant.
      if (texte.startsWith('data:')) continue;
      attrs[k] = v === true ? '' : this.h.table.versMedia(texte).texte;
    }
    const enfants = (c.components().models as Component[]).map(e => this.noeud(e));
    const contenu = c.get('content');
    if (!enfants.length && typeof contenu === 'string' && contenu) enfants.push(contenu);
    return { tag: this.baliseDe(c), id: c.getId(), attrs, enfants };
  }

  private baliseDe(c: Component): string {
    if (c.is('video') && c.get('provider') && c.get('provider') !== 'so') return 'iframe';
    return String(c.get('tagName') || 'div').toLowerCase();
  }

  /**
   * Retire du modèle ce que I4 n'admet pas (balise, attribut, URL) — couvre ce qui n'est pas passé
   * par le nettoyage du HTML : projet rechargé, réglage saisi dans un trait, lien du texte enrichi.
   * Rend la liste de ce qui a été retiré. Les URL `blob:` connues (médias chargés) sont admises.
   */
  nettoyerModele(): string[] {
    const retire: string[] = [];
    for (const page of this.ed.Pages.getAll()) {
      const racine = page.getMainComponent() as unknown as Component;
      this.nettoyerComposant(racine, retire, true);
    }
    return retire;
  }

  private urlOk(valeur: string, nom: string, balise: string): boolean {
    if (valeur.startsWith('blob:')) return !!this.h.table.id(valeur);
    if (balise === 'iframe' && nom === 'src') return iframePermise(valeur);
    return urlPermise(valeur, nom);
  }

  private nettoyerComposant(c: Component, retire: string[], racine = false): void {
    const type = String(c.get('type') ?? '');
    if (type === 'textnode') return;
    const balise = this.baliseDe(c);
    if (!racine && (type === 'comment' || type === 'script' || !BALISES_PERMISES.has(balise))) {
      retire.push(`<${balise}>`);
      c.remove();
      return;
    }
    const attrs = c.getAttributes() as Record<string, unknown>;
    const aRetirer: string[] = [];
    for (const [nom, v] of Object.entries(attrs)) {
      const n = nom.toLowerCase();
      if (n.startsWith('data-gjs-')) continue;
      if (!ATTRS_PERMIS.has(n) || n.startsWith('on')) { aRetirer.push(nom); continue; }
      if (ATTRS_URL.has(n) && typeof v === 'string' && v !== '' && !this.urlOk(v.trim(), n, balise)) aRetirer.push(nom);
    }
    if (aRetirer.length) {
      c.removeAttributes(aRetirer);
      retire.push(...aRetirer);
    }
    const src = c.get('src');
    const parDefaut = (c as unknown as { isDefaultSrc?: () => boolean }).isDefaultSrc?.() ?? false;
    if (c.is('image') && typeof src === 'string' && src && !parDefaut && !src.startsWith('<svg') && !this.urlOk(src.trim(), 'src', 'img')) {
      c.set('src', '');
      retire.push('src');
    }
    for (const e of [...(c.components().models as Component[])]) this.nettoyerComposant(e, retire);
  }
}
