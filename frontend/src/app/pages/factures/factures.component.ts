import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ClientsService } from '../../core/clients.service';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { Client, Facture, LIBELLES_STATUT_FACTURE } from '../../core/modeles';
import { FacturesService } from '../../core/paiements.service';
import { Avis, bilanFacture } from '../../shared/avis';
import { AvisComponent } from '../../shared/avis.component';
import { EurosPipe, isoJour } from '../../shared/format';

/** Factures et avoirs : brouillon, émission (numéro sans trou, PDF), envoi par email, avoir. */
@Component({
  selector: 'app-factures',
  standalone: true,
  imports: [FormsModule, RouterLink, EurosPipe, AvisComponent],
  template: `
<div class="page">
  <div class="page-header">
    <div><h1>Factures</h1><p class="subtitle">{{ total() }} document(s) — une facture émise ne se modifie plus : on fait un avoir.</p></div>
    @if (!ctx.lectureSeule()) {
      <button class="btn btn-primary" type="button" (click)="ouvrir()">Nouvelle facture</button>
    }
  </div>
  @if (message()) { <p class="success-msg" role="status">{{ message() }}</p> }
  <app-avis [avis]="avis()" />
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }

  @if (ouvert()) {
    <section class="card bloc" aria-labelledby="t-nf">
      <h2 id="t-nf" class="titre-carte">Nouvelle facture (brouillon)</h2>
      <p class="mute">Le plus simple : cochez « Émettre la facture » à la clôture du rendez-vous.</p>
      <form class="grille-form" (ngSubmit)="creer()">
        <div class="form-group"><label for="f-client">Client</label>
          <select id="f-client" name="client" [(ngModel)]="form.client" required>
            <option [ngValue]="null">Choisir…</option>
            @for (c of clients(); track c.id) { <option [ngValue]="c.id">{{ c.nom }} {{ c.prenom }}</option> }
          </select></div>
        <div class="form-group"><label for="f-date">Date</label>
          <input id="f-date" name="date" type="date" [(ngModel)]="form.date" required /></div>
        <div class="pleine actions">
          <button class="btn btn-primary" type="submit">Créer le brouillon</button>
          <button class="btn btn-ghost" type="button" (click)="ouvert.set(false)">Annuler</button>
        </div>
      </form>
    </section>
  }

  <div class="filtres">
    <div class="form-group"><label for="f-statut">Statut</label>
      <select id="f-statut" [(ngModel)]="statut" (ngModelChange)="charger()">
        <option value="">Tous</option>
        @for (s of statuts; track s[0]) { <option [value]="s[0]">{{ s[1] }}</option> }
      </select></div>
    <div class="form-group"><label for="f-type">Type</label>
      <select id="f-type" [(ngModel)]="type" (ngModelChange)="charger()">
        <option value="">Factures et avoirs</option><option value="facture">Factures</option><option value="avoir">Avoirs</option>
      </select></div>
  </div>

  <section class="card">
    @if (!factures().length && !erreur()) { <p class="empty-msg">Aucune facture.</p> }
    @if (factures().length) {
      <div class="defile"><table>
        <thead><tr><th>Numéro</th><th>Date</th><th>Client</th><th>RDV</th><th class="num">Total TTC</th><th>Statut</th><th>Actions</th></tr></thead>
        <tbody>
          @for (f of factures(); track f.id) {
            <tr>
              <td>{{ f.type === 'avoir' ? 'Avoir ' : '' }}{{ f.numero || '(brouillon)' }}</td>
              <td>{{ f.date }}</td>
              <td><a [routerLink]="['/clients', f.client]">{{ f.client_nom }}</a></td>
              <td>@if (f.rendez_vous) { <a [routerLink]="['/rdv', f.rendez_vous]">{{ f.rdv_code }}</a> }</td>
              <td class="num">{{ f.total_ttc | euros }}</td>
              <td><span class="badge" [class]="f.statut === 'brouillon' ? 'badge-yellow' : f.statut === 'payee' ? 'badge-green' : 'badge-blue'">{{ libStatut[f.statut] }}</span></td>
              <td class="actions">
                @if (f.pdf) { <button class="btn btn-ghost" type="button" (click)="ouvrirPdf(f)">PDF</button> }
                @if (!ctx.lectureSeule()) {
                  @if (f.statut === 'brouillon') {
                    <button class="btn btn-primary" type="button" (click)="emettre(f, false)">Émettre</button>
                    <button class="btn btn-ghost" type="button" (click)="supprimer(f)">Supprimer</button>
                  }
                  @if (f.statut === 'emise') { <button class="btn btn-ghost" type="button" (click)="emettre(f, true)">Envoyer par email</button> }
                  @if (f.statut !== 'brouillon' && f.type === 'facture') { <button class="btn btn-ghost" type="button" (click)="avoir(f)">Avoir</button> }
                }
              </td>
            </tr>
          }
        </tbody>
      </table></div>
    }
    @if (suivante()) { <button class="btn btn-ghost plus" type="button" (click)="charger(page + 1)">Afficher plus</button> }
  </section>
</div>`,
  styles: [`
.bloc { margin-bottom: var(--space-4); }
.titre-carte { font-size: var(--text-lg); margin-bottom: var(--space-3); }
.mute { color: var(--text-mute); margin-bottom: var(--space-3); }
.grille-form { display: grid; grid-template-columns: 1fr 1fr; gap: 0 var(--space-4); .pleine { grid-column: 1 / -1; } }
.filtres { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-4); max-width: 640px; }
.actions { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.defile { overflow-x: auto; }
.num { text-align: right; white-space: nowrap; }
.plus { margin-top: var(--space-3); }
.btn, td a { min-height: 44px; display: inline-flex; align-items: center; }
@media (max-width: 899px) { .grille-form, .filtres { grid-template-columns: 1fr; } }
`],
})
export class FacturesComponent implements OnInit {
  private api = inject(FacturesService);
  private clientsApi = inject(ClientsService);
  protected ctx = inject(ContexteService);
  protected statuts = Object.entries(LIBELLES_STATUT_FACTURE);
  protected libStatut = LIBELLES_STATUT_FACTURE;
  protected factures = signal<Facture[]>([]);
  protected clients = signal<Client[]>([]);
  protected total = signal(0);
  protected suivante = signal(false);
  protected erreur = signal('');
  protected message = signal('');
  protected avis = signal<Avis | null>(null);
  protected ouvert = signal(false);
  protected statut = '';
  protected type = '';
  protected page = 1;
  protected form: { client: number | null; date: string } = { client: null, date: isoJour(new Date()) };

  ngOnInit(): void { this.charger(); }

  charger(page = 1): void {
    this.page = page;
    this.api.lister({ statut: this.statut, type: this.type, page }).subscribe({
      next: p => {
        this.factures.set(page === 1 ? p.results : [...this.factures(), ...p.results]);
        this.total.set(p.count);
        this.suivante.set(!!p.next);
        this.erreur.set('');
      },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }

  private fait(texte: string, avis: Avis | null = null): void { this.avis.set(avis); this.erreur.set(''); this.message.set(texte); this.charger(); }
  private echec(e: unknown): void { this.avis.set(null); this.message.set(''); this.erreur.set(messageErreur(e)); }

  ouvrir(): void {
    this.ouvert.set(true);
    this.clientsApi.lister({ archive: false }).subscribe({ next: p => this.clients.set(p.results), error: e => this.echec(e) });
  }

  creer(): void {
    if (!this.form.client) { this.erreur.set('Choisissez le client.'); return; }
    this.api.creer({ client: this.form.client, date: this.form.date }).subscribe({
      next: () => { this.ouvert.set(false); this.fait('Brouillon créé.'); },
      error: e => this.echec(e),
    });
  }

  emettre(f: Facture, email: boolean): void {
    this.api.emettre(f.id, email).subscribe({
      next: r => { const b = bilanFacture(r, email, window.location.origin); this.fait(b.fait, b.avis); },
      error: e => this.echec(e),
    });
  }

  avoir(f: Facture): void {
    this.api.avoir(f.id).subscribe({ next: () => this.fait(`Avoir de la facture ${f.numero} créé (brouillon à émettre).`), error: e => this.echec(e) });
  }

  supprimer(f: Facture): void {
    this.api.supprimer(f.id).subscribe({ next: () => this.fait('Brouillon supprimé.'), error: e => this.echec(e) });
  }

  ouvrirPdf(f: Facture): void {
    this.api.pdf(f.id).subscribe({
      next: b => { const url = URL.createObjectURL(b); window.open(url, '_blank', 'noopener'); setTimeout(() => URL.revokeObjectURL(url), 60000); },
      error: e => this.echec(e),
    });
  }
}
