import { Component, ElementRef, OnDestroy, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Subscription } from 'rxjs';
import { AideService } from '../../core/aide.service';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { ArticleAideLu, CategorieAide, IllustrationAide, LIBELLES_CATEGORIE_AIDE, SectionAide } from '../../core/modeles';
import { DateCourtePipe } from '../../shared/format';
import { STYLES_PAGES } from '../../shared/styles-pages';

/** Article d'aide : sommaire (ancres), sections rendues et assainies par le serveur, illustrations
 *  (lues par l'API, jeton en en-tête) ; formulaire de modification pour les administrateurs. */
@Component({
  selector: 'app-article-aide',
  standalone: true,
  imports: [FormsModule, RouterLink, DateCourtePipe],
  template: `
<div class="page">
  <a routerLink="/aide" class="retour">‹ Aide</a>
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
  @if (info()) { <p class="success-msg" role="status">{{ info() }}</p> }
  @if (a(); as art) {
    <h1>{{ art.titre }}</h1>
    <p class="mute">{{ libelle(art.categorie) }} · version {{ art.version }} · mis à jour le {{ art.mis_a_jour_le | dateCourte }}
      @if (!art.publie) { · <strong>brouillon</strong> }</p>

    <div class="disposition">
      @if (art.sommaire.length > 1) {
        <nav class="card sommaire" aria-labelledby="t-sommaire">
          <h2 id="t-sommaire" class="titre-carte">Sommaire</h2>
          <ol>@for (s of art.sommaire; track s.id) { <li><a [routerLink]="[]" [fragment]="s.id" (click)="aller(s.id)">{{ s.titre }}</a></li> }</ol>
        </nav>
      }
      <article class="card corps" (click)="clicDansArticle($event)">
        @for (s of art.sections_rendues; track s.id) {
          <section [id]="s.id" class="section" tabindex="-1">
            <h2>{{ s.titre }}</h2>
            <div class="markdown" [innerHTML]="s.html"></div>
          </section>
        }
        @for (i of art.illustrations; track i.id) {
          <figure class="illustration">
            @if (images()[i.id]; as src) { <img [src]="src" [alt]="i.legende || 'Illustration'" /> } @else { <span class="mute">Chargement de l'image…</span> }
            @if (i.legende) { <figcaption>{{ i.legende }}</figcaption> }
            @if (ctx.estAdmin) { <button class="btn btn-ghost" type="button" (click)="supprimerIllustration(i)">Retirer l'illustration</button> }
          </figure>
        }
      </article>
    </div>

    @if (ctx.estAdmin) {
      <section class="card bloc" aria-labelledby="t-modifier">
        <h2 id="t-modifier" class="titre-carte">Modifier (administrateurs)</h2>
        <form (ngSubmit)="enregistrer()">
          <div class="form-group"><label for="m-titre">Titre</label><input id="m-titre" name="titre" [(ngModel)]="edition.titre" required /></div>
          <div class="form-group"><label for="m-cat">Catégorie</label>
            <select id="m-cat" name="categorie" [(ngModel)]="edition.categorie">
              @for (c of categories; track c[0]) { <option [value]="c[0]">{{ c[1] }}</option> }
            </select></div>
          <div class="form-group"><label for="m-cles">Mots-clés</label><input id="m-cles" name="mots_cles" [(ngModel)]="edition.mots_cles" /></div>
          <label class="case"><input type="checkbox" name="publie" [(ngModel)]="edition.publie" /> Publié</label>
          @for (s of edition.sections; track $index; let i = $index) {
            <fieldset class="section-edit">
              <legend>Section {{ i + 1 }}</legend>
              <div class="form-group"><label [for]="'s-id-' + i">Ancre</label><input [id]="'s-id-' + i" [name]="'s-id-' + i" [(ngModel)]="s.id" /></div>
              <div class="form-group"><label [for]="'s-t-' + i">Titre</label><input [id]="'s-t-' + i" [name]="'s-t-' + i" [(ngModel)]="s.titre" /></div>
              <div class="form-group"><label [for]="'s-c-' + i">Contenu (markdown, sans HTML)</label>
                <textarea [id]="'s-c-' + i" [name]="'s-c-' + i" rows="6" [(ngModel)]="s.contenu"></textarea></div>
              <button class="btn btn-ghost" type="button" (click)="edition.sections.splice(i, 1)">Retirer la section</button>
            </fieldset>
          }
          <div class="actions">
            <button class="btn btn-secondary" type="button" (click)="edition.sections.push({ id: '', titre: '', contenu: '' })">Ajouter une section</button>
            <button class="btn btn-primary" type="submit">Enregistrer</button>
          </div>
        </form>
        <form class="depot" (ngSubmit)="deposer()">
          <div class="form-group"><label for="ill">Illustration (PNG, JPEG, WebP ou GIF, 5 Mo au plus)</label>
            <input id="ill" type="file" accept="image/png,image/jpeg,image/webp,image/gif" (change)="choisirFichier($event)" /></div>
          <div class="form-group"><label for="leg">Légende</label><input id="leg" name="legende" [(ngModel)]="legende" maxlength="200" /></div>
          <button class="btn btn-secondary" type="submit" [disabled]="!fichier">Déposer</button>
        </form>
      </section>
    }
  }
</div>`,
  styles: [STYLES_PAGES + `
.retour { display: inline-flex; align-items: center; min-height: 44px; }
.disposition { display: grid; gap: var(--space-4); grid-template-columns: 1fr; margin-bottom: var(--space-4); }
@media (min-width: 900px) { .disposition { grid-template-columns: 240px 1fr; align-items: start; } .sommaire { position: sticky; top: var(--space-4); } }
.sommaire ol { margin: 0; padding-left: var(--space-4); }
.sommaire a { display: inline-flex; align-items: center; min-height: 44px; }
.section { scroll-margin-top: var(--space-4); }
.section + .section { border-top: 1px solid var(--border); margin-top: var(--space-4); padding-top: var(--space-2); }
.markdown { line-height: 1.6; }
.markdown :is(a) { color: var(--accent); }
.markdown code { font-family: var(--font-mono); background: var(--accent-tint); padding: 0 var(--space-1); border-radius: var(--radius-sm); }
.illustration { margin: var(--space-4) 0 0; }
.illustration img { max-width: 100%; border-radius: var(--radius-md); border: 1px solid var(--border); }
.illustration figcaption { color: var(--text-mute); font-size: var(--text-sm); }
.section-edit { border: 1px solid var(--border); border-radius: var(--radius-md); padding: var(--space-3); margin: var(--space-3) 0; }
.section-edit textarea { width: 100%; font-family: var(--font-mono); }
.case { display: inline-flex; align-items: center; gap: var(--space-2); min-height: 44px; }
.depot { display: flex; flex-wrap: wrap; gap: var(--space-3); align-items: flex-end; margin-top: var(--space-4); }
input, select, .btn { min-height: 44px; }
`],
})
export class ArticleAideComponent implements OnInit, OnDestroy {
  private api = inject(AideService);
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private hote = inject(ElementRef<HTMLElement>);
  protected ctx = inject(ContexteService);
  protected a = signal<ArticleAideLu | null>(null);
  protected images = signal<Record<number, string>>({});
  protected erreur = signal('');
  protected info = signal('');
  protected categories = Object.entries(LIBELLES_CATEGORIE_AIDE) as [CategorieAide, string][];
  protected edition: { titre: string; categorie: CategorieAide; mots_cles: string; publie: boolean; sections: SectionAide[] } =
    { titre: '', categorie: 'faq', mots_cles: '', publie: false, sections: [] };
  protected fichier: File | null = null;
  protected legende = '';
  private abonnement?: Subscription;
  private urls: string[] = [];

  ngOnInit(): void {
    this.abonnement = this.route.paramMap.subscribe(p => this.charger(p.get('slug') ?? ''));
  }

  ngOnDestroy(): void {
    this.abonnement?.unsubscribe();
    this.urls.forEach(u => URL.revokeObjectURL(u));
  }

  libelle(c: CategorieAide): string { return LIBELLES_CATEGORIE_AIDE[c] ?? c; }

  charger(slug: string): void {
    this.api.article(slug).subscribe({
      next: art => {
        this.a.set(art);
        this.erreur.set('');
        this.edition = { titre: art.titre, categorie: art.categorie, mots_cles: art.mots_cles, publie: art.publie,
          sections: art.sections.map(s => ({ ...s })) };
        art.illustrations.forEach(i => this.chargerImage(i));
        const ancre = this.route.snapshot.fragment;
        if (ancre) setTimeout(() => this.aller(ancre));
      },
      error: e => this.erreur.set(e?.status === 404 ? 'Cet article n’existe pas ou n’est pas publié.' : messageErreur(e)),
    });
  }

  private chargerImage(i: IllustrationAide): void {
    this.api.fichierIllustration(i.adresse).subscribe({
      next: b => { const u = URL.createObjectURL(b); this.urls.push(u); this.images.update(m => ({ ...m, [i.id]: u })); },
      error: () => undefined,
    });
  }

  /** Défile jusqu'à la section et lui donne le focus (lecteurs d'écran). */
  aller(id: string): void {
    const cible = (this.hote.nativeElement as HTMLElement).querySelector<HTMLElement>(`#${CSS.escape(id)}`);
    cible?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    cible?.focus({ preventScroll: true });
  }

  /** Liens internes du markdown (classe « lien-interne ») : navigation de l'app, sans recharger la page. */
  clicDansArticle(ev: MouseEvent): void {
    const lien = (ev.target as HTMLElement).closest('a.lien-interne') as HTMLAnchorElement | null;
    if (!lien) return;
    ev.preventDefault();
    const href = lien.getAttribute('href') ?? '';
    if (href.startsWith('#')) { this.aller(href.slice(1)); return; }
    const [chemin, fragment] = href.split('#');
    this.router.navigate(['/' + chemin], { fragment: fragment || undefined });
  }

  enregistrer(): void {
    const art = this.a();
    if (!art) return;
    this.api.modifierArticle(art.slug, this.edition).subscribe({
      next: () => { this.info.set('Article enregistré (nouvelle version).'); this.charger(art.slug); },
      error: e => { this.info.set(''); this.erreur.set(messageErreur(e)); },
    });
  }

  choisirFichier(ev: Event): void { this.fichier = (ev.target as HTMLInputElement).files?.[0] ?? null; }

  deposer(): void {
    const art = this.a();
    if (!art || !this.fichier) return;
    this.api.deposerIllustration(art.slug, this.fichier, this.legende, art.illustrations.length).subscribe({
      next: () => { this.fichier = null; this.legende = ''; this.info.set('Illustration déposée.'); this.charger(art.slug); },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }

  supprimerIllustration(i: IllustrationAide): void {
    const art = this.a();
    if (!art) return;
    this.api.supprimerIllustration(i.id).subscribe({
      next: () => { this.info.set('Illustration retirée.'); this.charger(art.slug); },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }
}
