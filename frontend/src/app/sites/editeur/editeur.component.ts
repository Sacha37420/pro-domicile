import { Component, ElementRef, HostListener, OnDestroy, OnInit, ViewChild, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { HttpErrorResponse } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import DOMPurify from 'dompurify';
import grapesjs, { Editor } from 'grapesjs';
import styleBg from 'grapesjs-style-bg';
import fr from 'grapesjs/locale/fr.mjs';
import { messageErreur } from '../../core/erreurs';
import { SitesService } from '../sites.service';
import { Media, PageContenu, PageMeta, Site, TYPES_MEDIAS, tailleLisible } from '../modeles';
import { creerNettoyeur } from '../pur/nettoyage';
import { TableMedias, htmlMedia, refsMedias } from '../pur/medias';
import { AppelOutil, MetaPage, ResultatOutil, RE_CHEMIN, MAX_PAGES, executerReponse } from '../pur/outils';
import { contexteHtml } from '../pur/contexte';
import { BLOCS, CANVAS_CSS, ECRANS, SECTEURS, pageDeDepart } from './config-grapes';
import { PortGrapes } from './port-grapes';
import { lienGithub, lienSur } from '../liens';
import { AssistantComponent, PontAssistant } from './assistant.component';

type Panneau = 'medias' | 'assistant' | 'page' | 'code' | null;
type MetaComplete = MetaPage & { titre: string; description: string; langue: string };

const AUTO_MS = 30_000;
const MAX_PROJET = 5 * 1024 * 1024;
const MAX_HTML = 1024 * 1024;
const MAX_CSS = 300 * 1024;

/** Feuille de GrapesJS + habillage Foyer (`editeur.css`, hors du paquet initial de l'app). */
function chargerFeuille(): Promise<void> {
  if (document.getElementById('feuille-editeur')) return Promise.resolve();
  const lien = document.createElement('link');
  lien.id = 'feuille-editeur';
  lien.rel = 'stylesheet';
  lien.href = 'editeur.css';
  const pret = new Promise<void>(r => { lien.onload = () => r(); lien.onerror = () => r(); });
  document.head.appendChild(lien);
  return pret;
}

/**
 * Éditeur d'un site (contrat I5) : GrapesJS plein écran (≥ 900 px), médias, pages, code,
 * enregistrement (bouton + toutes les 30 s), publication, et panneau de l'assistant (I3).
 * Sous 900 px : un message et l'aperçu seul.
 */
@Component({
  selector: 'app-editeur-site',
  standalone: true,
  imports: [RouterLink, FormsModule, AssistantComponent],
  templateUrl: './editeur.component.html',
  styleUrl: './editeur.component.scss',
})
export class EditeurComponent implements OnInit, OnDestroy {
  @ViewChild('hote', { static: true }) private hote!: ElementRef<HTMLDivElement>;
  private route = inject(ActivatedRoute);
  private api = inject(SitesService);

  protected id = '';
  protected site = signal<Site | null>(null);
  protected chargement = signal(true);
  protected erreur = signal('');
  protected info = signal('');
  protected nettoyes = signal<string[]>([]);
  protected conflit = signal<number | null>(null);
  protected etat = signal<'enregistre' | 'modifie' | 'enregistrement'>('enregistre');
  protected publication = signal(false);
  protected lienGithub = signal<string | null>(null);
  protected panneau = signal<Panneau>(null);
  protected medias = signal<Media[]>([]);
  protected envoiEnCours = signal(0);
  protected pages = signal<{ chemin: string; titre: string }[]>([]);
  protected pageCourante = signal('index.html');
  protected ecran = signal<'ordinateur' | 'tablette' | 'mobile'>('ordinateur');
  protected apercuActif = signal(false);
  protected petitEcran = signal(!window.matchMedia('(min-width: 900px)').matches);
  protected apercuHtml = signal('');
  protected code = signal<{ html: string; css: string }>({ html: '', css: '' });
  protected importHtml = '';
  protected importCss = '';
  protected nouvellePage = { titre: '' };
  protected metaForm: MetaComplete = { titre: '', description: '', langue: 'fr' };
  protected readonly typesMedias = TYPES_MEDIAS;
  protected readonly taille = tailleLisible;
  protected readonly ecrans = ECRANS;
  protected readonly gh = lienGithub;
  protected quota = computed(() => {
    const s = this.site();
    return s ? `${tailleLisible(s.taille_medias)} sur ${tailleLisible(s.quota_medias)}` : '';
  });

  private editor: Editor | null = null;
  private port: PortGrapes | null = null;
  private table = new TableMedias();
  private nettoyeur = creerNettoyeur(DOMPurify(window));
  private metas = new Map<string, MetaComplete>();
  private minuteur: ReturnType<typeof setInterval> | null = null;
  private enCharge = false;
  /** Annulation des réponses de l'assistant : état du pas d'annulation de chaque réponse appliquée. */
  private reponses = new Map<number, { avant: number; apres: number; metas: Map<string, MetaComplete> }>();
  private derniereReponse = 0;
  private suiteReponses = 0;

  /** Ce que le panneau de l'assistant demande à l'éditeur. */
  protected readonly pont: PontAssistant = {
    contexte: () => this.contexte(),
    appliquer: (appels) => this.appliquer(appels),
    peutAnnuler: (n) => this.peutAnnuler(n),
    annuler: (n) => this.annulerReponse(n),
  };

  ngOnInit(): void {
    this.id = this.route.snapshot.paramMap.get('id') ?? '';
    void this.charger();
  }

  ngOnDestroy(): void {
    if (this.minuteur) clearInterval(this.minuteur);
    if (this.etat() === 'modifie' && !this.conflit()) void this.enregistrer(true);
    this.editor?.destroy();
    this.editor = null;
    for (const b of this.table.toutes()) URL.revokeObjectURL(b);
  }

  @HostListener('window:beforeunload', ['$event'])
  protected avantDepart(e: BeforeUnloadEvent): void {
    if (this.etat() === 'modifie') e.preventDefault();
  }

  // ─── Chargement ──────────────────────────────────────────────────────────

  private async charger(): Promise<void> {
    try {
      const [detail, medias] = await Promise.all([
        firstValueFrom(this.api.lire(this.id)),
        firstValueFrom(this.api.medias(this.id)),
      ]);
      this.site.set(detail.site);
      this.medias.set(medias);
      for (const p of detail.pages) this.metas.set(p.chemin, { titre: p.titre, description: p.description, langue: p.langue || 'fr' });
      if (!this.metas.has('index.html')) this.metas.set('index.html', { titre: detail.site.nom, description: '', langue: 'fr' });
      const json = detail.projet ? JSON.stringify(detail.projet) : '';
      const aCharger = new Set([...refsMedias(json), ...medias.filter(m => m.mime.startsWith('image/')).map(m => m.id)]);
      await Promise.all([...aCharger].map(id => this.chargerMedia(id)));
      if (!this.petitEcran()) await chargerFeuille();
      this.demarrer(json ? JSON.parse(this.table.versBlob(json)) : null, detail.site.nom);
    } catch (e) {
      this.erreur.set(messageErreur(e));
    } finally {
      this.chargement.set(false);
    }
  }

  /** Octets d'un média par `fetch` authentifié (jeton en en-tête), affichés par une URL `blob:`. */
  private async chargerMedia(id: string): Promise<string | null> {
    const deja = this.table.blob(id);
    if (deja) return deja;
    if (!this.medias().some(m => m.id.toLowerCase() === id.toLowerCase())) return null;
    try {
      const blob = await firstValueFrom(this.api.contenuMedia(this.id, id));
      const url = URL.createObjectURL(blob);
      this.table.poser(id, url);
      return url;
    } catch {
      return null;
    }
  }

  /** HTML qui entre par le parseur de GrapesJS : nettoyé (I4), médias connus gardés en `blob:`. */
  private preParser(html: string): string {
    const enMedia = this.table.versMedia(html).texte;
    return this.table.versBlob(this.nettoyeur.html(enMedia).html);
  }

  private demarrer(projet: Record<string, unknown> | null, nom: string): void {
    const pagesInit = [...this.metas.entries()]
      .map(([chemin, m]) => ({ id: chemin, name: m.titre, component: chemin === 'index.html' ? this.preParser(pageDeDepart(nom)) : '' }));
    const config = {
      container: this.hote.nativeElement,
      headless: this.petitEcran(),
      height: '100%',
      width: 'auto',
      storageManager: false,
      telemetry: false,
      cssIcons: '',
      noticeOnUnload: false,
      allowScripts: false,
      jsInHtml: false,
      showDevices: false,
      avoidInlineStyle: true,
      i18n: { locale: 'fr', detectLocale: false, localeFallback: 'fr', messages: { fr } },
      undoManager: { trackSelection: false },
      canvas: { allowExternalDrop: false, scripts: [], styles: [] },
      canvasCss: CANVAS_CSS,
      parser: { optionsHtml: { allowScripts: false, allowUnsafeAttr: false, allowUnsafeAttrValue: false,
        preParser: (s: string) => this.preParser(s) } },
      assetManager: { upload: false, embedAsBase64: false, assets: this.assetsImages() },
      deviceManager: { devices: ECRANS.map(e => ({ ...e })) },
      styleManager: { sectors: SECTEURS },
      blockManager: { blocks: BLOCS },
      selectorManager: { componentFirst: true },
      projectData: projet ?? { pages: pagesInit },
      plugins: [styleBg],
    };
    this.editor = grapesjs.init(config as unknown as Parameters<typeof grapesjs.init>[0]);
    const ed = this.editor;
    this.port = new PortGrapes({ editor: ed, table: this.table, nettoyeur: this.nettoyeur, medias: () => this.medias(), metas: this.metas });
    // Toute page annoncée par le serveur existe dans l'éditeur.
    for (const [chemin, m] of this.metas) if (!ed.Pages.get(chemin)) ed.Pages.add({ id: chemin, name: m.titre, component: '' });
    const retire = this.port.nettoyerModele();
    if (retire.length) this.nettoyes.set([...new Set(retire)]);
    ed.UndoManager.clear();
    this.majPages();
    if (this.petitEcran()) {
      this.construireApercu();
      return;
    }
    this.configurerInterface(ed);
    // Ce que GrapesJS règle de lui-même juste après le chargement n'est pas une modification.
    ed.onReady(() => setTimeout(() => ed.on('update', () => { if (!this.enCharge) this.etat.set('modifie'); }), 1000));
    ed.on('page:select', () => this.majPages());
    ed.on('page', () => this.majPages());
    ed.on('canvas:frame:load', ({ window: w }: { window: Window }) => this.brancherCollage(w));
    ed.on('run:core:preview', () => this.apercuActif.set(true));
    ed.on('stop:core:preview', () => this.apercuActif.set(false));
    this.minuteur = setInterval(() => { if (this.etat() === 'modifie' && !this.conflit()) void this.enregistrer(); }, AUTO_MS);
  }

  private assetsImages(): { src: string; name: string; type: string }[] {
    return this.medias().filter(m => m.mime.startsWith('image/') && this.table.blob(m.id))
      .map(m => ({ src: this.table.blob(m.id)!, name: m.nom, type: 'image' }));
  }

  private configurerInterface(ed: Editor): void {
    const panneaux = ed.Panels;
    // Le code se lit et s'importe par le panneau « Code » (nettoyé) ; l'export brut de GrapesJS est retiré.
    panneaux.removeButton('options', 'export-template');
    panneaux.removeButton('options', 'preview');
    panneaux.removeButton('options', 'fullscreen');
    // Sans police d'icônes (aucun CDN, `cssIcons: ''`), chaque bouton de panneau porte un libellé texte.
    const libelles: Record<string, string> = {
      'open-sm': 'Styles', 'open-tm': 'Réglages', 'open-layers': 'Calques', 'open-blocks': 'Blocs',
      'sw-visibility': 'Contours', 'core:undo': 'Annuler', 'core:redo': 'Rétablir',
    };
    for (const p of panneaux.getPanels().models) {
      for (const b of p.get('buttons')?.models ?? []) {
        const id = String(b.get('id') ?? '');
        const texte = libelles[id] ?? String(b.get('attributes')?.title ?? id);
        b.set('label', texte);
        b.set('attributes', { ...(b.get('attributes') ?? {}), title: texte, 'aria-label': texte });
      }
    }
    const rte = ed.RichTextEditor;
    rte.add('liste', { icon: '<b aria-label="Liste à puces">•≡</b>', attributes: { title: 'Liste à puces' },
      result: (r: { exec: (c: string) => void }) => r.exec('insertUnorderedList') });
    rte.add('liste-num', { icon: '<b aria-label="Liste numérotée">1≡</b>', attributes: { title: 'Liste numérotée' },
      result: (r: { exec: (c: string) => void }) => r.exec('insertOrderedList') });
    rte.add('citation', { icon: '<b aria-label="Citation">«»</b>', attributes: { title: 'Citation' },
      result: (r: { exec: (c: string, v?: string) => void }) => r.exec('formatBlock', 'blockquote') });
  }

  /** Collage dans le canevas : seul le HTML nettoyé (I4) entre ; sinon le texte brut. */
  private brancherCollage(w: Window): void {
    w.document.addEventListener('paste', (ev: ClipboardEvent) => {
      const dt = ev.clipboardData;
      if (!dt) return;
      ev.preventDefault();
      const html = dt.getData('text/html');
      if (html) {
        const propre = this.preParser(html);
        w.document.execCommand('insertHTML', false, propre);
      } else {
        w.document.execCommand('insertText', false, dt.getData('text/plain'));
      }
    }, true);
  }

  private majPages(): void {
    const ed = this.editor;
    if (!ed) return;
    this.pages.set(ed.Pages.getAll().map(p => ({ chemin: String(p.getId()), titre: String(p.get('name') ?? p.getId()) })));
    const ch = String(ed.Pages.getSelected()?.getId() ?? 'index.html');
    this.pageCourante.set(ch);
    const m = this.metas.get(ch);
    this.metaForm = { titre: m?.titre ?? ch, description: m?.description ?? '', langue: m?.langue ?? 'fr' };
    if (this.panneau() === 'code') this.majCode();
  }

  // ─── Lecture des pages (enregistrement, aperçu, code) ────────────────────

  private contenuPage(chemin: string): { html: string; css: string } {
    const ed = this.editor!;
    const page = ed.Pages.get(chemin)!;
    const comp = page.getMainComponent();
    const brut = ed.getHtml({ component: comp }) ?? '';
    const corps = /^<body[^>]*>([\s\S]*)<\/body>$/i.exec(brut.trim())?.[1] ?? brut;
    const css = ed.getCss({ component: comp, avoidProtected: true }) ?? '';
    return {
      html: this.nettoyeur.html(this.table.versMedia(corps).texte, true).html,
      css: this.nettoyeur.css(this.table.versMedia(css).texte).css,
    };
  }

  private construireApercu(): void {
    const ed = this.editor;
    if (!ed) return;
    const { html, css } = this.contenuPage(this.pageCourante());
    // Aperçu sans script (sandbox sans allow-scripts) ; les médias passent par leurs URL blob:.
    this.apercuHtml.set(`<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><style>body{margin:0;font-family:system-ui,sans-serif}img,video{max-width:100%}${css.replace(/<\//g, '')}</style></head><body>${this.table.versBlob(html)}</body></html>`);
  }

  protected changerApercu(chemin: string): void {
    this.pageCourante.set(chemin);
    this.construireApercu();
  }

  // ─── Enregistrement ──────────────────────────────────────────────────────

  protected async enregistrer(silencieux = false, forcerVersion?: number): Promise<void> {
    const ed = this.editor;
    const site = this.site();
    if (!ed || !site || !this.port || this.etat() === 'enregistrement') return;
    const avant = this.etat();
    this.etat.set('enregistrement');
    try {
      this.enCharge = true;
      const retire = this.port.nettoyerModele();
      this.enCharge = false;
      const projetTexte = this.table.versMedia(JSON.stringify(ed.getProjectData())).texte;
      if (projetTexte.length > MAX_PROJET) throw new Error('Le site est trop gros pour être enregistré (5 Mo au plus) : retirez des éléments.');
      const pages: PageContenu[] = this.pages().map(p => {
        const { html, css } = this.contenuPage(p.chemin);
        if (html.length > MAX_HTML) throw new Error(`La page « ${p.titre} » est trop longue (1 Mo au plus).`);
        if (css.length > MAX_CSS) throw new Error(`Les styles de la page « ${p.titre} » sont trop longs (300 ko au plus).`);
        const m = this.metas.get(p.chemin) ?? { titre: p.titre, description: '', langue: 'fr' };
        return { chemin: p.chemin, titre: m.titre, description: m.description, langue: m.langue, html, css };
      });
      const res = await firstValueFrom(this.api.enregistrer(this.id, forcerVersion ?? site.version, JSON.parse(projetTexte), pages));
      this.site.set(res.site);
      this.conflit.set(null);
      this.etat.set(this.etat() === 'modifie' ? 'modifie' : 'enregistre');
      const nettoyes = [...retire, ...res.nettoye.flatMap(n => n.retire.map(r => `${n.chemin} : ${r}`))];
      if (nettoyes.length) this.nettoyes.set([...new Set(nettoyes)]);
      if (!silencieux) this.info.set('Brouillon enregistré.');
    } catch (e) {
      this.enCharge = false;
      this.etat.set(avant === 'enregistre' ? 'modifie' : avant);
      if (e instanceof HttpErrorResponse && e.status === 409 && e.error?.code === 'version') {
        this.conflit.set(Number(e.error.version));
      } else if (!silencieux) {
        this.erreur.set(e instanceof HttpErrorResponse ? messageErreur(e) : (e as Error).message);
      }
    }
  }

  /** Conflit 409 : garder mes modifications (elles remplacent l'autre version). */
  protected ecraser(): void {
    const v = this.conflit();
    if (v === null) return;
    this.conflit.set(null);
    void this.enregistrer(false, v);
  }

  /** Conflit 409 : abandonner mes modifications et recharger la version enregistrée. */
  protected recharger(): void {
    this.etat.set('enregistre');
    window.location.reload();
  }

  protected async publier(): Promise<void> {
    if (this.etat() !== 'enregistre') await this.enregistrer(true);
    if (this.etat() !== 'enregistre') {
      this.erreur.set("Le brouillon n'a pas pu être enregistré : la publication attend qu'il le soit.");
      return;
    }
    this.publication.set(true);
    this.erreur.set('');
    this.lienGithub.set(null);
    try {
      const r = await firstValueFrom(this.api.publier(this.id));
      this.site.set(r.site);
      this.info.set(`Site publié : ${r.fichiers} fichier(s) envoyé(s), ${r.inchanges} inchangé(s).`);
    } catch (e) {
      const corps = e instanceof HttpErrorResponse ? e.error : null;
      if (corps?.code === 'github_non_relie') this.lienGithub.set(lienSur(corps.connect_url));
      this.erreur.set(messageErreur(e));
    } finally {
      this.publication.set(false);
    }
  }

  // ─── Barre d'outils ──────────────────────────────────────────────────────

  protected ouvrir(p: Panneau): void {
    this.panneau.set(this.panneau() === p ? null : p);
    if (this.panneau() === 'code') this.majCode();
    setTimeout(() => this.editor?.refresh(), 0);
  }

  protected choisirEcran(e: 'ordinateur' | 'tablette' | 'mobile'): void {
    this.ecran.set(e);
    this.editor?.setDevice(ECRANS.find(x => x.id === e)!.name);
  }

  protected annuler(): void { this.editor?.UndoManager.undo(); }
  protected refaire(): void { this.editor?.UndoManager.redo(); }

  protected basculerApercu(): void {
    const ed = this.editor;
    if (!ed) return;
    if (ed.Commands.isActive('core:preview')) ed.stopCommand('core:preview');
    else ed.runCommand('core:preview');
  }

  protected choisirPage(chemin: string): void {
    this.editor?.Pages.select(chemin);
  }

  protected creerPage(): void {
    const titre = this.nouvellePage.titre.trim();
    if (!titre || !this.port) return;
    if (this.pages().length >= MAX_PAGES) { this.erreur.set(`Un site a au plus ${MAX_PAGES} pages.`); return; }
    const base = titre.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 50) || 'page';
    let chemin = `${base}.html`;
    for (let i = 2; this.pages().some(p => p.chemin === chemin) || chemin === 'index.html'; i++) chemin = `${base}-${i}.html`;
    if (!RE_CHEMIN.test(chemin)) return;
    this.port.creerPage(chemin, titre);
    this.port.ouvrirPage(chemin);
    this.nouvellePage.titre = '';
    this.majPages();
  }

  protected supprimerPage(): void {
    const ch = this.pageCourante();
    if (ch === 'index.html' || !this.editor) return;
    if (!confirm(`Supprimer la page « ${this.metas.get(ch)?.titre ?? ch} » ?`)) return;
    this.editor.Pages.remove(ch);
    this.metas.delete(ch);
    this.editor.Pages.select('index.html');
    this.etat.set('modifie');
    this.majPages();
  }

  protected enregistrerMeta(): void {
    const f = this.metaForm;
    const titre = f.titre.trim();
    if (!titre || titre.length > 120 || f.description.length > 300 || !/^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$/.test(f.langue)) {
      this.erreur.set('Titre de 1 à 120 caractères, description de 300 au plus, langue comme « fr ».');
      return;
    }
    this.port?.meta({ titre, description: f.description.trim(), langue: f.langue });
    this.etat.set('modifie');
    this.majPages();
    this.info.set('Informations de la page modifiées.');
  }

  // ─── Code ────────────────────────────────────────────────────────────────

  private majCode(): void {
    if (!this.editor) return;
    this.code.set(this.contenuPage(this.pageCourante()));
  }

  protected importer(remplacer: boolean): void {
    const ed = this.editor;
    if (!ed || !this.port) return;
    const html = this.nettoyeur.html(this.table.versMedia(this.importHtml).texte);
    const css = this.nettoyeur.css(this.table.versMedia(this.importCss).texte);
    const racine = this.port.racine();
    if (remplacer) {
      if (!confirm('Remplacer tout le contenu de cette page par ce code ?')) return;
      racine.components(this.table.versBlob(html.html));
    } else if (html.html.trim()) {
      racine.append(this.table.versBlob(html.html));
    }
    if (css.css.trim()) ed.Css.addRules(this.table.versBlob(css.css));
    const retire = [...html.retire, ...css.retire];
    this.nettoyes.set(retire);
    this.info.set(retire.length ? 'Code importé ; des éléments non permis ont été retirés (voir la liste).' : 'Code importé.');
    this.importHtml = '';
    this.importCss = '';
    this.majCode();
  }

  // ─── Médias ──────────────────────────────────────────────────────────────

  protected apercuMedia(m: Media): string | null {
    return m.mime.startsWith('image/') ? this.table.blob(m.id) ?? null : null;
  }

  protected async envoyer(ev: Event): Promise<void> {
    const input = ev.target as HTMLInputElement;
    const fichiers = Array.from(input.files ?? []);
    input.value = '';
    for (const f of fichiers) {
      this.envoiEnCours.update(n => n + 1);
      try {
        const m = await firstValueFrom(this.api.envoyerMedia(this.id, f));
        this.medias.update(l => [m, ...l]);
        const blob = await this.chargerMedia(m.id);
        if (blob && m.mime.startsWith('image/')) this.editor?.AssetManager.add({ src: blob, name: m.nom, type: 'image' });
        const s = this.site();
        if (s) this.site.set({ ...s, taille_medias: s.taille_medias + m.taille });
      } catch (e) {
        const corps = e instanceof HttpErrorResponse ? e.error : null;
        this.erreur.set(corps?.code === 'quota'
          ? `Plus de place pour les médias de ce site (${tailleLisible(corps.taille_medias)} sur ${tailleLisible(corps.quota_medias)}).`
          : e instanceof HttpErrorResponse && e.status === 413 ? `« ${f.name} » est trop gros.` : `« ${f.name} » : ${messageErreur(e)}`);
      } finally {
        this.envoiEnCours.update(n => n - 1);
      }
    }
  }

  protected async insererMedia(m: Media): Promise<void> {
    if (!this.port || !this.editor) return;
    await this.chargerMedia(m.id);
    const html = htmlMedia({ id: m.id, nom: m.nom, mime: m.mime });
    if (!html) return;
    const propre = this.nettoyeur.html(html).html;
    const sel = this.editor.getSelected();
    const id = sel && !this.port.estRacine(sel.getId()) ? sel.getId() : null;
    this.port.inserer(propre, id, id ? 'apres' : 'fin');
  }

  protected async supprimerMedia(m: Media): Promise<void> {
    if (!confirm(`Supprimer « ${m.nom} » ?`)) return;
    try {
      await firstValueFrom(this.api.supprimerMedia(this.id, m.id));
      this.medias.update(l => l.filter(x => x.id !== m.id));
      const blob = this.table.oublier(m.id);
      if (blob) {
        this.editor?.AssetManager.remove(blob);
        URL.revokeObjectURL(blob);
      }
      const s = this.site();
      if (s) this.site.set({ ...s, taille_medias: Math.max(0, s.taille_medias - m.taille) });
    } catch (e) {
      const corps = e instanceof HttpErrorResponse ? e.error : null;
      this.erreur.set(corps?.code === 'media_utilise'
        ? `« ${m.nom} » est utilisé dans le brouillon enregistré (${(corps.chemins ?? []).join(', ')}). Retirez-le de ces pages, enregistrez, puis supprimez-le.`
        : messageErreur(e));
    }
  }

  // ─── Assistant ───────────────────────────────────────────────────────────

  private contexte() {
    const sel = this.editor?.getSelected();
    return {
      page: this.pageCourante(),
      html: this.port ? contexteHtml(this.port.arbre()) : '',
      selection: sel && this.port && !this.port.estRacine(sel.getId()) ? sel.getId() : null,
      medias: this.medias().slice(0, 100).map(m => ({ id: m.id, nom: m.nom, mime: m.mime })),
    };
  }

  /**
   * Applique les appels d'une réponse : médias chargés d'abord (asynchrone), puis tous les appels
   * d'un coup, sans rendre la main — GrapesJS regroupe alors tout en UN pas d'annulation.
   */
  private async appliquer(appels: AppelOutil[]): Promise<{ resultats: ResultatOutil[]; reponse: number }> {
    const port = this.port;
    const ed = this.editor;
    if (!port || !ed) return { resultats: appels.map(() => ({ ok: false, erreur: "L'éditeur n'est pas prêt." })), reponse: 0 };
    const ids = new Set<string>();
    for (const a of appels) {
      const args = typeof a.arguments === 'string' ? a.arguments : JSON.stringify(a.arguments ?? {});
      for (const id of refsMedias(args)) ids.add(id);
      const mid = typeof a.arguments === 'object' && a.arguments ? a.arguments['media_id'] : null;
      if (typeof mid === 'string') ids.add(mid.toLowerCase());
    }
    await Promise.all([...ids].map(id => this.chargerMedia(id)));
    await new Promise(r => setTimeout(r, 0));
    const um = ed.UndoManager;
    const avant = um.getPointer();
    const metas = new Map([...this.metas].map(([k, v]) => [k, { ...v }]));
    const resultats = executerReponse(port, this.nettoyeur, appels);
    const apres = um.getPointer();
    const n = ++this.suiteReponses;
    this.reponses.set(n, { avant, apres, metas });
    this.derniereReponse = n;
    this.majPages();
    this.etat.set('modifie');
    return { resultats, reponse: n };
  }

  /** Seule la dernière réponse s'annule, et seulement si rien n'a changé depuis. */
  private peutAnnuler(n: number): boolean {
    const r = this.reponses.get(n);
    const um = this.editor?.UndoManager;
    return !!r && !!um && r.apres > r.avant && n === this.derniereReponse && um.getPointer() === r.apres;
  }

  private annulerReponse(n: number): boolean {
    const r = this.reponses.get(n);
    const um = this.editor?.UndoManager;
    if (!r || !um || !this.peutAnnuler(n)) return false;
    while (um.getPointer() > r.avant && um.hasUndo()) um.undo();
    this.metas.clear();
    for (const [k, v] of r.metas) this.metas.set(k, v);
    this.reponses.delete(n);
    this.derniereReponse = 0;
    this.majPages();
    this.etat.set('modifie');
    return true;
  }
}
