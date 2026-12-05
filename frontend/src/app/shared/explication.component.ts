import { Component, inject, input, signal } from '@angular/core';
import { messageErreur } from '../core/erreurs';
import { Explication } from '../core/modeles';
import { RentabiliteService } from '../core/rentabilite.service';

/** Bouton « Expliquer » : déplie la décomposition d'un chiffre (formule, termes, sources) lue sur
 *  GET /api/explications/{calcul}/{id}/ (règle « Chaque chiffre est explicable »). */
@Component({
  selector: 'app-explication',
  standalone: true,
  template: `
<button class="btn btn-ghost" type="button" [attr.aria-expanded]="ouvert()" (click)="basculer()">{{ libelle() }}</button>
@if (ouvert()) {
  <div class="explication" role="region" [attr.aria-label]="'Explication : ' + libelle()">
    @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
    @if (e(); as x) {
      <p class="formule">{{ x.formule }}</p>
      <table>
        <tbody>
          @for (t of x.termes; track $index) {
            <tr><td>{{ t.libelle }}@if (t.formule) { <br /><span class="mute">{{ t.formule }}</span> }<br /><span class="mute">{{ t.source }}</span></td>
                <td class="mono nombre">{{ t.valeur }}</td></tr>
          }
          <tr class="total"><td>Total @if (x.unite) { ({{ x.unite }}) }</td><td class="mono nombre">{{ x.total ?? '—' }}</td></tr>
        </tbody>
      </table>
    }
  </div>
}`,
  styles: [`
.btn { min-height: 44px; }
.explication { border: 1px solid var(--border); border-radius: var(--radius-md); padding: var(--space-3); margin: var(--space-2) 0; background: var(--card); }
.formule { font-weight: 600; margin-bottom: var(--space-2); }
.mute { color: var(--text-mute); font-size: var(--text-sm); }
.mono { font-variant-numeric: tabular-nums; }
.nombre { text-align: right; white-space: nowrap; }
.total td { border-top: 1px solid var(--border); font-weight: 600; }
`],
})
export class ExplicationComponent {
  private api = inject(RentabiliteService);
  readonly calcul = input.required<string>();
  readonly ident = input.required<number | string>();
  readonly libelle = input('Expliquer');
  protected ouvert = signal(false);
  protected e = signal<Explication | null>(null);
  protected erreur = signal('');

  basculer(): void {
    this.ouvert.set(!this.ouvert());
    if (this.ouvert() && !this.e()) {
      this.api.expliquer(this.calcul(), this.ident()).subscribe({
        next: x => this.e.set(x), error: err => this.erreur.set(messageErreur(err)),
      });
    }
  }
}
