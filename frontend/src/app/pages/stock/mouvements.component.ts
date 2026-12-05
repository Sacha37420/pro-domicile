import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { Article, LIBELLES_TYPE_MOUVEMENT, MouvementStock, TypeMouvement } from '../../core/modeles';
import { StockService } from '../../core/stock.service';
import { DateHeurePipe } from '../../shared/format';
import { STYLES_PAGES } from '../../shared/styles-pages';

/** Journal des mouvements de stock (jamais modifié) ; perte ou retour saisis à la main. */
@Component({
  selector: 'app-mouvements',
  standalone: true,
  imports: [FormsModule, RouterLink, DateHeurePipe],
  template: `
<div class="page">
  <h1>Mouvements de stock</h1>
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
  @if (info()) { <p class="success-msg" role="status">{{ info() }}</p> }
  @if (!ctx.lectureSeule()) {
    <section class="card bloc" aria-labelledby="t-saisie">
      <h2 id="t-saisie" class="titre-carte">Perte ou retour</h2>
      <form class="grille-form" (ngSubmit)="saisir()">
        <div class="form-group"><label for="m-art">Article</label>
          <select id="m-art" name="art" [(ngModel)]="saisie.article">
            <option [ngValue]="null">— choisir —</option>
            @for (a of articles(); track a.id) { <option [ngValue]="a.id">{{ a.nom }} ({{ a.unite_usage }})</option> }
          </select></div>
        <div class="form-group"><label for="m-type">Type</label>
          <select id="m-type" name="type" [(ngModel)]="saisie.type">
            <option value="perte">Perte (sortie)</option><option value="retour">Retour (+ entre, − sort)</option>
          </select></div>
        <div class="form-group"><label for="m-q">Quantité (unité d'usage)</label><input id="m-q" name="q" inputmode="decimal" [(ngModel)]="saisie.quantite" /></div>
        <div class="form-group pleine"><label for="m-c">Commentaire</label><input id="m-c" name="c" maxlength="255" [(ngModel)]="saisie.commentaire" /></div>
        <div class="pleine"><button class="btn btn-secondary" type="submit" [disabled]="!saisie.article">Enregistrer le mouvement</button></div>
      </form>
    </section>
  }
  <section class="card bloc" aria-labelledby="t-mvts">
    <div class="entete">
      <h2 id="t-mvts" class="titre-carte">Mouvements</h2>
      <div class="actions">
        <select [(ngModel)]="filtreArticle" (ngModelChange)="charger()" aria-label="Filtrer par article">
          <option [ngValue]="null">Tous les articles</option>
          @for (a of articles(); track a.id) { <option [ngValue]="a.id">{{ a.nom }}</option> }
        </select>
        <select [(ngModel)]="filtreType" (ngModelChange)="charger()" aria-label="Filtrer par type">
          <option value="">Tous les types</option>
          @for (t of types; track t[0]) { <option [value]="t[0]">{{ t[1] }}</option> }
        </select>
      </div>
    </div>
    @if (!mouvements().length) { <p class="empty-msg">Aucun mouvement.</p> }
    @else {
      <table>
        <thead><tr><th>Date</th><th>Article</th><th>Type</th><th>Quantité</th><th>Coût unitaire HT</th><th>Commentaire</th></tr></thead>
        <tbody>
          @for (m of mouvements(); track m.id) {
            <tr>
              <td>{{ m.date | dateHeure }}</td><td>{{ m.article_nom }}</td><td>{{ libelles[m.type] }}</td>
              <td class="mono">{{ signe(m.quantite) }} {{ m.unite_usage }}</td>
              <td class="mono">{{ cout(m.cout_unitaire_ht) }}</td>
              <td>{{ m.commentaire }}
                @if (m.achat) { <a [routerLink]="['/stock/achats', m.achat]">achat</a> }
                @if (m.rendez_vous) { <a [routerLink]="['/rdv', m.rendez_vous]">rendez-vous</a> }</td>
            </tr>
          }
        </tbody>
      </table>
    }
  </section>
</div>`,
  styles: [STYLES_PAGES],
})
export class MouvementsComponent implements OnInit {
  private api = inject(StockService);
  protected ctx = inject(ContexteService);
  protected mouvements = signal<MouvementStock[]>([]);
  protected articles = signal<Article[]>([]);
  protected erreur = signal('');
  protected info = signal('');
  protected libelles = LIBELLES_TYPE_MOUVEMENT;
  protected types = Object.entries(LIBELLES_TYPE_MOUVEMENT);
  protected filtreArticle: number | null = null;
  protected filtreType: TypeMouvement | '' = '';
  protected saisie = { article: null as number | null, type: 'perte' as 'perte' | 'retour', quantite: '', commentaire: '' };

  ngOnInit(): void {
    this.charger();
    this.api.articles().subscribe({ next: p => this.articles.set(p.results), error: () => {} });
  }

  charger(): void {
    this.api.mouvements({ article: this.filtreArticle, type: this.filtreType }).subscribe({
      next: p => this.mouvements.set(p.results), error: e => this.erreur.set(messageErreur(e)),
    });
  }

  signe(v: string): string { const n = Number(v); return (n > 0 ? '+' : '') + String(n).replace('.', ','); }
  cout(v: string): string { return `${Number(v).toLocaleString('fr-FR', { maximumFractionDigits: 4 })} €`; }

  saisir(): void {
    const s = this.saisie;
    if (!s.article) return;
    this.api.creerMouvement({ article: s.article, type: s.type, quantite: s.quantite.replace(',', '.').trim(), commentaire: s.commentaire }).subscribe({
      next: () => { this.saisie = { article: null, type: 'perte', quantite: '', commentaire: '' }; this.info.set('Mouvement enregistré.'); this.erreur.set(''); this.charger(); },
      error: e => { this.erreur.set(messageErreur(e)); this.info.set(''); },
    });
  }
}
