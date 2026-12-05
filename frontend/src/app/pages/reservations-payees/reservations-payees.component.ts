import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { messageErreur } from '../../core/erreurs';
import { LIBELLES_ETAT_AVANCE, Reservation } from '../../core/modeles';
import { PaiementsService } from '../../core/paiements.service';
import { DateHeurePipe, EurosPipe } from '../../shared/format';

/** Avances (arrhes, acomptes) par état : à recevoir, reçues, conservées, remboursées, reportées. */
@Component({
  selector: 'app-reservations-payees',
  standalone: true,
  imports: [FormsModule, RouterLink, EurosPipe, DateHeurePipe],
  template: `
<div class="page">
  <div class="page-header">
    <div><h1>Réservations payées</h1><p class="subtitle">{{ total() }} avance(s)</p></div>
  </div>
  <div class="filtres">
    <div class="form-group"><label for="etat">État</label>
      <select id="etat" [(ngModel)]="etat" (ngModelChange)="charger()">
        <option value="">Tous</option>
        @for (e of etats; track e[0]) { <option [value]="e[0]">{{ e[1] }}</option> }
      </select></div>
  </div>
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
  <section class="card">
    @if (!items().length && !erreur()) { <p class="empty-msg">Aucune avance dans cet état.</p> }
    @if (items().length) {
      <div class="defile"><table>
        <thead><tr><th>RDV</th><th>Client</th><th>Date</th><th>Nature</th><th class="num">Demandée</th><th class="num">Payée</th><th>État</th></tr></thead>
        <tbody>
          @for (r of items(); track r.rdv) {
            <tr>
              <td><a [routerLink]="['/rdv', r.rdv]">{{ r.code_reference }}</a></td>
              <td>{{ r.client }}</td>
              <td>{{ r.debut | dateHeure }}</td>
              <td>{{ r.nature_avance === 'acompte' ? 'Acompte' : 'Arrhes' }}</td>
              <td class="num">{{ r.avance_demandee | euros }}</td>
              <td class="num">{{ r.avance_payee | euros }}</td>
              <td><span class="badge" [class]="r.etat === 'a_recevoir' ? 'badge-yellow' : 'badge-gray'">{{ libEtat[r.etat] }}</span></td>
            </tr>
          }
        </tbody>
      </table></div>
    }
    @if (items().length < total()) { <button class="btn btn-ghost plus" type="button" (click)="charger(page + 1)">Afficher plus</button> }
  </section>
</div>`,
  styles: [`
.filtres { max-width: 360px; }
.defile { overflow-x: auto; }
.num { text-align: right; white-space: nowrap; }
.plus { margin-top: var(--space-3); }
.btn, td a { min-height: 44px; display: inline-flex; align-items: center; }
`],
})
export class ReservationsPayeesComponent implements OnInit {
  private api = inject(PaiementsService);
  protected etats = Object.entries(LIBELLES_ETAT_AVANCE);
  protected libEtat = LIBELLES_ETAT_AVANCE;
  protected etat = '';
  protected page = 1;
  protected items = signal<Reservation[]>([]);
  protected total = signal(0);
  protected erreur = signal('');

  ngOnInit(): void { this.charger(); }

  charger(page = 1): void {
    this.page = page;
    this.api.reservations(this.etat || undefined, page).subscribe({
      next: r => { this.items.set(page === 1 ? r.results : [...this.items(), ...r.results]); this.total.set(r.count); this.erreur.set(''); },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }
}
