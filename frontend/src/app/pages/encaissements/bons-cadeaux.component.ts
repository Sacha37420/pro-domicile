import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { BonsCadeauxService } from '../../core/bons-cadeaux.service';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { telecharger } from '../../core/imports.service';
import { BADGE_STATUT_BON, BonCadeau, LIBELLES_STATUT_BON, MOYENS_MANUELS, Prestation, StatutBon } from '../../core/modeles';
import { PrestationsService } from '../../core/prestations.service';
import { DateCourtePipe, EurosPipe } from '../../shared/format';

/** Bons cadeaux : vente (saisie ou Stripe), solde, PDF, annulation avec remboursement du solde. */
@Component({
  selector: 'app-bons-cadeaux',
  standalone: true,
  imports: [FormsModule, EurosPipe, DateCourtePipe],
  template: `
<section class="card bloc" aria-labelledby="t-bons">
  <div class="entete">
    <h2 id="t-bons" class="titre-carte">Bons cadeaux</h2>
    <div class="actions">
      <select [(ngModel)]="statut" (ngModelChange)="charger()" aria-label="Filtrer par statut">
        <option value="">Tous</option>
        @for (s of statuts; track s[0]) { <option [value]="s[0]">{{ s[1] }}</option> }
      </select>
      @if (!ctx.lectureSeule()) { <button class="btn btn-secondary" type="button" (click)="ouvert.set(!ouvert())">Vendre un bon</button> }
    </div>
  </div>
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
  @if (info()) { <p class="success-msg" role="status">{{ info() }}</p> }
  @if (ouvert()) {
    <form class="grille-form" (ngSubmit)="creer()">
      <div class="form-group"><label for="b-type">Type</label>
        <select id="b-type" name="type" [(ngModel)]="form.type">
          <option value="montant">Montant</option><option value="prestation">Prestation offerte</option>
        </select></div>
      @if (form.type === 'prestation') {
        <div class="form-group"><label for="b-presta">Prestation</label>
          <select id="b-presta" name="presta" [(ngModel)]="form.prestation_offerte">
            <option [ngValue]="null">—</option>
            @for (p of prestations(); track p.id) { <option [ngValue]="p.id">{{ p.nom }} · {{ p.prix_ttc | euros }}</option> }
          </select></div>
      } @else {
        <div class="form-group"><label for="b-montant">Montant (€)</label>
          <input id="b-montant" name="montant" inputmode="decimal" [(ngModel)]="form.montant_initial" /></div>
      }
      <div class="form-group"><label for="b-acheteur">Acheteur</label><input id="b-acheteur" name="acheteur" [(ngModel)]="form.acheteur_nom" /></div>
      <div class="form-group"><label for="b-email">Email de l'acheteur</label><input id="b-email" name="email" type="email" [(ngModel)]="form.acheteur_email" /></div>
      <div class="form-group"><label for="b-benef">Bénéficiaire</label><input id="b-benef" name="benef" [(ngModel)]="form.beneficiaire_nom" /></div>
      <div class="form-group"><label for="b-valable">Valable jusqu'au (1 an par défaut)</label>
        <input id="b-valable" name="valable" type="date" [(ngModel)]="form.valable_jusqu_au" /></div>
      <div class="form-group"><label for="b-moyen">Encaissé par</label>
        <select id="b-moyen" name="moyen" [(ngModel)]="form.moyen_paiement">
          <option value="">Pas encore encaissé</option>
          @for (m of moyens; track m.valeur) { <option [value]="m.valeur">{{ m.libelle }}</option> }
        </select></div>
      <div class="pleine"><button class="btn btn-primary" type="submit">Enregistrer le bon</button></div>
    </form>
  }
  @if (!bons().length) { <p class="empty-msg">Aucun bon cadeau.</p> }
  @else {
    <table>
      <thead><tr><th>Code</th><th>Pour</th><th>Vendu le</th><th>Valable jusqu'au</th><th>Montant</th><th>Solde</th><th>Statut</th><th></th></tr></thead>
      <tbody>
        @for (b of bons(); track b.id) {
          <tr>
            <td class="mono">{{ b.code }}</td>
            <td>{{ b.beneficiaire_nom || b.acheteur_nom }}@if (b.prestation_nom) { <br /><span class="mute">{{ b.prestation_nom }}</span> }</td>
            <td>{{ b.vendu_le | dateCourte }}</td><td>{{ b.valable_jusqu_au | dateCourte }}</td>
            <td class="mono">{{ b.montant_initial | euros }}</td><td class="mono">{{ b.solde | euros }}</td>
            <td><span class="badge" [class]="'badge ' + badge[b.statut]">{{ libelle[b.statut] }}</span></td>
            <td class="nowrap">
              <button class="btn btn-ghost" type="button" (click)="pdf(b)">PDF</button>
              @if (!ctx.lectureSeule() && (b.statut === 'actif' || b.statut === 'partiellement_utilise')) {
                <button class="btn btn-ghost" type="button" (click)="annuler(b)">Annuler</button>
              }
            </td>
          </tr>
        }
      </tbody>
    </table>
  }
</section>`,
  styles: [`
.bloc { margin-bottom: var(--space-4); overflow-x: auto; }
.entete { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: var(--space-2); }
.actions { display: flex; gap: var(--space-2); align-items: center; select { min-height: 44px; } }
.titre-carte { font-size: var(--text-lg); margin-bottom: var(--space-3); }
.grille-form { display: grid; grid-template-columns: repeat(3, 1fr); gap: var(--space-3); margin-bottom: var(--space-4); }
.pleine { grid-column: 1 / -1; }
.mute { color: var(--text-mute); font-size: var(--text-sm); }
.nowrap { white-space: nowrap; }
.btn { min-height: 44px; }
@media (max-width: 899px) { .grille-form { grid-template-columns: 1fr; } }
`],
})
export class BonsCadeauxComponent implements OnInit {
  private api = inject(BonsCadeauxService);
  private prestationsApi = inject(PrestationsService);
  protected ctx = inject(ContexteService);
  protected bons = signal<BonCadeau[]>([]);
  protected prestations = signal<Prestation[]>([]);
  protected erreur = signal('');
  protected info = signal('');
  protected ouvert = signal(false);
  protected statut: StatutBon | '' = '';
  protected statuts = Object.entries(LIBELLES_STATUT_BON);
  protected libelle = LIBELLES_STATUT_BON;
  protected badge = BADGE_STATUT_BON;
  protected moyens = MOYENS_MANUELS;
  protected form = this.vide();

  private vide() {
    return { type: 'montant' as 'montant' | 'prestation', prestation_offerte: null as number | null, montant_initial: '',
             acheteur_nom: '', acheteur_email: '', beneficiaire_nom: '', valable_jusqu_au: '', moyen_paiement: '' };
  }

  ngOnInit(): void {
    this.charger();
    if (!this.ctx.lectureSeule()) {
      this.prestationsApi.lister({ active: true, archivee: false }).subscribe({ next: p => this.prestations.set(p.results), error: () => {} });
    }
  }

  charger(): void {
    this.api.lister({ statut: this.statut }).subscribe({ next: p => this.bons.set(p.results), error: e => this.erreur.set(messageErreur(e)) });
  }

  creer(): void {
    const f = this.form;
    const corps: Record<string, unknown> = { type: f.type, acheteur_nom: f.acheteur_nom, acheteur_email: f.acheteur_email,
      beneficiaire_nom: f.beneficiaire_nom, moyen_paiement: f.moyen_paiement };
    if (f.type === 'prestation') corps['prestation_offerte'] = f.prestation_offerte;
    else corps['montant_initial'] = f.montant_initial.replace(',', '.');
    if (f.valable_jusqu_au) corps['valable_jusqu_au'] = f.valable_jusqu_au;
    this.api.creer(corps).subscribe({
      next: b => {
        this.form = this.vide();
        this.ouvert.set(false);
        this.erreur.set(b.avertissement ?? '');
        this.info.set(`Bon ${b.code} enregistré.`);
        this.charger();
      },
      error: e => { this.erreur.set(messageErreur(e)); this.info.set(''); },
    });
  }

  pdf(b: BonCadeau): void {
    this.api.pdf(b.id).subscribe({ next: x => telecharger(x, `bon-${b.code}.pdf`), error: e => this.erreur.set(messageErreur(e)) });
  }

  annuler(b: BonCadeau): void {
    if (!window.confirm(`Annuler le bon ${b.code} ? Son solde (${b.solde} €) sera remboursé.`)) return;
    this.api.annuler(b.id).subscribe({
      next: r => { this.info.set(`Bon annulé${r.remboursement ? ` : remboursement de ${r.montant_rembourse} € enregistré` : ''}.`); this.charger(); },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }
}
