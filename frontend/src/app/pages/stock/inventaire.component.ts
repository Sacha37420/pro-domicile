import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { Article } from '../../core/modeles';
import { StockService } from '../../core/stock.service';
import { STYLES_PAGES } from '../../shared/styles-pages';

/** Inventaire : la quantité comptée de chaque article ; l'écart devient un mouvement d'ajustement. */
@Component({
  selector: 'app-inventaire',
  standalone: true,
  imports: [FormsModule],
  template: `
<div class="page">
  <h1>Inventaire</h1>
  <p class="mute">Comptez vos produits et saisissez ce que vous avez réellement (en unité d'usage). Laissez vide un article non compté.</p>
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
  @if (info()) { <p class="success-msg" role="status">{{ info() }}</p> }
  <section class="card bloc" aria-labelledby="t-inv">
    <h2 id="t-inv" class="titre-carte">Inventaire</h2>
    @if (!articles().length) { <p class="empty-msg">Aucun article actif.</p> }
    @else {
      <form (ngSubmit)="valider()">
        <table>
          <thead><tr><th>Nom</th><th>En stock (calculé)</th><th>Compté</th></tr></thead>
          <tbody>
            @for (a of articles(); track a.id) {
              <tr>
                <td>{{ a.nom }}</td>
                <td class="mono">{{ nombre(a.quantite_en_stock) }} {{ a.unite_usage }}</td>
                <td><input [attr.aria-label]="'Quantité comptée : ' + a.nom" inputmode="decimal" [name]="'c' + a.id"
                           [(ngModel)]="comptes[a.id]" [disabled]="ctx.lectureSeule()" /></td>
              </tr>
            }
          </tbody>
        </table>
        @if (!ctx.lectureSeule()) { <p><button class="btn btn-primary" type="submit" [disabled]="envoi()">Enregistrer l'inventaire</button></p> }
      </form>
    }
  </section>
</div>`,
  styles: [STYLES_PAGES],
})
export class InventaireComponent implements OnInit {
  private api = inject(StockService);
  protected ctx = inject(ContexteService);
  protected articles = signal<Article[]>([]);
  protected erreur = signal('');
  protected info = signal('');
  protected envoi = signal(false);
  protected comptes: Record<number, string> = {};

  ngOnInit(): void { this.charger(); }

  charger(): void {
    this.api.articles({ actif: true }).subscribe({ next: p => this.articles.set(p.results), error: e => this.erreur.set(messageErreur(e)) });
  }

  nombre(v: string): string { return String(Number(v)).replace('.', ','); }

  valider(): void {
    const comptages = Object.entries(this.comptes).filter(([, v]) => String(v ?? '').trim() !== '')
      .map(([id, v]) => ({ article: Number(id), quantite: String(v).replace(',', '.').trim() }));
    if (!comptages.length) { this.erreur.set('Saisissez au moins une quantité comptée.'); return; }
    this.envoi.set(true);
    this.api.inventaire(comptages).subscribe({
      next: r => {
        this.envoi.set(false); this.comptes = {}; this.erreur.set('');
        this.info.set(r.mouvements.length ? `Inventaire enregistré : ${r.mouvements.length} ajustement(s).` : 'Inventaire enregistré : aucun écart.');
        this.charger();
      },
      error: e => { this.envoi.set(false); this.erreur.set(messageErreur(e)); this.info.set(''); },
    });
  }
}
