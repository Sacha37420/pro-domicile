/**
 * Faux éditeur pour les tests sous Node (`outils.spec.ts`, `boucle.spec.ts`) : un arbre minimal
 * qui applique les opérations du `PortEditeur` et les journalise. Aucun usage hors des tests.
 */
import { MediaInfo } from './medias';
import { Ecran, ErreurOutil, MetaPage, PortEditeur, Position } from './outils';

export interface FauxNoeud { id: string; tag: string; html?: string; texte?: string; attrs: Record<string, string>; enfants: FauxNoeud[] }

export class FauxEditeur implements PortEditeur {
  journal: string[] = [];
  styles: Record<string, Record<string, string | null>> = {};
  metas: MetaPage = {};
  pagesListe: Record<string, string> = { 'index.html': 'Accueil' };
  courante = 'index.html';
  private n = 0;
  racine: FauxNoeud = { id: 'racine', tag: 'body', attrs: {}, enfants: [] };

  constructor(public medias: MediaInfo[] = []) {
    this.racine.enfants.push(
      { id: 'titre', tag: 'h1', attrs: {}, enfants: [] },
      { id: 'section', tag: 'section', attrs: {}, enfants: [{ id: 'para', tag: 'p', attrs: {}, enfants: [] }] },
      { id: 'image', tag: 'img', attrs: { src: 'https://x.fr/a.png' }, enfants: [] },
      { id: 'cadre', tag: 'iframe', attrs: {}, enfants: [] },
    );
  }

  private chercher(id: string, n: FauxNoeud = this.racine, parent: FauxNoeud | null = null): [FauxNoeud, FauxNoeud | null] | null {
    if (n.id === id) return [n, parent];
    for (const e of n.enfants) {
      const r = this.chercher(id, e, n);
      if (r) return r;
    }
    return null;
  }
  private noeud(id: string): FauxNoeud {
    const r = this.chercher(id);
    if (!r) throw new ErreurOutil('introuvable');
    return r[0];
  }
  private placer(nouveau: FauxNoeud, cible: string | null, position: Position): void {
    if (cible === null) { this.racine.enfants.push(nouveau); return; }
    const [c, parent] = this.chercher(cible)!;
    if (position === 'debut') c.enfants.unshift(nouveau);
    else if (position === 'fin') c.enfants.push(nouveau);
    else {
      const i = parent!.enfants.indexOf(c);
      parent!.enfants.splice(position === 'avant' ? i : i + 1, 0, nouveau);
    }
  }
  existe(id: string) { return !!this.chercher(id); }
  balise(id: string) { return this.noeud(id).tag; }
  estRacine(id: string) { return id === this.racine.id; }
  contient(parent: string, enfant: string) {
    const p = this.noeud(parent);
    const dedans = (n: FauxNoeud): boolean => n.id === enfant || n.enfants.some(dedans);
    return dedans(p);
  }
  inserer(html: string, cible: string | null, position: Position) {
    const id = `n${++this.n}`;
    this.placer({ id, tag: 'fragment', html, attrs: {}, enfants: [] }, cible, position);
    this.journal.push(`inserer ${cible} ${position} ${html}`);
    return id;
  }
  remplacer(cible: string, html: string) {
    const [c, parent] = this.chercher(cible)!;
    const id = `n${++this.n}`;
    parent!.enfants.splice(parent!.enfants.indexOf(c), 1, { id, tag: 'fragment', html, attrs: {}, enfants: [] });
    this.journal.push(`remplacer ${cible} ${html}`);
    return id;
  }
  texte(cible: string, texte: string) { this.noeud(cible).texte = texte; this.journal.push(`texte ${cible} ${texte}`); }
  styler(cible: string, styles: Record<string, string | null>, ecran: Ecran) {
    this.styles[`${ecran}#${cible}`] = { ...(this.styles[`${ecran}#${cible}`] ?? {}), ...styles };
    this.journal.push(`styler ${cible} ${ecran} ${JSON.stringify(styles)}`);
  }
  attribuer(cible: string, attributs: Record<string, string | null>) {
    const n = this.noeud(cible);
    for (const [k, v] of Object.entries(attributs)) { if (v === null) delete n.attrs[k]; else n.attrs[k] = v; }
    this.journal.push(`attribuer ${cible} ${JSON.stringify(attributs)}`);
  }
  deplacer(cible: string, vers: string, position: Position) {
    const [c, parent] = this.chercher(cible)!;
    parent!.enfants.splice(parent!.enfants.indexOf(c), 1);
    this.placer(c, vers, position);
    this.journal.push(`deplacer ${cible} ${vers} ${position}`);
  }
  supprimer(cible: string) {
    const [c, parent] = this.chercher(cible)!;
    parent!.enfants.splice(parent!.enfants.indexOf(c), 1);
    this.journal.push(`supprimer ${cible}`);
  }
  pages() { return Object.keys(this.pagesListe); }
  creerPage(chemin: string, titre: string) { this.pagesListe[chemin] = titre; this.journal.push(`creerPage ${chemin} ${titre}`); }
  ouvrirPage(chemin: string) { this.courante = chemin; this.journal.push(`ouvrirPage ${chemin}`); }
  titrerPage(chemin: string, titre: string) { this.pagesListe[chemin] = titre; this.journal.push(`titrerPage ${chemin} ${titre}`); }
  meta(meta: MetaPage) { this.metas = { ...this.metas, ...meta }; this.journal.push(`meta ${JSON.stringify(meta)}`); }
  media(id: string) { return this.medias.find(m => m.id === id.toLowerCase()) ?? null; }
}
