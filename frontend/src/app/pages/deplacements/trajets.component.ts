import { ExplicationComponent } from '../../shared/explication.component';
import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ContexteService } from '../../core/contexte.service';
import { DeplacementsService } from '../../core/deplacements.service';
import { messageErreur } from '../../core/erreurs';
import { Trajet } from '../../core/modeles';
import { DateCourtePipe, EurosPipe, HeurePipe } from '../../shared/format';
import { STYLES_PAGES } from '../../shared/styles-pages';

function iso(d: Date): string { return d.toLocaleDateString('sv-SE'); }

/** Trajets des tournées : domicile → RDV → … → domicile, avec coût certain et coût de risque. */
@Component({
  selector: 'app-trajets',
  standalone: true,
  imports: [FormsModule, RouterLink, EurosPipe, DateCourtePipe, HeurePipe, ExplicationComponent],
  template: `
<div class="page">
  <h1>Trajets</h1>
  <p class="mute">Chaque trajet est calculé par l'itinéraire de l'IGN et attribué au rendez-vous d'arrivée ; le retour au domicile est réparti selon vos réglages.</p>
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
  @if (info()) { <p class="success-msg" role="status">{{ info() }}</p> }
  <section class="card bloc" aria-labelledby="t-trajets">
    <div class="entete">
      <h2 id="t-trajets" class="titre-carte">Trajets</h2>
      <div class="actions">
        <label class="case" for="t-du">Du</label><input id="t-du" type="date" [(ngModel)]="du" (ngModelChange)="charger()" />
        <label class="case" for="t-au">au</label><input id="t-au" type="date" [(ngModel)]="au" (ngModelChange)="charger()" />
        @if (!ctx.lectureSeule()) {
          <input type="date" [(ngModel)]="jourCalcul" aria-label="Journée à recalculer" />
          <button class="btn btn-secondary" type="button" (click)="recalculer()">Recalculer la journée</button>
        }
      </div>
    </div>
    @if (!trajets().length) { <p class="empty-msg">Aucun trajet sur la période. Ils se calculent tout seuls quand un rendez-vous a une adresse localisée.</p> }
    @else {
      <table>
        <thead><tr><th>Date</th><th>Arrivée</th><th>Km</th><th>Durée</th><th>Méthode</th><th>Nuit</th><th>Lendemain de soirée</th><th>Coût certain</th><th>Coût de risque</th></tr></thead>
        <tbody>
          @for (t of trajets(); track t.id) {
            <tr>
              <td>{{ t.date | dateCourte }} <span class="mute">{{ t.depart_le | heure }}</span></td>
              <td>@if (t.retour) { Retour au domicile } @else if (t.rdv_arrivee) { <a [routerLink]="['/rdv', t.rdv_arrivee]">{{ t.client_nom }}</a> } @else { — }</td>
              <td>
                @if (ctx.lectureSeule()) { <span class="mono">{{ nombre(t.km) }}</span> }
                @else { <input [attr.aria-label]="'Km du trajet du ' + t.date" inputmode="decimal" [value]="nombre(t.km)" (change)="corriger(t, $any($event.target).value)" /> }
              </td>
              <td class="mono">{{ t.duree_minutes }} min</td>
              <td>{{ t.methode === 'saisie' ? 'Saisi' : 'IGN' }}</td>
              <td>{{ t.de_nuit ? 'Oui' : 'Non' }}</td>
              <td>{{ t.lendemain_de_soiree ? 'Oui' : 'Non' }}</td>
              <td class="mono">{{ t.cout_certain | euros }} <app-explication calcul="cout_trajet" [ident]="t.id" libelle="Détail" /></td>
              <td class="mono">{{ t.cout_risque_attendu | euros }}@if (!ctx.lectureSeule()) { <app-explication calcul="cout_risque_trajet" [ident]="t.id" libelle="Détail" /> }</td>
            </tr>
          }
        </tbody>
        <tfoot><tr><th colspan="2">Total</th><td class="mono">{{ totalKm() }}</td><td colspan="4"></td><td class="mono">{{ totalCout() | euros }}</td><td></td></tr></tfoot>
      </table>
    }
  </section>
</div>`,
  styles: [STYLES_PAGES],
})
export class TrajetsComponent implements OnInit {
  private api = inject(DeplacementsService);
  protected ctx = inject(ContexteService);
  protected trajets = signal<Trajet[]>([]);
  protected erreur = signal('');
  protected info = signal('');
  protected du = iso(new Date(Date.now() - 30 * 86400000));
  protected au = iso(new Date(Date.now() + 7 * 86400000));
  protected jourCalcul = iso(new Date());

  ngOnInit(): void { this.charger(); }

  charger(): void {
    this.api.trajets({ du: this.du, au: this.au }).subscribe({ next: p => this.trajets.set(p.results), error: e => this.ko(e) });
  }

  private ko(e: unknown): void { this.erreur.set(messageErreur(e)); this.info.set(''); }
  nombre(v: string): string { return String(Number(v)).replace('.', ','); }
  totalKm(): string { return this.nombre(String(this.trajets().reduce((s, t) => s + Number(t.km), 0).toFixed(1))); }
  totalCout(): string { return this.trajets().reduce((s, t) => s + Number(t.cout_certain), 0).toFixed(2); }

  corriger(t: Trajet, v: string): void {
    this.api.corrigerTrajet(t.id, v.replace(',', '.').trim()).subscribe({
      next: () => { this.info.set('Km corrigés : le trajet est marqué « saisi » et son coût recalculé.'); this.erreur.set(''); this.charger(); },
      error: e => { this.ko(e); this.charger(); },
    });
  }

  recalculer(): void {
    this.api.recalculer(this.jourCalcul).subscribe({
      next: () => { this.info.set('Recalcul lancé : les trajets seront à jour dans quelques instants.'); this.erreur.set(''); setTimeout(() => this.charger(), 4000); },
      error: e => this.ko(e),
    });
  }
}
