import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { AideService } from '../../core/aide.service';
import { messageErreur } from '../../core/erreurs';
import { AccueilAide, ArticleAide, CategorieAide, LIBELLES_CATEGORIE_AIDE } from '../../core/modeles';
import { DateCourtePipe } from '../../shared/format';
import { STYLES_PAGES } from '../../shared/styles-pages';

/** Aide : guides de mes connecteurs, autres disponibles, « bientôt », puis articles par catégorie
 *  (ordre tenu par le serveur) ; recherche plein texte. */
@Component({
  selector: 'app-aide',
  standalone: true,
  imports: [FormsModule, RouterLink, DateCourtePipe],
  template: `
<div class="page">
  <h1>Aide</h1>
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }

  <form class="card bloc recherche" role="search" (ngSubmit)="rechercher()">
    <div class="form-group"><label for="q">Rechercher dans l'aide</label>
      <input id="q" name="q" type="search" [(ngModel)]="q" placeholder="ex. virement, code de référence, TVA" /></div>
    <div class="form-group"><label for="cat">Catégorie</label>
      <select id="cat" name="categorie" [(ngModel)]="categorie">
        <option value="">Toutes</option>
        @for (c of categories; track c[0]) { <option [value]="c[0]">{{ c[1] }}</option> }
      </select></div>
    <button class="btn btn-primary" type="submit">Rechercher</button>
    @if (resultats()) { <button class="btn btn-ghost" type="button" (click)="effacer()">Effacer</button> }
  </form>

  @if (resultats(); as liste) {
    <section class="card bloc" aria-labelledby="t-resultats">
      <h2 id="t-resultats" class="titre-carte">Résultats ({{ liste.length }})</h2>
      @if (!liste.length) { <p class="empty-msg">Aucun article ne correspond. Essayez un autre mot.</p> }
      @else { <ul class="liste">@for (a of liste; track a.slug) {
        <li><a [routerLink]="['/aide', a.slug]">{{ a.titre }}</a> <span class="mute">· {{ libelle(a.categorie) }}</span></li> }</ul> }
    </section>
  }

  @if (accueil(); as d) {
    <div class="grille">
      <section class="card bloc" aria-labelledby="t-mes">
        <h2 id="t-mes" class="titre-carte">Mes connecteurs</h2>
        @if (!d.connectes.length) { <p class="empty-msg">Aucune connexion pour l'instant : <a routerLink="/reglages/connexions">relier un agenda ou une source de paiement</a>.</p> }
        <ul class="liste">@for (c of d.connectes; track c.id) {
          <li>@if (c.guide) { <a [routerLink]="['/aide', c.guide]">{{ c.nom }}</a> } @else { {{ c.nom }} }
            <span class="mute">· {{ c.categorie }} · {{ c.statut === 'disponible' ? 'disponible' : c.statut }}</span></li> }</ul>
      </section>
      <section class="card bloc" aria-labelledby="t-dispo">
        <h2 id="t-dispo" class="titre-carte">Autres connecteurs disponibles</h2>
        <ul class="liste">@for (c of d.disponibles; track c.id) {
          <li>@if (c.guide) { <a [routerLink]="['/aide', c.guide]">{{ c.nom }}</a> } @else { {{ c.nom }} } <span class="mute">· {{ c.categorie }}</span></li> }</ul>
      </section>
      @if (d.bientot.length) {
        <section class="card bloc" aria-labelledby="t-bientot">
          <h2 id="t-bientot" class="titre-carte">Bientôt</h2>
          <ul class="liste">@for (c of d.bientot; track c.id) { <li>{{ c.nom }} <span class="mute">· {{ c.categorie }}</span></li> }</ul>
        </section>
      }
    </div>

    <section class="card bloc" aria-labelledby="t-articles">
      <h2 id="t-articles" class="titre-carte">Articles</h2>
      <table>
        <thead><tr><th>Titre</th><th>Catégorie</th><th>Mis à jour le</th></tr></thead>
        <tbody>
          @for (g of d.articles; track g.categorie) {
            @for (a of g.articles; track a.slug) {
              <tr><td><a [routerLink]="['/aide', a.slug]">{{ a.titre }}</a>@if (!a.publie) { <span class="badge">brouillon</span> }</td>
                <td>{{ g.libelle }}</td><td>{{ a.mis_a_jour_le | dateCourte }}</td></tr>
            }
          }
        </tbody>
      </table>
    </section>
  }
</div>`,
  styles: [STYLES_PAGES + `
.recherche { display: flex; flex-wrap: wrap; gap: var(--space-3); align-items: flex-end; }
.recherche .form-group { flex: 1 1 220px; margin: 0; }
.recherche input, .recherche select, .recherche .btn { min-height: 44px; }
.grille { display: grid; gap: var(--space-4); grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); }
.liste { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.liste a, td a { display: inline-flex; align-items: center; min-height: 44px; }
.badge { margin-left: var(--space-2); font-size: var(--text-sm); color: var(--warning); }
`],
})
export class AideComponent implements OnInit {
  private api = inject(AideService);
  protected accueil = signal<AccueilAide | null>(null);
  protected resultats = signal<ArticleAide[] | null>(null);
  protected erreur = signal('');
  protected categories = Object.entries(LIBELLES_CATEGORIE_AIDE) as [CategorieAide, string][];
  protected q = '';
  protected categorie: CategorieAide | '' = '';

  ngOnInit(): void {
    this.api.accueil().subscribe({ next: d => this.accueil.set(d), error: e => this.erreur.set(messageErreur(e)) });
  }

  libelle(c: CategorieAide): string { return LIBELLES_CATEGORIE_AIDE[c] ?? c; }

  rechercher(): void {
    if (!this.q.trim() && !this.categorie) { this.resultats.set(null); return; }
    this.api.articles({ q: this.q.trim(), categorie: this.categorie }).subscribe({
      next: p => { this.resultats.set(p.results); this.erreur.set(''); },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }

  effacer(): void { this.q = ''; this.categorie = ''; this.resultats.set(null); }
}
