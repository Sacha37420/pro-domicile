import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { ClientsService } from '../../core/clients.service';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { Client } from '../../core/modeles';

@Component({
  selector: 'app-clients',
  standalone: true,
  imports: [FormsModule, RouterLink],
  template: `
<div class="page">
  <div class="page-header">
    <div><h1>Clients</h1><p class="subtitle">{{ total() }} client(s)</p></div>
    @if (!ctx.lectureSeule()) {
      <button class="btn btn-primary" type="button" (click)="ouvert.set(!ouvert())">Nouveau client</button>
    }
  </div>

  @if (ouvert()) {
    <section class="card bloc" aria-labelledby="t-nouveau">
      <h2 id="t-nouveau" class="titre-carte">Nouveau client</h2>
      <form class="grille-form" (ngSubmit)="creer()">
        <div class="form-group"><label for="c-prenom">Prénom</label><input id="c-prenom" name="prenom" [(ngModel)]="nouveau.prenom" /></div>
        <div class="form-group"><label for="c-nom">Nom</label><input id="c-nom" name="nom" [(ngModel)]="nouveau.nom" required /></div>
        <div class="form-group"><label for="c-tel">Téléphone</label><input id="c-tel" name="telephone" type="tel" [(ngModel)]="nouveau.telephone" /></div>
        <div class="form-group"><label for="c-email">Email</label><input id="c-email" name="email" type="email" [(ngModel)]="nouveau.email" /></div>
        @if (erreurCreation()) { <p class="error-msg pleine" role="alert">{{ erreurCreation() }}</p> }
        <div class="pleine"><button class="btn btn-primary" type="submit">Créer</button></div>
      </form>
    </section>
  }

  <div class="filtres">
    <div class="form-group">
      <label for="recherche">Rechercher</label>
      <input id="recherche" type="search" [(ngModel)]="recherche" (ngModelChange)="charger()" placeholder="Nom, téléphone, email…" />
    </div>
    <div class="form-group">
      <label for="archive">Afficher</label>
      <select id="archive" [(ngModel)]="archive" (ngModelChange)="charger()">
        <option [ngValue]="false">Clients actifs</option>
        <option [ngValue]="true">Clients archivés</option>
        <option [ngValue]="null">Tous</option>
      </select>
    </div>
  </div>

  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
  <section class="card">
    @if (!clients().length) { <p class="empty-msg">Aucun client.</p> }
    @if (clients().length) {
      <table>
        <thead><tr><th>Nom</th><th>Prénom</th><th>Téléphone</th><th>Email</th><th>Statut</th></tr></thead>
        <tbody>
          @for (c of clients(); track c.id) {
            <tr>
              <td><a [routerLink]="['/clients', c.id]">{{ c.nom }}</a></td>
              <td>{{ c.prenom }}</td>
              <td>@if (c.telephone) { <a [href]="'tel:' + c.telephone">{{ c.telephone }}</a> }</td>
              <td>{{ c.email }}</td>
              <td>@if (c.archive) { <span class="badge badge-gray">Archivé</span> } @else { <span class="badge badge-green">Actif</span> }</td>
            </tr>
          }
        </tbody>
      </table>
    }
    @if (suivante()) { <button class="btn btn-ghost plus" type="button" (click)="plus()">Afficher plus</button> }
  </section>
</div>`,
  styles: [`
.bloc { margin-bottom: var(--space-4); }
.titre-carte { font-size: var(--text-lg); margin-bottom: var(--space-3); }
.grille-form { display: grid; grid-template-columns: 1fr 1fr; gap: 0 var(--space-4); .pleine { grid-column: 1 / -1; } }
.filtres { display: grid; grid-template-columns: 2fr 1fr; gap: var(--space-4); }
.plus { margin-top: var(--space-3); }
td a { display: inline-flex; align-items: center; min-height: 44px; }
@media (max-width: 899px) { .grille-form, .filtres { grid-template-columns: 1fr; } }
`],
})
export class ClientsComponent implements OnInit {
  private api = inject(ClientsService);
  private router = inject(Router);
  protected ctx = inject(ContexteService);
  protected clients = signal<Client[]>([]);
  protected total = signal(0);
  protected suivante = signal(false);
  protected erreur = signal('');
  protected erreurCreation = signal('');
  protected ouvert = signal(false);
  protected recherche = '';
  protected archive: boolean | null = false;
  private page = 1;
  protected nouveau = { prenom: '', nom: '', telephone: '', email: '' };

  ngOnInit(): void { this.charger(); }

  charger(page = 1): void {
    this.page = page;
    this.api.lister({ recherche: this.recherche, archive: this.archive ?? undefined, page }).subscribe({
      next: p => {
        this.clients.set(page === 1 ? p.results : [...this.clients(), ...p.results]);
        this.total.set(p.count);
        this.suivante.set(!!p.next);
        this.erreur.set('');
      },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }

  plus(): void { this.charger(this.page + 1); }

  creer(): void {
    if (!this.nouveau.nom.trim()) { this.erreurCreation.set('Le nom est obligatoire.'); return; }
    this.api.creer(this.nouveau).subscribe({
      next: c => this.router.navigate(['/clients', c.id]),
      error: e => this.erreurCreation.set(messageErreur(e)),
    });
  }
}
