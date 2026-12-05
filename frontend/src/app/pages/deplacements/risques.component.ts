import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { DeplacementsService } from '../../core/deplacements.service';
import { messageErreur } from '../../core/erreurs';
import { telecharger } from '../../core/imports.service';
import { CategorieRisque, Incident, IncidentDeclare, LIBELLES_CATEGORIE_RISQUE, LIBELLES_UNITE_EXPOSITION, Risque,
         RisqueMensuel, Simulation, UniteExposition } from '../../core/modeles';
import { DateHeurePipe, EurosPipe } from '../../shared/format';
import { STYLES_PAGES } from '../../shared/styles-pages';

function moisCourant(): string { return new Date().toLocaleDateString('sv-SE').slice(0, 7); }
function pct(p: string | number): string {
  return `${(Number(p) * 100).toLocaleString('fr-FR', { maximumFractionDigits: 2 })} %`;
}

/** Risques des déplacements (données du seul professionnel) : coût attendu, risque mensuel,
 *  simulateur, incidents et recalibrage proposé (jamais appliqué sans accord). */
@Component({
  selector: 'app-risques',
  standalone: true,
  imports: [FormsModule, EurosPipe, DateHeurePipe],
  template: `
<div class="page">
  <h1>Risques</h1>
  <p class="mute">Ces coûts ne servent qu'à votre rentabilité réelle : jamais à la TVA ni aux charges déductibles. Personne d'autre ne les voit.</p>
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
  @if (info()) { <p class="success-msg" role="status">{{ info() }}</p> }

  <section class="card bloc" aria-labelledby="t-mensuel">
    <div class="entete">
      <h2 id="t-mensuel" class="titre-carte">Risque mensuel</h2>
      <div class="actions"><input type="month" [(ngModel)]="mois" (ngModelChange)="chargerMensuel()" aria-label="Mois" /></div>
    </div>
    @if (mensuel(); as m) {
      <p class="chiffre">{{ pct(m.total) }} <span class="mute">de risque d'au moins un incident sur {{ m.trajets }} trajet(s) prévu(s) · coût attendu {{ m.cout_mensuel | euros }}</span></p>
      @if (m.par_risque.length) {
        <ul>@for (x of m.par_risque; track x.libelle) { <li>{{ x.libelle }} : {{ pct(x.probabilite) }} · {{ x.cout_attendu | euros }}</li> }</ul>
      } @else { <p class="mute">Aucun risque actif.</p> }
    }
  </section>

  <section class="card bloc" aria-labelledby="t-risques">
    <h2 id="t-risques" class="titre-carte">Risques</h2>
    <p class="mute">Les risques modèles sont désactivés : confirmez leur probabilité et leur montant avant de les activer.</p>
    <table>
      <thead><tr><th>Libellé</th><th>Catégorie</th><th>Exposition</th><th>Probabilité (0 à 1)</th><th>Montant moyen</th><th>Jours d'immobilisation</th><th>Hausse d'assurance / an</th><th>Actif</th><th></th></tr></thead>
      <tbody>
        @for (r of risques(); track r.id) {
          <tr>
            <td>{{ r.libelle }}</td><td>{{ categories[r.categorie] }}</td><td>{{ unites[r.unite_exposition] }}</td>
            <td><input [attr.aria-label]="'Probabilité : ' + r.libelle" inputmode="decimal" [value]="nombre(r.probabilite)" (change)="maj(r, 'probabilite', $any($event.target).value)" /></td>
            <td><input [attr.aria-label]="'Montant moyen : ' + r.libelle" inputmode="decimal" [value]="nombre(r.montant_moyen)" (change)="maj(r, 'montant_moyen', $any($event.target).value)" /></td>
            <td><input [attr.aria-label]="'Jours d’immobilisation : ' + r.libelle" inputmode="decimal" [value]="nombre(r.jours_immobilisation)" (change)="maj(r, 'jours_immobilisation', $any($event.target).value)" /></td>
            <td><input [attr.aria-label]="'Hausse d’assurance : ' + r.libelle" inputmode="decimal" [value]="nombre(r.hausse_assurance_annuelle)" (change)="maj(r, 'hausse_assurance_annuelle', $any($event.target).value)" /></td>
            <td><input type="checkbox" [attr.aria-label]="'Actif : ' + r.libelle" [checked]="r.actif" (change)="activer(r, $any($event.target).checked)" /></td>
            <td><button class="btn btn-ghost" type="button" (click)="supprimer(r)">Supprimer</button></td>
          </tr>
        }
      </tbody>
    </table>
    <form class="grille-form ajout" (ngSubmit)="creer()">
      <div class="form-group"><label for="r-lib">Nouveau risque</label><input id="r-lib" name="lib" [(ngModel)]="nouveau.libelle" /></div>
      <div class="form-group"><label for="r-cat">Catégorie</label>
        <select id="r-cat" name="cat" [(ngModel)]="nouveau.categorie">@for (c of listeCategories; track c[0]) { <option [value]="c[0]">{{ c[1] }}</option> }</select></div>
      <div class="form-group"><label for="r-unite">Exposition</label>
        <select id="r-unite" name="unite" [(ngModel)]="nouveau.unite_exposition">@for (u of listeUnites; track u[0]) { <option [value]="u[0]">{{ u[1] }}</option> }</select></div>
      <div class="pleine"><button class="btn btn-secondary" type="submit" [disabled]="!nouveau.libelle.trim()">Ajouter (désactivé)</button></div>
    </form>
  </section>

  <section class="card bloc" aria-labelledby="t-simu">
    <h2 id="t-simu" class="titre-carte">Simulateur</h2>
    <p class="mute">Et si… ? Rien n'est enregistré.</p>
    <form class="grille-form" (ngSubmit)="simuler()">
      <div class="form-group"><label for="s-risque">Risque</label>
        <select id="s-risque" name="risque" [(ngModel)]="simu.id">
          <option [ngValue]="null">Risque hypothétique (par trajet)</option>
          @for (r of risques(); track r.id) { <option [ngValue]="r.id">{{ r.libelle }}</option> }
        </select></div>
      <div class="form-group"><label for="s-p">Probabilité (0 à 1)</label><input id="s-p" name="p" inputmode="decimal" [(ngModel)]="simu.probabilite" /></div>
      <div class="form-group"><label for="s-m">Montant moyen (€)</label><input id="s-m" name="m" inputmode="decimal" [(ngModel)]="simu.montant_moyen" /></div>
      <div class="form-group"><label for="s-j">Jours d'immobilisation</label><input id="s-j" name="j" inputmode="decimal" [(ngModel)]="simu.jours_immobilisation" /></div>
      <div class="pleine"><button class="btn btn-secondary" type="submit">Simuler sur {{ mois }}</button></div>
    </form>
    @if (simulation(); as s) {
      <p><strong>{{ pct(s.probabilite_mensuelle) }}</strong> de risque sur le mois · coût attendu <strong>{{ s.cout_mensuel | euros }}</strong> <span class="mute">({{ s.trajets }} trajets)</span></p>
    }
  </section>

  <section class="card bloc" aria-labelledby="t-incidents">
    <h2 id="t-incidents" class="titre-carte">Incidents</h2>
    <form class="grille-form" (ngSubmit)="declarer()">
      <div class="form-group"><label for="i-risque">Risque</label>
        <select id="i-risque" name="risque" [(ngModel)]="incident.risque">
          <option [ngValue]="null">— choisir —</option>
          @for (r of risques(); track r.id) { <option [ngValue]="r.id">{{ r.libelle }}</option> }
        </select></div>
      <div class="form-group"><label for="i-date">Date</label><input id="i-date" name="date" type="datetime-local" [(ngModel)]="incident.date" /></div>
      <div class="form-group"><label for="i-montant">Montant réel (€)</label><input id="i-montant" name="montant" inputmode="decimal" [(ngModel)]="incident.montant_reel" /></div>
      <div class="form-group"><label for="i-jours">Jours d'immobilisation</label><input id="i-jours" name="jours" inputmode="decimal" [(ngModel)]="incident.jours" /></div>
      <div class="form-group"><label for="i-piece">Pièce (PDF ou photo)</label>
        <input id="i-piece" name="piece" type="file" accept="application/pdf,image/jpeg,image/png,image/heic" (change)="piece = $any($event.target).files?.[0] ?? null" /></div>
      <div class="form-group"><label for="i-com">Commentaire</label><input id="i-com" name="com" [(ngModel)]="incident.commentaire" /></div>
      <div class="pleine"><button class="btn btn-secondary" type="submit" [disabled]="!incident.risque">Déclarer l'incident</button></div>
    </form>
    @if (proposition(); as p) {
      <div class="proposition" role="status">
        <p>Probabilité actuelle {{ pct(p.probabilite_actuelle) }} ; proposée d'après vos incidents : <strong>{{ pct(p.probabilite_proposee) }}</strong>
          <span class="mute">({{ p.incidents }} incident(s) pour {{ nombre(p.expositions) }} exposition(s))</span>.</p>
        <button class="btn btn-primary" type="button" (click)="appliquer(p)">Appliquer la probabilité proposée</button>
        <button class="btn btn-ghost" type="button" (click)="proposition.set(null)">Garder l'actuelle</button>
      </div>
    }
    @if (!incidents().length) { <p class="empty-msg">Aucun incident déclaré.</p> }
    @else {
      <table>
        <thead><tr><th>Date</th><th>Risque</th><th>Montant réel</th><th>Jours d'immobilisation</th><th>Pièce</th><th>Commentaire</th></tr></thead>
        <tbody>
          @for (i of incidents(); track i.id) {
            <tr>
              <td>{{ i.date | dateHeure }}</td><td>{{ i.risque_libelle }}</td><td class="mono">{{ i.montant_reel | euros }}</td>
              <td>{{ nombre(i.jours_immobilisation_reels) }}</td>
              <td>@if (i.a_une_piece) { <button class="btn btn-ghost" type="button" (click)="voirPiece(i)">Voir</button> }</td>
              <td>{{ i.commentaire }}</td>
            </tr>
          }
        </tbody>
      </table>
    }
  </section>
</div>`,
  styles: [STYLES_PAGES + `
.chiffre { font-size: var(--text-lg); }
.ajout { margin-top: var(--space-4); }
.proposition { border: 1px solid var(--border); border-radius: var(--radius-md); padding: var(--space-3); margin-bottom: var(--space-4); }
`],
})
export class RisquesComponent implements OnInit {
  private api = inject(DeplacementsService);
  protected risques = signal<Risque[]>([]);
  protected incidents = signal<Incident[]>([]);
  protected mensuel = signal<RisqueMensuel | null>(null);
  protected simulation = signal<Simulation | null>(null);
  protected proposition = signal<IncidentDeclare | null>(null);
  protected erreur = signal('');
  protected info = signal('');
  protected mois = moisCourant();
  protected categories = LIBELLES_CATEGORIE_RISQUE;
  protected unites = LIBELLES_UNITE_EXPOSITION;
  protected listeCategories = Object.entries(LIBELLES_CATEGORIE_RISQUE);
  protected listeUnites = Object.entries(LIBELLES_UNITE_EXPOSITION);
  protected pct = pct;
  protected nouveau = { libelle: '', categorie: 'autre' as CategorieRisque, unite_exposition: 'par_trajet' as UniteExposition };
  protected simu = { id: null as number | null, probabilite: '', montant_moyen: '', jours_immobilisation: '' };
  protected incident = { risque: null as number | null, date: '', montant_reel: '', jours: '', commentaire: '' };
  protected piece: File | null = null;

  ngOnInit(): void { this.chargerRisques(); this.chargerMensuel(); this.chargerIncidents(); }

  private ok(m: string): void { this.info.set(m); this.erreur.set(''); }
  private ko(e: unknown): void { this.erreur.set(messageErreur(e)); this.info.set(''); }
  nombre(v: string | number): string { return String(Number(v)).replace('.', ','); }
  private dec(v: string): string { return v.replace(',', '.').trim(); }

  chargerRisques(): void { this.api.risques().subscribe({ next: p => this.risques.set(p.results), error: e => this.ko(e) }); }
  chargerMensuel(): void { this.api.risqueMensuel(this.mois).subscribe({ next: m => this.mensuel.set(m), error: e => this.ko(e) }); }
  chargerIncidents(): void { this.api.incidents().subscribe({ next: p => this.incidents.set(p.results), error: () => {} }); }

  maj(r: Risque, champ: 'probabilite' | 'montant_moyen' | 'jours_immobilisation' | 'hausse_assurance_annuelle', v: string): void {
    this.api.modifierRisque(r.id, { [champ]: this.dec(v) || '0' }).subscribe({
      next: () => { this.ok(`« ${r.libelle} » enregistré.`); this.chargerRisques(); this.chargerMensuel(); },
      error: e => { this.ko(e); this.chargerRisques(); },
    });
  }

  activer(r: Risque, actif: boolean): void {
    this.api.modifierRisque(r.id, { actif }).subscribe({
      next: () => { this.ok(actif ? `« ${r.libelle} » activé.` : `« ${r.libelle} » désactivé.`); this.chargerRisques(); this.chargerMensuel(); },
      error: e => { this.ko(e); this.chargerRisques(); },
    });
  }

  creer(): void {
    this.api.creerRisque({ ...this.nouveau, probabilite: '0', actif: false }).subscribe({
      next: r => { this.nouveau = { libelle: '', categorie: 'autre', unite_exposition: 'par_trajet' }; this.ok(`Risque « ${r.libelle} » ajouté.`); this.chargerRisques(); },
      error: e => this.ko(e),
    });
  }

  supprimer(r: Risque): void {
    if (!window.confirm(`Supprimer le risque « ${r.libelle} » ?`)) return;
    this.api.supprimerRisque(r.id).subscribe({ next: () => { this.chargerRisques(); this.chargerMensuel(); }, error: e => this.ko(e) });
  }

  simuler(): void {
    const s = this.simu;
    const item: Record<string, unknown> = {};
    if (s.id) item['id'] = s.id;
    if (s.probabilite.trim()) item['probabilite'] = this.dec(s.probabilite);
    if (s.montant_moyen.trim()) item['montant_moyen'] = this.dec(s.montant_moyen);
    if (s.jours_immobilisation.trim()) item['jours_immobilisation'] = this.dec(s.jours_immobilisation);
    const autres = this.risques().filter(r => r.actif && r.id !== s.id).map(r => ({ id: r.id }));
    this.api.simuler(this.mois, [...autres, item] as Partial<Risque>[]).subscribe({
      next: x => { this.simulation.set(x); this.erreur.set(''); }, error: e => this.ko(e),
    });
  }

  declarer(): void {
    const i = this.incident;
    if (!i.risque) return;
    const date = i.date ? new Date(i.date).toISOString() : new Date().toISOString();
    this.api.declarerIncident({ date, risque: i.risque, montant_reel: this.dec(i.montant_reel) || '0',
                                jours_immobilisation_reels: this.dec(i.jours) || '0', commentaire: i.commentaire }, this.piece).subscribe({
      next: r => {
        this.incident = { risque: null, date: '', montant_reel: '', jours: '', commentaire: '' };
        this.piece = null;
        this.proposition.set(r);
        this.ok('Incident déclaré.');
        this.chargerIncidents();
      },
      error: e => this.ko(e),
    });
  }

  appliquer(p: IncidentDeclare): void {
    this.api.recalibrer(p.risque, p.probabilite_proposee).subscribe({
      next: () => { this.proposition.set(null); this.ok('Probabilité recalibrée.'); this.chargerRisques(); this.chargerMensuel(); },
      error: e => this.ko(e),
    });
  }

  voirPiece(i: Incident): void {
    this.api.pieceIncident(i.id).subscribe({ next: b => telecharger(b, `incident-${i.id}`), error: e => this.ko(e) });
  }
}
