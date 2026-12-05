import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { AxeRentabilite, CategorieCharge, ChargeFixe, LIBELLES_AXE, LIBELLES_CATEGORIE_CHARGE, LIBELLES_PERIODICITE_CHARGE,
         LigneRentabilite, PeriodiciteCharge, Prestation, Rentabilite, SimulationPrix, TAUX_TVA } from '../../core/modeles';
import { PrestationsService } from '../../core/prestations.service';
import { RentabiliteService } from '../../core/rentabilite.service';
import { ExplicationComponent } from '../../shared/explication.component';
import { DateHeurePipe, EurosPipe } from '../../shared/format';
import { STYLES_PAGES } from '../../shared/styles-pages';

function iso(d: Date): string { return d.toLocaleDateString('sv-SE'); }

/** Rentabilité : marge par axe, détail (chaque chiffre explicable), seuil de rentabilité et taux
 *  horaire réel, simulateur de prix (n'écrit rien), charges fixes. */
@Component({
  selector: 'app-rentabilite',
  standalone: true,
  imports: [FormsModule, EurosPipe, DateHeurePipe, ExplicationComponent],
  template: `
<div class="page">
  <h1>Rentabilité</h1>
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
  @if (info()) { <p class="success-msg" role="status">{{ info() }}</p> }

  <div class="filtres" role="group" aria-label="Filtres">
    <label>Axe <select [(ngModel)]="axe" (ngModelChange)="charger()">@for (a of axes; track a[0]) { <option [value]="a[0]">{{ a[1] }}</option> }</select></label>
    <label>Du <input type="date" [(ngModel)]="du" (change)="charger()" /></label>
    <label>Au <input type="date" [(ngModel)]="au" (change)="charger()" /></label>
  </div>

  @if (r(); as d) {
    <p class="mute">Montants {{ d.montants }} ({{ d.regime === 'reel' ? 'régime réel : la TVA récupérable n’est pas un coût' : 'franchise : toute TVA payée est un coût' }}).
      Le temps n'est pas compté comme un coût : il sert au taux horaire réel.@if (!d.avec_risque) { Les coûts de risque ne sont pas montrés au comptable. }</p>

    <section class="card bloc" aria-labelledby="t-seuil">
      <h2 id="t-seuil" class="titre-carte">Seuil de rentabilité et taux horaire réel</h2>
      <div class="tuiles">
        <div class="tuile"><span class="mute">Taux horaire réel</span>
          <strong class="grand">{{ d.totaux.taux_horaire_reel !== null ? (d.totaux.taux_horaire_reel | euros) + ' / h' : '—' }}</strong>
          <span class="mute">{{ d.totaux.heures }} h (RDV + trajets)</span>
          <app-explication calcul="taux_horaire_reel" [ident]="moisFin()" libelle="Expliquer (mois de fin)" /></div>
        <div class="tuile"><span class="mute">Seuil de rentabilité mensuel</span>
          <strong class="grand">{{ d.totaux.seuil_de_rentabilite_mensuel !== null ? (d.totaux.seuil_de_rentabilite_mensuel | euros) : '—' }}</strong>
          <span class="mute">@if (d.totaux.seuil_en_rdv_par_mois !== null) { soit {{ d.totaux.seuil_en_rdv_par_mois }} RDV par mois · }charges {{ d.totaux.charges_fixes_mensuelles | euros }} / mois</span>
          <app-explication calcul="seuil_de_rentabilite" [ident]="moisFin()" libelle="Expliquer (mois de fin)" /></div>
        <div class="tuile"><span class="mute">Marge nette de la période</span>
          <strong class="grand">{{ d.totaux.marge_nette | euros }}</strong>
          <span class="mute">CA {{ d.totaux.ca | euros }} − variables {{ d.totaux.couts_variables | euros }} − charges {{ d.totaux.charges_fixes | euros }} − cotisations {{ d.totaux.cotisations | euros }}</span></div>
      </div>
    </section>

    <section class="card bloc" aria-labelledby="t-graph">
      <h2 id="t-graph" class="titre-carte">Marge par {{ libelleAxe() }}</h2>
      @if (!d.lignes.length) { <p class="empty-msg">Aucun RDV clôturé sur la période.</p> }
      @else {
        <div class="barres" [class.avec-negatif]="aNegatif()">
          @for (l of d.lignes; track l.cle) {
            <div class="barre" tabindex="0" [attr.aria-label]="l.libelle + ' : marge ' + l.marge + ' €, CA ' + l.ca + ' €, coût ' + l.cout + ' €'">
              <span class="nom" [title]="l.libelle">{{ l.libelle }}</span>
              <span class="piste">
                <span class="trait" [class.negatif]="+l.marge < 0" [style.width.%]="largeur(l)" [style.margin-left.%]="decalage(l)"></span>
              </span>
              <span class="valeur mono">{{ l.marge | euros }}</span>
              <span class="bulle" role="tooltip">CA {{ l.ca | euros }} · coût {{ l.cout | euros }} · marge {{ l.marge_pct ?? '—' }} %</span>
            </div>
          }
        </div>
      }
    </section>

    <section class="card bloc" aria-labelledby="t-detail">
      <h2 id="t-detail" class="titre-carte">Détail</h2>
      @if (d.lignes.length) {
        <table>
          <thead><tr><th>{{ libelleAxe() }}</th><th>RDV</th><th>CA {{ d.montants }}</th><th>Coût</th><th>Marge</th><th>Marge %</th><th>Taux horaire réel</th><th></th></tr></thead>
          <tbody>
            @for (l of d.lignes; track l.cle) {
              <tr>
                <td>{{ l.libelle }}</td><td>{{ l.rdv }}</td><td class="mono">{{ l.ca | euros }}</td><td class="mono">{{ l.cout | euros }}</td>
                <td class="mono">{{ l.marge | euros }}</td><td>{{ l.marge_pct ?? '—' }}</td>
                <td class="mono">{{ l.taux_horaire_reel !== null ? (l.taux_horaire_reel | euros) : '—' }}</td>
                <td><button class="btn btn-ghost" type="button" (click)="ouverte.set(ouverte() === l.cle ? null : l.cle)">RDV</button></td>
              </tr>
              @if (ouverte() === l.cle) {
                <tr><td colspan="8">
                  @for (x of l.rdvs; track x.id) {
                    <div class="rdv-ligne"><span>{{ x.debut | dateHeure }} · {{ x.code_reference }} · CA {{ x.ca | euros }} · marge {{ x.marge | euros }}</span>
                      <app-explication calcul="marge_rdv" [ident]="x.id" libelle="Expliquer la marge" /></div>
                  }
                </td></tr>
              }
            }
          </tbody>
        </table>
      }
    </section>
  }

  <section class="card bloc" aria-labelledby="t-simu">
    <h2 id="t-simu" class="titre-carte">Simulateur de prix</h2>
    <p class="mute">Et si le prix changeait, sur les RDV clôturés de la période ? Rien n'est enregistré.</p>
    <form class="grille-form" (ngSubmit)="simuler()">
      <div class="form-group"><label for="s-p">Prestation</label>
        <select id="s-p" name="p" [(ngModel)]="simu.prestation">
          <option [ngValue]="null">— choisir —</option>
          @for (p of prestations(); track p.id) { <option [ngValue]="p.id">{{ p.nom }} ({{ p.prix_ttc | euros }})</option> }
        </select></div>
      <div class="form-group"><label for="s-prix">Nouveau prix TTC (€)</label><input id="s-prix" name="prix" inputmode="decimal" [(ngModel)]="simu.prix" /></div>
      <div class="pleine"><button class="btn btn-secondary" type="submit" [disabled]="!simu.prestation || !simu.prix">Simuler</button></div>
    </form>
    @if (simulation(); as s) {
      <p>Sur {{ s.rdv }} RDV : marge <strong>{{ s.marge_actuelle | euros }}</strong> → <strong>{{ s.marge_simulee | euros }}</strong>
        ({{ +s.ecart >= 0 ? '+' : '' }}{{ s.ecart | euros }}) · CA {{ s.ca_actuel | euros }} → {{ s.ca_simule | euros }}</p>
      <p class="mute">{{ s.note }}</p>
    }
  </section>

  <section class="card bloc" aria-labelledby="t-charges">
    <div class="entete">
      <h2 id="t-charges" class="titre-carte">Charges fixes</h2>
      <app-explication calcul="charges_fixes_mensuelles" [ident]="moisFin()" libelle="Total du mois, expliqué" />
    </div>
    <p class="mute">Montant de la facture (TTC). Une amende ou un sinistre n'est jamais une charge : déclarez-le dans « Risques ».</p>
    <table>
      <thead><tr><th>Libellé</th><th>Catégorie</th><th>Montant</th><th>Taux du CA (%)</th><th>Périodicité</th><th>TVA</th><th>Amort. (ans)</th><th>Active</th><th></th></tr></thead>
      <tbody>
        @for (c of charges(); track c.id) {
          <tr>
            <td>{{ c.libelle }}</td><td>{{ categories[c.categorie] }}</td>
            <td><input [attr.aria-label]="'Montant : ' + c.libelle" inputmode="decimal" [value]="c.montant ?? ''" [disabled]="lecture()" (change)="maj(c, { montant: val($event) })" /></td>
            <td>{{ c.taux_ca_pct ?? '—' }}</td><td>{{ periodicites[c.periodicite] }}</td><td>{{ c.taux_tva }} %</td>
            <td>{{ c.duree_amortissement_annees ?? '—' }}</td>
            <td><input type="checkbox" [attr.aria-label]="'Active : ' + c.libelle" [checked]="c.active" [disabled]="lecture()" (change)="maj(c, { active: $any($event.target).checked })" /></td>
            <td>@if (!lecture()) { <button class="btn btn-ghost" type="button" (click)="supprimer(c)">Supprimer</button> }</td>
          </tr>
        } @empty { <tr><td colspan="9" class="empty-msg">Aucune charge fixe.</td></tr> }
      </tbody>
    </table>
    @if (!lecture()) {
      <form class="grille-form ajout" (ngSubmit)="creer()">
        <div class="form-group"><label for="c-lib">Libellé</label><input id="c-lib" name="lib" [(ngModel)]="nouvelle.libelle" /></div>
        <div class="form-group"><label for="c-cat">Catégorie</label>
          <select id="c-cat" name="cat" [(ngModel)]="nouvelle.categorie">@for (x of listeCategories; track x[0]) { <option [value]="x[0]">{{ x[1] }}</option> }</select></div>
        <div class="form-group"><label for="c-per">Périodicité</label>
          <select id="c-per" name="per" [(ngModel)]="nouvelle.periodicite">@for (x of listePeriodicites; track x[0]) { <option [value]="x[0]">{{ x[1] }}</option> }</select></div>
        <div class="form-group"><label for="c-mt">Montant TTC (€)</label><input id="c-mt" name="mt" inputmode="decimal" [(ngModel)]="nouvelle.montant" /></div>
        @if (nouvelle.categorie === 'cotisations') {
          <div class="form-group"><label for="c-taux">… ou taux du CA (%)</label><input id="c-taux" name="taux" inputmode="decimal" [(ngModel)]="nouvelle.taux_ca_pct" /></div>
        }
        <div class="form-group"><label for="c-tva">TVA</label>
          <select id="c-tva" name="tva" [(ngModel)]="nouvelle.taux_tva">@for (t of taux; track t) { <option [value]="t">{{ t }} %</option> }</select></div>
        @if (nouvelle.categorie === 'materiel_amorti') {
          <div class="form-group"><label for="c-am">Durée d'amortissement (ans)</label><input id="c-am" name="am" type="number" min="1" [(ngModel)]="nouvelle.duree_amortissement_annees" /></div>
        }
        <div class="form-group"><label for="c-deb">Date de début (ou date d'une charge ponctuelle)</label><input id="c-deb" name="deb" type="date" [(ngModel)]="nouvelle.date_debut" /></div>
        <div class="pleine"><button class="btn btn-secondary" type="submit" [disabled]="!nouvelle.libelle.trim()">Ajouter la charge</button></div>
      </form>
    }
  </section>
</div>`,
  styles: [STYLES_PAGES + `
.filtres { display: flex; flex-wrap: wrap; gap: var(--space-3); margin-bottom: var(--space-4); }
.filtres label { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); color: var(--text-mute); }
.filtres select, .filtres input { min-height: 44px; }
.tuiles { display: grid; grid-template-columns: repeat(3, 1fr); gap: var(--space-4); }
.tuile { display: flex; flex-direction: column; gap: var(--space-1); }
.grand { font-size: var(--text-xl, 1.5rem); color: var(--text); font-variant-numeric: tabular-nums; }
.barres { display: flex; flex-direction: column; gap: var(--space-2); }
.barre { position: relative; display: grid; grid-template-columns: minmax(6rem, 14rem) 1fr 7rem; align-items: center; gap: var(--space-3); min-height: 44px; }
.barre:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.nom { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text); }
.piste { position: relative; height: 16px; border-left: 1px solid var(--border); }
.avec-negatif .piste { border-left: 0; background: linear-gradient(to right, transparent calc(50% - 0.5px), var(--border) calc(50% - 0.5px), var(--border) calc(50% + 0.5px), transparent calc(50% + 0.5px)); }
.trait { display: block; height: 100%; background: var(--accent); border-radius: 0 4px 4px 0; min-width: 2px; }
.trait.negatif { background: var(--text-mute); border-radius: 4px 0 0 4px; }
.valeur { text-align: right; color: var(--text); }
.bulle { display: none; position: absolute; left: 14rem; top: -2rem; z-index: 2; background: var(--card); color: var(--text); border: 1px solid var(--border);
  border-radius: var(--radius-sm); padding: var(--space-1) var(--space-2); font-size: var(--text-sm); white-space: nowrap; }
.barre:hover .bulle, .barre:focus .bulle { display: block; }
.rdv-ligne { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); justify-content: space-between; }
.ajout { margin-top: var(--space-4); }
@media (max-width: 899px) {
  .tuiles { grid-template-columns: 1fr; }
  .barre { grid-template-columns: 1fr 5.5rem; }
  .barre .nom { grid-column: 1 / -1; }
  .bulle { left: 0; }
}
`],
})
export class RentabiliteComponent implements OnInit {
  private api = inject(RentabiliteService);
  private prestationsApi = inject(PrestationsService);
  private ctx = inject(ContexteService);
  protected r = signal<Rentabilite | null>(null);
  protected charges = signal<ChargeFixe[]>([]);
  protected prestations = signal<Prestation[]>([]);
  protected simulation = signal<SimulationPrix | null>(null);
  protected ouverte = signal<string | null>(null);
  protected erreur = signal('');
  protected info = signal('');
  protected axes = Object.entries(LIBELLES_AXE) as [AxeRentabilite, string][];
  protected categories = LIBELLES_CATEGORIE_CHARGE;
  protected periodicites = LIBELLES_PERIODICITE_CHARGE;
  protected listeCategories = Object.entries(LIBELLES_CATEGORIE_CHARGE);
  protected listePeriodicites = Object.entries(LIBELLES_PERIODICITE_CHARGE);
  protected taux = TAUX_TVA;
  protected axe: AxeRentabilite = 'prestation';
  protected au = iso(new Date());
  protected du = iso(new Date(new Date().getFullYear(), new Date().getMonth() - 11, 1));
  protected simu = { prestation: null as number | null, prix: '' };
  protected nouvelle = this.vide();
  protected lecture = this.ctx.lectureSeule;

  protected libelleAxe = computed(() => LIBELLES_AXE[this.r()?.axe ?? this.axe].toLowerCase());
  protected aNegatif = computed(() => (this.r()?.lignes ?? []).some(l => +l.marge < 0));
  private max = computed(() => Math.max(1, ...(this.r()?.lignes ?? []).map(l => Math.abs(+l.marge))));

  private vide() {
    return { libelle: '', categorie: 'assurance' as CategorieCharge, periodicite: 'mensuelle' as PeriodiciteCharge, montant: '',
             taux_ca_pct: '', taux_tva: '20', duree_amortissement_annees: null as number | null, date_debut: '' };
  }

  ngOnInit(): void {
    this.charger();
    this.chargerCharges();
    this.prestationsApi.lister({ archivee: false }).subscribe({ next: p => this.prestations.set(p.results), error: () => {} });
  }

  private ok(m: string): void { this.info.set(m); this.erreur.set(''); }
  private ko(e: unknown): void { this.erreur.set(messageErreur(e)); this.info.set(''); }
  val(ev: Event): string | null { const v = (ev.target as HTMLInputElement).value.replace(',', '.').trim(); return v || null; }
  moisFin(): string { return (this.au || iso(new Date())).slice(0, 7).replace('-', ''); }

  /** Barres : une seule série (la marge), longueur proportionnelle à |marge| ; le négatif part du zéro central. */
  largeur(l: LigneRentabilite): number { return Math.abs(+l.marge) / this.max() * (this.aNegatif() ? 50 : 100); }
  decalage(l: LigneRentabilite): number { return this.aNegatif() ? (+l.marge < 0 ? 50 - this.largeur(l) : 50) : 0; }

  charger(): void {
    this.api.rentabilite(this.axe, this.du, this.au).subscribe({ next: d => { this.r.set(d); this.erreur.set(''); }, error: e => this.ko(e) });
  }
  chargerCharges(): void { this.api.charges().subscribe({ next: p => this.charges.set(p.results), error: e => this.ko(e) }); }

  simuler(): void {
    if (!this.simu.prestation) return;
    this.api.simulerPrix({ prestation: this.simu.prestation, nouveau_prix: this.simu.prix.replace(',', '.'), du: this.du, au: this.au })
      .subscribe({ next: s => { this.simulation.set(s); this.erreur.set(''); }, error: e => this.ko(e) });
  }

  creer(): void {
    const n = this.nouvelle;
    const corps: Partial<ChargeFixe> = { libelle: n.libelle.trim(), categorie: n.categorie, periodicite: n.periodicite, taux_tva: n.taux_tva,
      montant: n.montant ? n.montant.replace(',', '.') : null,
      taux_ca_pct: n.categorie === 'cotisations' && n.taux_ca_pct ? n.taux_ca_pct.replace(',', '.') : null,
      duree_amortissement_annees: n.categorie === 'materiel_amorti' ? n.duree_amortissement_annees : null,
      date_debut: n.date_debut || null };
    this.api.creerCharge(corps).subscribe({
      next: c => { this.nouvelle = this.vide(); this.ok(`Charge « ${c.libelle} » ajoutée.`); this.chargerCharges(); this.charger(); },
      error: e => this.ko(e),
    });
  }

  maj(c: ChargeFixe, corps: Partial<ChargeFixe>): void {
    this.api.modifierCharge(c.id, corps).subscribe({
      next: () => { this.ok(`« ${c.libelle} » enregistrée.`); this.chargerCharges(); this.charger(); },
      error: e => { this.ko(e); this.chargerCharges(); },
    });
  }

  supprimer(c: ChargeFixe): void {
    if (!window.confirm(`Supprimer la charge « ${c.libelle} » ?`)) return;
    this.api.supprimerCharge(c.id).subscribe({ next: () => { this.chargerCharges(); this.charger(); }, error: e => this.ko(e) });
  }
}
