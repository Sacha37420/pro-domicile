import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { Achat, Fournisseur, StatutAchat } from '../../core/modeles';
import { StockService } from '../../core/stock.service';
import { DateCourtePipe, EurosPipe } from '../../shared/format';
import { STYLES_PAGES } from '../../shared/styles-pages';

/** Achats (factures fournisseurs) et fournisseurs. Un achat validé crée les entrées de stock. */
@Component({
  selector: 'app-achats',
  standalone: true,
  imports: [FormsModule, RouterLink, EurosPipe, DateCourtePipe],
  template: `
<div class="page">
  <h1>Achats</h1>
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
  @if (info()) { <p class="success-msg" role="status">{{ info() }}</p> }
  <section class="card bloc" aria-labelledby="t-achats">
    <div class="entete">
      <h2 id="t-achats" class="titre-carte">Achats</h2>
      <div class="actions">
        <select [(ngModel)]="statut" (ngModelChange)="chargerAchats()" aria-label="Filtrer par statut">
          <option value="">Tous</option><option value="brouillon">Brouillons</option><option value="valide">Validés</option>
        </select>
        @if (!ctx.lectureSeule()) { <button class="btn btn-primary" type="button" (click)="nouvelAchat()">Nouvel achat</button> }
      </div>
    </div>
    @if (!achats().length) { <p class="empty-msg">Aucun achat. Saisissez une facture fournisseur pour faire entrer les produits en stock.</p> }
    @else {
      <table>
        <thead><tr><th>Date</th><th>N° de facture</th><th>Fournisseur</th><th>Total HT</th><th>TVA</th><th>Total TTC</th><th>Statut</th></tr></thead>
        <tbody>
          @for (a of achats(); track a.id) {
            <tr>
              <td><a [routerLink]="['/stock/achats', a.id]">{{ a.date | dateCourte }}</a></td>
              <td>{{ a.numero_facture_fournisseur || '—' }}</td>
              <td>{{ a.fournisseur_nom || '—' }}</td>
              <td class="mono">{{ a.total_ht | euros }}</td><td class="mono">{{ a.total_tva | euros }}</td>
              <td class="mono">{{ a.total_ttc | euros }}</td>
              <td><span class="badge" [class]="a.statut === 'valide' ? 'badge badge-green' : 'badge badge-gray'">{{ a.statut === 'valide' ? 'Validé' : 'Brouillon' }}</span></td>
            </tr>
          }
        </tbody>
      </table>
    }
  </section>

  <section class="card bloc" aria-labelledby="t-fournisseurs">
    <h2 id="t-fournisseurs" class="titre-carte">Fournisseurs</h2>
    @if (!ctx.lectureSeule()) {
      <form class="grille-form" (ngSubmit)="creerFournisseur()">
        <div class="form-group"><label for="f-nom">Nom</label><input id="f-nom" name="nom" [(ngModel)]="fourn.nom" required /></div>
        <div class="form-group"><label for="f-email">Email</label><input id="f-email" name="email" type="email" [(ngModel)]="fourn.email" /></div>
        <div class="form-group"><label for="f-site">Site</label><input id="f-site" name="site" type="url" [(ngModel)]="fourn.site" placeholder="https://" /></div>
        <div class="form-group"><label for="f-pays">Pays (code à deux lettres)</label>
          <input id="f-pays" name="pays" maxlength="2" [(ngModel)]="fourn.pays" /></div>
        <div class="pleine"><button class="btn btn-secondary" type="submit">Ajouter le fournisseur</button></div>
      </form>
    }
    @if (!fournisseurs().length) { <p class="empty-msg">Aucun fournisseur.</p> }
    @else {
      <table>
        <thead><tr><th>Nom</th><th>Email</th><th>Site</th><th>Pays</th><th></th></tr></thead>
        <tbody>
          @for (f of fournisseurs(); track f.id) {
            <tr>
              <td>{{ f.nom }}</td><td>{{ f.email }}</td>
              <td>@if (f.site) { <a [href]="f.site" target="_blank" rel="noopener noreferrer">{{ f.site }}</a> }</td>
              <td>{{ f.pays }}@if (f.pays !== 'FR') { <br /><span class="mute">autoliquidation au réel</span> }</td>
              <td>@if (!ctx.lectureSeule()) { <button class="btn btn-ghost" type="button" (click)="supprimerFournisseur(f)">Supprimer</button> }</td>
            </tr>
          }
        </tbody>
      </table>
    }
  </section>
</div>`,
  styles: [STYLES_PAGES],
})
export class AchatsComponent implements OnInit {
  private api = inject(StockService);
  private router = inject(Router);
  protected ctx = inject(ContexteService);
  protected achats = signal<Achat[]>([]);
  protected fournisseurs = signal<Fournisseur[]>([]);
  protected erreur = signal('');
  protected info = signal('');
  protected statut: StatutAchat | '' = '';
  protected fourn = { nom: '', email: '', site: '', pays: 'FR' };

  ngOnInit(): void { this.chargerAchats(); this.chargerFournisseurs(); }

  private ok(m: string): void { this.info.set(m); this.erreur.set(''); }
  private ko(e: unknown): void { this.erreur.set(messageErreur(e)); this.info.set(''); }

  chargerAchats(): void {
    this.api.achats({ statut: this.statut }).subscribe({ next: p => this.achats.set(p.results), error: e => this.ko(e) });
  }
  chargerFournisseurs(): void {
    this.api.fournisseurs().subscribe({ next: p => this.fournisseurs.set(p.results), error: e => this.ko(e) });
  }

  nouvelAchat(): void {
    const aujourdhui = new Date().toLocaleDateString('sv-SE');
    this.api.creerAchat({ date: aujourdhui }).subscribe({
      next: a => this.router.navigate(['/stock/achats', a.id]), error: e => this.ko(e),
    });
  }

  creerFournisseur(): void {
    this.api.creerFournisseur({ ...this.fourn, pays: this.fourn.pays.toUpperCase() }).subscribe({
      next: f => { this.fourn = { nom: '', email: '', site: '', pays: 'FR' }; this.ok(`Fournisseur « ${f.nom} » ajouté.`); this.chargerFournisseurs(); },
      error: e => this.ko(e),
    });
  }

  supprimerFournisseur(f: Fournisseur): void {
    if (!window.confirm(`Supprimer le fournisseur « ${f.nom} » ?`)) return;
    this.api.supprimerFournisseur(f.id).subscribe({ next: () => { this.ok('Fournisseur supprimé.'); this.chargerFournisseurs(); }, error: e => this.ko(e) });
  }
}
