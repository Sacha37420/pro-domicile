import { HttpErrorResponse } from '@angular/common/http';
import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { ElementTVA, LIBELLES_NATURE_ACTIVITE, LIBELLES_STATUT_PERIODE_TVA, PeriodeTVA, SuiviSeuil } from '../../core/modeles';
import { TvaService } from '../../core/tva.service';
import { DateCourtePipe, DateHeurePipe, EurosPipe } from '../../shared/format';
import { ExplicationComponent } from '../../shared/explication.component';
import { STYLES_PAGES } from '../../shared/styles-pages';

/** TVA : suivi du seuil de franchise (toujours), périodes et cases à reporter (au réel seulement :
 *  le serveur refuse les périodes en franchise). L'app ne dépose rien auprès de l'administration. */
@Component({
  selector: 'app-tva',
  standalone: true,
  imports: [FormsModule, EurosPipe, DateCourtePipe, DateHeurePipe, ExplicationComponent],
  template: `
<div class="page">
  <h1>TVA</h1>
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
  @if (info()) { <p class="success-msg" role="status">{{ info() }}</p> }

  <section class="card bloc" aria-labelledby="t-seuil">
    <h2 id="t-seuil" class="titre-carte">Seuil de franchise</h2>
    @if (seuil(); as s) {
      @if (s.absent) {
        <p class="error-msg" role="alert">{{ s.message }}</p>
      } @else {
        <p class="chiffre"><strong>{{ s.ca_annee | euros }}</strong> encaissés en {{ s.annee }} sur un seuil de
          <strong>{{ s.seuil | euros }}</strong> <span class="mute">({{ s.pourcentage }} %)</span></p>
        <div class="jauge" role="meter" [attr.aria-valuenow]="s.pourcentage" aria-valuemin="0" aria-valuemax="100"
             [attr.aria-label]="'Part du seuil atteinte : ' + s.pourcentage + ' %'">
          <span [style.width.%]="largeur(s)" [class.alerte]="s.alerte"></span>
        </div>
        <p class="mute">{{ natures[s.nature_activite] }} · seuil majoré {{ s.seuil_majore | euros }} · alerte à {{ s.alerte_pct }} % ·
          <a [href]="s.source" target="_blank" rel="noopener noreferrer">source officielle</a></p>
        @if (s.message) { <p [class.error-msg]="s.depasse" [class.warning-msg]="!s.depasse" role="status">{{ s.message }}</p> }
      }
    }
  </section>

  @if (masque()) {
    <p class="mute">{{ masque() }}</p>
  } @else {
    <section class="card bloc" aria-labelledby="t-periodes">
      <div class="entete">
        <h2 id="t-periodes" class="titre-carte">Périodes</h2>
        @if (!ctx.lectureSeule()) {
          <form class="actions" (ngSubmit)="creer()">
            <input type="date" name="debut" [(ngModel)]="nouvelle.debut" aria-label="Début de la période" />
            <input type="date" name="fin" [(ngModel)]="nouvelle.fin" aria-label="Fin de la période" />
            <button class="btn btn-secondary" type="submit" [disabled]="!nouvelle.debut || !nouvelle.fin">Ajouter une période</button>
          </form>
        }
      </div>
      <p class="mute">Les périodes s'ouvrent seules chaque jour selon la périodicité de vos réglages. Une période déclarée est figée : une correction s'impute sur la suivante.</p>
      @if (!periodes().length) { <p class="empty-msg">Aucune période pour l'instant.</p> }
      @else {
        <table>
          <thead><tr><th>Début</th><th>Fin</th><th>Statut</th><th>Formulaire</th><th>Montant dû</th><th>Déclarée le</th><th>Payée le</th><th></th></tr></thead>
          <tbody>
            @for (p of periodes(); track p.id) {
              <tr [class.choisie]="choisie()?.id === p.id">
                <td>{{ p.debut | dateCourte }}</td><td>{{ p.fin | dateCourte }}</td><td>{{ statuts[p.statut] }}</td>
                <td>{{ p.formulaire }}</td><td class="mono">{{ p.montant_du | euros }}</td>
                <td>{{ p.declaree_le ? (p.declaree_le | dateHeure) : '—' }}</td><td>{{ p.payee_le | dateCourte }}</td>
                <td><button class="btn btn-ghost" type="button" (click)="ouvrir(p)">Voir</button></td>
              </tr>
            }
          </tbody>
        </table>
      }
    </section>

    @if (choisie(); as p) {
      <section class="card bloc" aria-labelledby="t-cases">
        <div class="entete">
          <h2 id="t-cases" class="titre-carte">Cases à reporter — {{ p.formulaire }} du {{ p.debut | dateCourte }} au {{ p.fin | dateCourte }}</h2>
          @if (!ctx.lectureSeule()) {
            <div class="actions">
              @if (p.statut === 'ouverte' || p.statut === 'calculee') {
                <button class="btn btn-secondary" type="button" (click)="calculer(p)">{{ p.statut === 'ouverte' ? 'Calculer' : 'Recalculer' }}</button>
              }
              @if (p.statut === 'calculee') { <button class="btn btn-primary" type="button" (click)="declarer(p)">Marquer déclarée</button> }
              @if (p.statut === 'declaree') {
                <input type="date" [(ngModel)]="payeeLe" aria-label="Date du paiement" />
                <button class="btn btn-primary" type="button" (click)="payer(p)">Marquer payée</button>
              }
            </div>
          }
        </div>
        <p class="mute">{{ p.instantane_calcul?.avertissement || 'Montants à reporter sur votre déclaration : l’app ne dépose rien auprès de l’administration.' }}</p>
        @if (p.mention) { <p class="warning-msg" role="status">{{ p.mention }}</p> }
        @if (p.statut !== 'ouverte') { <app-explication calcul="tva_periode" [ident]="p.id" libelle="Expliquer le montant dû" /> }
        @if (p.statut === 'ouverte') { <p class="empty-msg">Période pas encore calculée.</p> }
        @else {
          <dl class="resume">
            <div><dt>TVA collectée</dt><dd>
              @for (t of taux(p); track t[0]) { <span class="nowrap">{{ t[0] }} % : {{ t[1].tva | euros }} <span class="mute">(base {{ t[1].base | euros }})</span></span><br /> }
              @empty { — }
            </dd></div>
            <div><dt>TVA autoliquidée</dt><dd class="mono">{{ p.tva_autoliquidee | euros }}</dd></div>
            <div><dt>Déductible biens et services</dt><dd class="mono">{{ p.tva_deductible_biens_services | euros }}</dd></div>
            <div><dt>Déductible immobilisations</dt><dd class="mono">{{ p.tva_deductible_immobilisations | euros }}</dd></div>
            <div><dt>Crédit reporté</dt><dd class="mono">{{ p.credit_reporte | euros }}</dd></div>
            <div><dt>Montant dû</dt><dd class="mono"><strong>{{ p.montant_du | euros }}</strong></dd></div>
          </dl>
          <table>
            <thead><tr><th>Case</th><th>Libellé</th><th>Montant</th></tr></thead>
            <tbody>
              @for (c of p.cases; track $index) {
                <tr><td class="mono">{{ c.case ?? '—' }}</td><td>{{ c.libelle }}</td><td class="mono">{{ c.montant | euros }}</td></tr>
              }
            </tbody>
          </table>
          <details>
            <summary>Décomposition ({{ elements(p).length }} élément(s))</summary>
            <table>
              <thead><tr><th>Date</th><th>Élément</th><th>Note</th></tr></thead>
              <tbody>
                @for (e of elements(p); track $index) {
                  <tr><td>{{ e.date | dateCourte }}</td><td>{{ e.libelle }}</td><td>{{ e.note }}</td></tr>
                }
              </tbody>
            </table>
          </details>
        }
      </section>
    }
  }
</div>`,
  styles: [STYLES_PAGES + `
.chiffre { font-size: var(--text-lg); }
.jauge { height: 12px; border-radius: var(--radius-full); background: var(--border); overflow: hidden; margin: var(--space-2) 0; }
.jauge span { display: block; height: 100%; background: var(--accent); }
.jauge span.alerte { background: var(--warning); }
.choisie { background: var(--accent-tint); }
.warning-msg { color: var(--warning); font-size: var(--text-sm); }
.resume { display: grid; grid-template-columns: repeat(3, 1fr); gap: var(--space-3); margin-bottom: var(--space-4); }
.resume dt { color: var(--text-mute); font-size: var(--text-sm); }
details { margin-top: var(--space-3); }
summary { min-height: 44px; display: flex; align-items: center; cursor: pointer; }
@media (max-width: 899px) { .resume { grid-template-columns: 1fr; } }
`],
})
export class TvaComponent implements OnInit {
  private api = inject(TvaService);
  protected ctx = inject(ContexteService);
  protected seuil = signal<SuiviSeuil | null>(null);
  protected periodes = signal<PeriodeTVA[]>([]);
  protected choisie = signal<PeriodeTVA | null>(null);
  protected masque = signal('');
  protected erreur = signal('');
  protected info = signal('');
  protected statuts = LIBELLES_STATUT_PERIODE_TVA;
  protected natures = LIBELLES_NATURE_ACTIVITE;
  protected nouvelle = { debut: '', fin: '' };
  protected payeeLe = new Date().toLocaleDateString('sv-SE');

  ngOnInit(): void {
    this.api.seuilFranchise().subscribe({ next: s => this.seuil.set(s), error: e => this.ko(e) });
    this.charger();
  }

  private ok(m: string): void { this.info.set(m); this.erreur.set(''); }
  private ko(e: unknown): void { this.erreur.set(messageErreur(e)); this.info.set(''); }

  largeur(s: SuiviSeuil): number { return Math.min(100, Number(s.pourcentage ?? 0)); }
  taux(p: PeriodeTVA) { return Object.entries(p.tva_collectee_par_taux || {}); }
  elements(p: PeriodeTVA): ElementTVA[] { return Object.values(p.instantane_calcul?.elements ?? {}); }

  charger(): void {
    this.api.periodes().subscribe({
      next: p => { this.periodes.set(p.results); this.masque.set(''); },
      error: (e: unknown) => {
        // En franchise (ou module désactivé), le serveur refuse les périodes : seul le seuil reste.
        if (e instanceof HttpErrorResponse && e.status === 403) this.masque.set(messageErreur(e));
        else this.ko(e);
      },
    });
  }

  ouvrir(p: PeriodeTVA): void {
    this.api.periode(p.id).subscribe({ next: d => this.choisie.set(d), error: e => this.ko(e) });
  }

  private apres(id: number, message: string): void {
    this.ok(message);
    this.charger();
    this.api.periode(id).subscribe({ next: d => this.choisie.set(d), error: e => this.ko(e) });
  }

  creer(): void {
    this.api.creerPeriode(this.nouvelle).subscribe({
      next: p => { this.nouvelle = { debut: '', fin: '' }; this.apres(p.id, 'Période ajoutée.'); },
      error: e => this.ko(e),
    });
  }

  calculer(p: PeriodeTVA): void {
    this.api.calculer(p.id).subscribe({ next: () => this.apres(p.id, 'Période calculée.'), error: e => this.ko(e) });
  }

  declarer(p: PeriodeTVA): void {
    if (!window.confirm('Marquer cette période déclarée ? Elle sera figée : une correction ira sur la période suivante. '
                        + 'L’app ne dépose rien : déclarez vous-même sur votre espace professionnel.')) return;
    this.api.declarer(p.id).subscribe({ next: () => this.apres(p.id, 'Période marquée déclarée.'), error: e => this.ko(e) });
  }

  payer(p: PeriodeTVA): void {
    this.api.payer(p.id, this.payeeLe).subscribe({ next: () => this.apres(p.id, 'Période marquée payée.'), error: e => this.ko(e) });
  }
}
