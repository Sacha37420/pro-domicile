import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { Article, TAUX_TVA, UNITES_USAGE, UniteUsage } from '../../core/modeles';
import { StockService } from '../../core/stock.service';
import { STYLES_PAGES } from '../../shared/styles-pages';

/** Articles suivis en stock : quantité et CUMP calculés depuis les mouvements, seuil d'alerte. */
@Component({
  selector: 'app-articles',
  standalone: true,
  imports: [FormsModule, RouterLink],
  template: `
<div class="page">
  <h1>Articles</h1>
  <p class="mute">Le stock et le coût moyen (CUMP) se calculent tout seuls : achats validés, clôtures de rendez-vous, inventaires.</p>
  <section class="card bloc" aria-labelledby="t-articles">
    <div class="entete">
      <h2 id="t-articles" class="titre-carte">Articles</h2>
      <div class="actions">
        <label class="case"><input type="checkbox" [(ngModel)]="sousSeuil" (ngModelChange)="charger()" /> Sous le seuil seulement</label>
        <label class="case"><input type="checkbox" [(ngModel)]="inactifs" (ngModelChange)="charger()" /> Montrer les inactifs</label>
        @if (!ctx.lectureSeule()) { <button class="btn btn-secondary" type="button" (click)="ouvert.set(!ouvert())">Nouvel article</button> }
      </div>
    </div>
    @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
    @if (info()) { <p class="success-msg" role="status">{{ info() }}</p> }
    @if (ouvert()) {
      <form class="grille-form" (ngSubmit)="creer()">
        <div class="form-group"><label for="a-nom">Nom</label><input id="a-nom" name="nom" [(ngModel)]="form.nom" required /></div>
        <div class="form-group"><label for="a-ref">Référence</label><input id="a-ref" name="ref" [(ngModel)]="form.reference" /></div>
        <div class="form-group"><label for="a-achat">Unité d'achat</label>
          <input id="a-achat" name="achat" [(ngModel)]="form.unite_achat" placeholder="flacon 500 ml" /></div>
        <div class="form-group"><label for="a-usage">Unité d'usage</label>
          <select id="a-usage" name="usage" [(ngModel)]="form.unite_usage">
            @for (u of unites; track u.valeur) { <option [value]="u.valeur">{{ u.libelle }}</option> }
          </select></div>
        <div class="form-group"><label for="a-facteur">Unités d'usage par unité d'achat</label>
          <input id="a-facteur" name="facteur" inputmode="decimal" [(ngModel)]="form.facteur_conversion" placeholder="500" /></div>
        <div class="form-group"><label for="a-seuil">Seuil d'alerte (unité d'usage)</label>
          <input id="a-seuil" name="seuil" inputmode="decimal" [(ngModel)]="form.seuil_alerte" /></div>
        <div class="form-group"><label for="a-tva">TVA à l'achat</label>
          <select id="a-tva" name="tva" [(ngModel)]="form.taux_tva_achat">
            @for (t of taux; track t) { <option [value]="t">{{ t }} %</option> }
          </select></div>
        <div class="pleine"><button class="btn btn-primary" type="submit">Enregistrer l'article</button></div>
      </form>
    }
    @if (!articles().length) { <p class="empty-msg">Aucun article. Ajoutez-en un, ou importez-les depuis <a routerLink="/imports/nouveau">Imports</a>.</p> }
    @else {
      <table>
        <thead><tr><th>Nom</th><th>Référence</th><th>Unité</th><th>En stock</th><th>CUMP HT</th><th>Seuil d'alerte</th><th>TVA achat</th><th>Actif</th><th></th></tr></thead>
        <tbody>
          @for (a of articles(); track a.id) {
            <tr>
              <td>{{ a.nom }}<br /><span class="mute">{{ a.unite_achat }} = {{ nombre(a.facteur_conversion) }} {{ a.unite_usage }}</span></td>
              <td>{{ a.reference }}</td>
              <td>{{ libelleUnite(a.unite_usage) }}</td>
              <td class="mono">{{ nombre(a.quantite_en_stock) }} @if (a.sous_seuil) { <span class="badge badge-yellow">bas</span> }</td>
              <td class="mono">{{ cump(a.cump_ht) }}</td>
              <td>
                @if (ctx.lectureSeule()) { {{ a.seuil_alerte ? nombre(a.seuil_alerte) : '—' }} }
                @else { <input [attr.aria-label]="'Seuil de ' + a.nom" inputmode="decimal" [ngModel]="a.seuil_alerte ? nombre(a.seuil_alerte) : ''"
                               (change)="seuil(a, $any($event.target).value)" /> }
              </td>
              <td>{{ a.taux_tva_achat }} %</td>
              <td><input type="checkbox" [attr.aria-label]="'Actif : ' + a.nom" [checked]="a.actif" [disabled]="ctx.lectureSeule()"
                         (change)="actif(a, $any($event.target).checked)" /></td>
              <td>@if (!ctx.lectureSeule()) { <button class="btn btn-ghost" type="button" (click)="supprimer(a)">Supprimer</button> }</td>
            </tr>
          }
        </tbody>
      </table>
    }
  </section>
</div>`,
  styles: [STYLES_PAGES],
})
export class ArticlesComponent implements OnInit {
  private api = inject(StockService);
  protected ctx = inject(ContexteService);
  protected articles = signal<Article[]>([]);
  protected erreur = signal('');
  protected info = signal('');
  protected ouvert = signal(false);
  protected sousSeuil = false;
  protected inactifs = false;
  protected unites = UNITES_USAGE;
  protected taux = TAUX_TVA;
  protected form = this.vide();

  private vide() {
    return { nom: '', reference: '', unite_achat: '', unite_usage: 'ml' as UniteUsage, facteur_conversion: '',
             seuil_alerte: '', taux_tva_achat: '20' as Article['taux_tva_achat'] };
  }

  ngOnInit(): void { this.charger(); }

  charger(): void {
    this.api.articles({ sous_seuil: this.sousSeuil || undefined, actif: this.inactifs ? undefined : true }).subscribe({
      next: p => this.articles.set(p.results), error: e => this.ko(e),
    });
  }

  private ok(m: string): void { this.info.set(m); this.erreur.set(''); }
  private ko(e: unknown): void { this.erreur.set(messageErreur(e)); this.info.set(''); }

  nombre(v: string): string { return String(Number(v)).replace('.', ','); }
  cump(v: string): string { return Number(v) ? `${Number(v).toLocaleString('fr-FR', { maximumFractionDigits: 4 })} €` : '—'; }
  libelleUnite(u: UniteUsage): string { return this.unites.find(x => x.valeur === u)?.libelle ?? u; }

  creer(): void {
    const f = this.form;
    this.api.creerArticle({ ...f, facteur_conversion: f.facteur_conversion.replace(',', '.'),
                            seuil_alerte: f.seuil_alerte ? f.seuil_alerte.replace(',', '.') : null }).subscribe({
      next: a => { this.form = this.vide(); this.ouvert.set(false); this.ok(`Article « ${a.nom} » enregistré.`); this.charger(); },
      error: e => this.ko(e),
    });
  }

  seuil(a: Article, v: string): void {
    this.api.modifierArticle(a.id, { seuil_alerte: v.trim() ? v.replace(',', '.') : null }).subscribe({
      next: () => { this.ok(`Seuil de « ${a.nom} » enregistré.`); this.charger(); }, error: e => this.ko(e),
    });
  }

  actif(a: Article, v: boolean): void {
    this.api.modifierArticle(a.id, { actif: v }).subscribe({ next: () => this.charger(), error: e => this.ko(e) });
  }

  supprimer(a: Article): void {
    if (!window.confirm(`Supprimer l'article « ${a.nom} » ?`)) return;
    this.api.supprimerArticle(a.id).subscribe({ next: () => { this.ok('Article supprimé.'); this.charger(); }, error: e => this.ko(e) });
  }
}
