import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { AccueilService } from '../../core/accueil.service';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { Affectation, CandidatRapprochement, DiagnosticSources, LIBELLES_METHODE, LIBELLES_MOYEN, LIBELLES_STATUT, MethodeAffectation,
         Paiement } from '../../core/modeles';
import { PaiementsService } from '../../core/paiements.service';
import { DateHeurePipe, EurosPipe } from '../../shared/format';

/** Rapprochement : suggestions à valider ou rejeter ; paiements non affectés et RDV candidats notés. */
@Component({
  selector: 'app-rapprochement',
  standalone: true,
  imports: [FormsModule, RouterLink, EurosPipe, DateHeurePipe],
  template: `
<div class="page">
  <div class="page-header">
    <div><h1>Rapprochement</h1><p class="subtitle">Associer chaque paiement reçu au bon rendez-vous</p></div>
  </div>
  @if (message()) { <p class="success-msg" role="status">{{ message() }}</p> }
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }

  <section class="card bloc" aria-labelledby="t-sugg">
    <h2 id="t-sugg" class="titre-carte">Suggestions à valider ({{ suggestions().length }})</h2>
    @if (!suggestions().length) { <p class="empty-msg">Aucune suggestion en attente.</p> }
    <ul class="liste">
      @for (a of suggestions(); track a.id) {
        <li>
          <div class="texte">
            <strong>{{ a.paiement_montant | euros }}</strong> du {{ a.paiement_date | dateHeure }} {{ a.paiement_payeur }}
            → <a [routerLink]="['/rdv', a.rendez_vous]">RDV {{ a.rdv_code }}</a> ({{ a.rdv_client }}, {{ a.rdv_debut | dateHeure }})
            <div class="mute">Score {{ a.score }} — {{ a.raison }}</div>
          </div>
          @if (!ctx.lectureSeule()) {
            <button class="btn btn-primary" type="button" (click)="valider(a)">Valider</button>
            <button class="btn btn-ghost" type="button" (click)="rejeter(a)">Rejeter</button>
          }
        </li>
      }
    </ul>
  </section>

  <section class="card" aria-labelledby="t-non">
    <h2 id="t-non" class="titre-carte">Paiements non affectés ({{ total() }})</h2>
    @if (!paiements().length) { <p class="empty-msg">Tous les paiements sont affectés.</p> }
    @for (p of paiements(); track p.id) {
      <div class="paiement">
        <div class="gauche">
          <strong>{{ p.montant_brut | euros }}</strong> — {{ libMoyen[p.moyen] || p.moyen }}
          <div>{{ p.date_encaissement | dateHeure }} {{ p.payeur_nom }}</div>
          <div class="mute">{{ p.libelle }}</div>
          <div>Reste à affecter : {{ p.reste_a_affecter | euros }}</div>
        </div>
        <div class="droite">
          @if (!candidats()[p.id]?.length) { <p class="mute">Aucun rendez-vous candidat. Saisissez le code du RDV :</p> }
          @for (c of candidats()[p.id] || []; track c.rendez_vous) {
            <div class="candidat">
              <div class="texte">
                <a [routerLink]="['/rdv', c.rendez_vous]">RDV {{ c.code_reference }}</a> — {{ c.client }}, {{ c.debut | dateHeure }}
                ({{ libStatut[c.statut] }}, {{ c.montant_attendu_ttc | euros }})
                <div class="mute">Score {{ c.score }} — {{ c.raisons.join(' ; ') }}</div>
              </div>
              @if (!ctx.lectureSeule()) {
                <button class="btn btn-primary" type="button" (click)="associer(p, c)">Associer</button>
              }
            </div>
          }
          @if (!ctx.lectureSeule()) {
            <form class="code" (ngSubmit)="associerParId(p)">
              <label [for]="'rdv-' + p.id">N° du rendez-vous</label>
              <input [id]="'rdv-' + p.id" [name]="'rdv-' + p.id" inputmode="numeric" [(ngModel)]="saisies[p.id]" />
              <button class="btn btn-ghost" type="submit">Associer</button>
            </form>
          }
        </div>
      </div>
    }
  </section>

  @if (diagnostic(); as d) {
    <section class="card bloc diag" aria-labelledby="t-diag">
      <h2 id="t-diag" class="titre-carte">Diagnostic des sources</h2>
      <p class="mute">Paiements encaissés depuis le {{ d.du }} : comment chacun a trouvé son rendez-vous (dans l'ordre : lien, saisie depuis le RDV, code de référence, score).</p>
      @if (!d.par_source.length) { <p class="empty-msg">Aucun paiement sur la période.</p> }
      @else {
        <table>
          <thead><tr><th>Source</th><th>Paiements</th><th>Affectés</th>@for (m of methodes; track m[0]) { <th>{{ m[1] }}</th> }<th>En suggestion</th><th>Non affectés</th></tr></thead>
          <tbody>
            @for (s of d.par_source; track s.source) {
              <tr>
                <td>{{ s.libelle }}</td><td>{{ s.paiements }}</td><td>{{ s.taux_affectation_pct }} %</td>
                @for (m of methodes; track m[0]) { <td>{{ s.par_methode[m[0]].nombre }} <span class="mute">({{ s.par_methode[m[0]].pct }} %)</span></td> }
                <td>{{ s.en_suggestion }}</td><td>{{ s.non_affectes }}</td>
              </tr>
              @if (s.conseil) { <tr><td colspan="10" class="mute">Conseil — {{ s.libelle }} : {{ s.conseil }}</td></tr> }
            }
          </tbody>
        </table>
      }
    </section>
  }
</div>`,
  styles: [`
.bloc { margin-bottom: var(--space-4); }
.diag { overflow-x: auto; }
.titre-carte { font-size: var(--text-lg); margin-bottom: var(--space-3); }
.liste { list-style: none; margin: 0; padding: 0; }
.liste li, .candidat { display: flex; align-items: center; gap: var(--space-2); padding: var(--space-2) 0; border-bottom: 1px solid var(--border); }
.texte { flex: 1; }
.mute { color: var(--text-mute); font-size: var(--text-sm); }
.paiement { display: grid; grid-template-columns: 1fr 2fr; gap: var(--space-4); padding: var(--space-3) 0; border-bottom: 1px solid var(--border); }
.code { display: flex; align-items: center; gap: var(--space-2); margin-top: var(--space-2); input { max-width: 140px; } }
.btn, a { min-height: 44px; display: inline-flex; align-items: center; }
@media (max-width: 899px) { .paiement { grid-template-columns: 1fr; } .liste li, .candidat { flex-wrap: wrap; } }
`],
})
export class RapprochementComponent implements OnInit {
  private api = inject(PaiementsService);
  private accueil = inject(AccueilService);
  protected ctx = inject(ContexteService);
  protected libMoyen = LIBELLES_MOYEN;
  protected libStatut = LIBELLES_STATUT;
  protected suggestions = signal<Affectation[]>([]);
  protected paiements = signal<Paiement[]>([]);
  protected candidats = signal<Record<string, CandidatRapprochement[]>>({});
  protected total = signal(0);
  protected erreur = signal('');
  protected message = signal('');
  protected saisies: Record<number, string> = {};
  protected diagnostic = signal<DiagnosticSources | null>(null);
  protected methodes = Object.entries(LIBELLES_METHODE) as [MethodeAffectation, string][];

  ngOnInit(): void { this.charger(); }

  charger(): void {
    this.api.suggestions().subscribe({ next: p => this.suggestions.set(p.results), error: e => this.erreur.set(messageErreur(e)) });
    this.api.rapprochement().subscribe({
      next: r => { this.paiements.set(r.paiements); this.candidats.set(r.candidats); this.total.set(r.count); },
      error: e => this.erreur.set(messageErreur(e)),
    });
    this.api.diagnosticSources().subscribe({ next: d => this.diagnostic.set(d), error: () => {} });
    this.accueil.rafraichirCompteur();
  }

  private fait(texte: string): void { this.erreur.set(''); this.message.set(texte); this.charger(); }
  private echec(e: unknown): void { this.message.set(''); this.erreur.set(messageErreur(e)); }

  valider(a: Affectation): void {
    this.api.valider(a.id).subscribe({ next: () => this.fait(`Paiement affecté au RDV ${a.rdv_code}.`), error: e => this.echec(e) });
  }
  rejeter(a: Affectation): void {
    this.api.rejeter(a.id).subscribe({ next: () => this.fait('Suggestion rejetée : ce RDV ne sera plus proposé pour ce paiement.'), error: e => this.echec(e) });
  }
  associer(p: Paiement, c: CandidatRapprochement): void {
    this.api.affecter(p.id, c.rendez_vous).subscribe({ next: () => this.fait(`Paiement affecté au RDV ${c.code_reference}.`), error: e => this.echec(e) });
  }
  associerParId(p: Paiement): void {
    const id = Number(this.saisies[p.id]);
    if (!id) { this.echec(null); this.erreur.set('Indiquez le numéro du rendez-vous (visible dans son adresse /rdv/…).'); return; }
    this.api.affecter(p.id, id).subscribe({ next: () => this.fait('Paiement affecté.'), error: e => this.echec(e) });
  }
}
