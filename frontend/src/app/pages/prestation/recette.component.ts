import { ExplicationComponent } from '../../shared/explication.component';
import { Component, OnInit, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { Article, CoutDeRevient, LigneRecette, VariantePrestation } from '../../core/modeles';
import { StockService } from '../../core/stock.service';
import { EurosPipe } from '../../shared/format';

/** Recette d'une prestation (produits consommés, en unité d'usage) et coût de revient en direct.
 *  Sans le module stock : seul le coût de revient (sans matières) est montré. */
@Component({
  selector: 'app-recette',
  standalone: true,
  imports: [FormsModule, RouterLink, EurosPipe, ExplicationComponent],
  template: `
<section class="card" aria-labelledby="t-recette">
  <h2 id="t-recette" class="titre-carte">Recette et coût de revient</h2>
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
  @if (stock()) {
    <p class="mute">Produits consommés à chaque prestation : ils sont proposés en sortie de stock à la clôture du rendez-vous.</p>
    @for (l of lignes(); track l.id) {
      <div class="ligne-edit">
        <span class="nom">{{ l.article_nom }}@if (l.variante_libelle) { <span class="mute"> — {{ l.variante_libelle }} seulement</span> }</span>
        <input #q inputmode="decimal" [value]="nombre(l.quantite)" [disabled]="ctx.lectureSeule()" [attr.aria-label]="'Quantité de ' + l.article_nom" />
        <span class="mute">{{ l.unite_usage }}</span>
        @if (!ctx.lectureSeule()) {
          <button class="btn btn-ghost" type="button" (click)="modifier(l, q.value)">Enregistrer</button>
          <button class="btn btn-ghost" type="button" (click)="supprimer(l)" [attr.aria-label]="'Retirer ' + l.article_nom">✕</button>
        }
      </div>
    }
    @if (!lignes().length) { <p class="empty-msg">Aucun produit dans la recette.</p> }
    @if (!ctx.lectureSeule()) {
      <form class="ligne-edit" (ngSubmit)="ajouter()">
        <select name="article" [(ngModel)]="nouvelle.article" aria-label="Article">
          <option [ngValue]="null">— article —</option>
          @for (a of articles(); track a.id) { <option [ngValue]="a.id">{{ a.nom }} ({{ a.unite_usage }})</option> }
        </select>
        <input name="quantite" inputmode="decimal" [(ngModel)]="nouvelle.quantite" placeholder="Quantité" aria-label="Quantité consommée" />
        @if (variantes().length) {
          <select name="variante" [(ngModel)]="nouvelle.variante" aria-label="Variante">
            <option [ngValue]="null">Toutes les variantes</option>
            @for (v of variantes(); track v.id) { <option [ngValue]="v.id">{{ v.libelle }}</option> }
          </select>
        }
        <button class="btn btn-secondary" type="submit" [disabled]="!nouvelle.article">Ajouter</button>
      </form>
      @if (!articles().length) { <p class="mute">Créez d'abord vos <a routerLink="/stock/articles">articles</a>.</p> }
    }
  }
  @if (cout(); as c) {
    <div class="cout">
      @if (variantes().length) {
        <label class="mute" for="r-var">Coût pour</label>
        <select id="r-var" [(ngModel)]="varianteCout" (ngModelChange)="chargerCout()">
          <option [ngValue]="null">La prestation</option>
          @for (v of variantes(); track v.id) { <option [ngValue]="v.id">{{ v.libelle }}</option> }
        </select>
      }
      <app-explication calcul="cout_de_revient" [ident]="prestation()" libelle="Expliquer le coût de revient" />
      <p><strong>Coût de revient : {{ c.total | euros }}</strong>
        <span class="mute">({{ c.detail.regime === 'franchise_tva' ? 'franchise de TVA : la TVA d’achat est un coût' : 'régime réel : TVA déductible exclue' }})</span></p>
      <ul>
        @for (m of c.detail.matieres; track m.article) {
          <li>{{ m.nom }} : {{ nombre(m.quantite) }} {{ m.unite_usage }} → {{ m.cout | euros }}@if (Number(m.tva_non_recuperable)) { <span class="mute"> dont TVA {{ m.tva_non_recuperable | euros }}</span> }</li>
        }
        <li>Temps : {{ c.detail.temps.minutes }} min@if (c.detail.temps.cout !== null) { → {{ c.detail.temps.cout | euros }} } @else { <span class="mute"> (son coût arrive avec les charges)</span> }</li>
      </ul>
    </div>
  }
</section>`,
  styles: [`
.titre-carte { font-size: var(--text-lg); margin-bottom: var(--space-3); }
.mute { color: var(--text-mute); font-size: var(--text-sm); }
.ligne-edit { display: flex; gap: var(--space-2); align-items: center; flex-wrap: wrap; margin-bottom: var(--space-2); }
.ligne-edit input, .ligne-edit select, .cout select { min-height: 44px; }
.ligne-edit input { max-width: 8rem; }
.nom { flex: 1 1 12rem; }
.btn { min-height: 44px; }
.cout { margin-top: var(--space-4); border-top: 1px solid var(--border); padding-top: var(--space-3); }
`],
})
export class RecetteComponent implements OnInit {
  readonly prestation = input.required<number>();
  readonly variantes = input<VariantePrestation[]>([]);
  private api = inject(StockService);
  protected ctx = inject(ContexteService);
  protected Number = Number;
  protected stock = signal(true);
  protected lignes = signal<LigneRecette[]>([]);
  protected articles = signal<Article[]>([]);
  protected cout = signal<CoutDeRevient | null>(null);
  protected erreur = signal('');
  protected varianteCout: number | null = null;
  protected nouvelle = { article: null as number | null, quantite: '', variante: null as number | null };

  ngOnInit(): void {
    this.charger();
    this.api.articles({ actif: true }).subscribe({ next: p => this.articles.set(p.results), error: () => {} });
  }

  charger(): void {
    this.api.recettes(this.prestation()).subscribe({
      next: p => { this.stock.set(true); this.lignes.set(p.results); },
      error: () => this.stock.set(false),  // module stock désactivé : 403
    });
    this.chargerCout();
  }

  chargerCout(): void {
    this.api.coutDeRevient(this.prestation(), this.varianteCout).subscribe({ next: c => this.cout.set(c), error: () => {} });
  }

  nombre(v: string): string { return String(Number(v)).replace('.', ','); }
  private ko(e: unknown): void { this.erreur.set(messageErreur(e)); }

  ajouter(): void {
    const n = this.nouvelle;
    if (!n.article) return;
    this.api.creerRecette({ prestation: this.prestation(), article: n.article, quantite: n.quantite.replace(',', '.').trim(),
                            variante: n.variante }).subscribe({
      next: () => { this.nouvelle = { article: null, quantite: '', variante: null }; this.erreur.set(''); this.charger(); },
      error: e => this.ko(e),
    });
  }

  modifier(l: LigneRecette, v: string): void {
    this.api.modifierRecette(l.id, { quantite: v.replace(',', '.').trim() }).subscribe({
      next: () => { this.erreur.set(''); this.charger(); }, error: e => this.ko(e),
    });
  }

  supprimer(l: LigneRecette): void {
    this.api.supprimerRecette(l.id).subscribe({ next: () => this.charger(), error: e => this.ko(e) });
  }
}
