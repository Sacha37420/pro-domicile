import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { AccueilService } from '../../core/accueil.service';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { LIBELLES_MOYEN, LIBELLES_NATURE, MOYENS_MANUELS, Paiement, VerificationChaine } from '../../core/modeles';
import { PaiementsService } from '../../core/paiements.service';
import { AttestationsComponent } from './attestations.component';
import { BonsCadeauxComponent } from './bons-cadeaux.component';
import { DateHeurePipe, EurosPipe, depuisSaisie, versSaisie } from '../../shared/format';

/** Journal des paiements (lecture seule) et saisie d'un paiement manuel ou d'une correction. */
@Component({
  selector: 'app-encaissements',
  standalone: true,
  imports: [FormsModule, RouterLink, EurosPipe, DateHeurePipe, BonsCadeauxComponent, AttestationsComponent],
  template: `
<div class="page">
  <div class="page-header">
    <div><h1>Encaissements</h1><p class="subtitle">{{ total() }} paiement(s) — un paiement ne se modifie jamais : on le corrige.</p></div>
    <div class="actions">
      <button class="btn btn-ghost" type="button" (click)="verifier()">Vérifier la chaîne</button>
      @if (!ctx.lectureSeule()) {
        <button class="btn btn-primary" type="button" (click)="ouvrir(null)">Saisir un paiement</button>
      }
    </div>
  </div>

  @if (chaine(); as c) {
    <p [class]="c.intacte ? 'success-msg' : 'error-msg'" role="status">
      @if (c.intacte) { Chaîne intacte : aucun paiement n'a été modifié depuis sa saisie. }
      @else { Chaîne rompue au paiement n° {{ c.paiement_en_cause }} : un paiement a été modifié hors de l'application. }
    </p>
  }

  @if (ouvert()) {
    <section class="card bloc" aria-labelledby="t-saisie">
      <h2 id="t-saisie" class="titre-carte">{{ corrige() ? 'Correction du paiement n° ' + corrige()!.id : 'Nouveau paiement' }}</h2>
      @if (corrige(); as c) {
        <p class="aide">Paiement d'origine : {{ c.montant_brut | euros }}. Saisissez un montant négatif (par exemple −{{ c.montant_brut }}).</p>
      }
      <form class="grille-form" (ngSubmit)="saisir()">
        <div class="form-group"><label for="p-moyen">Moyen</label>
          <select id="p-moyen" name="moyen" [(ngModel)]="form.moyen">
            @for (m of moyens; track m.valeur) { <option [value]="m.valeur">{{ m.libelle }}</option> }
          </select></div>
        <div class="form-group"><label for="p-nature">Nature</label>
          <select id="p-nature" name="nature" [(ngModel)]="form.nature">
            <option value="solde">Solde</option><option value="arrhes">Arrhes</option><option value="acompte">Acompte</option>
            <option value="pourboire">Pourboire</option><option value="versement_plateforme">Versement de plateforme</option>
            <option value="autre">Autre</option>
          </select></div>
        <div class="form-group"><label for="p-montant">Montant (€)</label>
          <input id="p-montant" name="montant" inputmode="decimal" [(ngModel)]="form.montant_brut" required /></div>
        <div class="form-group"><label for="p-date">Encaissé le</label>
          <input id="p-date" name="date" type="datetime-local" [(ngModel)]="form.date" required /></div>
        <div class="form-group"><label for="p-payeur">Payeur</label>
          <input id="p-payeur" name="payeur" [(ngModel)]="form.payeur_nom" /></div>
        <div class="form-group"><label for="p-libelle">Libellé ou message (code du RDV)</label>
          <input id="p-libelle" name="libelle" [(ngModel)]="form.libelle" /></div>
        @if (erreurSaisie()) { <p class="error-msg pleine" role="alert">{{ erreurSaisie() }}</p> }
        <div class="pleine actions">
          <button class="btn btn-primary" type="submit" [disabled]="envoi()">{{ envoi() ? 'Enregistrement…' : 'Enregistrer' }}</button>
          <button class="btn btn-ghost" type="button" (click)="ouvert.set(false)">Annuler</button>
        </div>
      </form>
    </section>
  }

  <div class="filtres">
    <div class="form-group"><label for="f-nature">Nature</label>
      <select id="f-nature" [(ngModel)]="filtreNature" (ngModelChange)="charger()">
        <option value="">Toutes</option>
        @for (n of natures; track n[0]) { <option [value]="n[0]">{{ n[1] }}</option> }
      </select></div>
    <div class="form-group"><label for="f-non">Affectation</label>
      <select id="f-non" [(ngModel)]="nonAffectes" (ngModelChange)="charger()">
        <option [ngValue]="false">Tous les paiements</option><option [ngValue]="true">Non affectés seulement</option>
      </select></div>
  </div>

  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
  @if (succes()) { <p class="success-msg" role="status">{{ succes() }}</p> }
  <section class="card">
    @if (!paiements().length && !erreur()) { <p class="empty-msg">Aucun paiement.</p> }
    @if (paiements().length) {
      <div class="defile">
      <table>
        <thead><tr><th>Date</th><th>Moyen</th><th>Nature</th><th>Payeur / libellé</th><th class="num">Montant</th><th>Affecté à</th><th></th></tr></thead>
        <tbody>
          @for (p of paiements(); track p.id) {
            <tr>
              <td>{{ p.date_encaissement | dateHeure }}</td>
              <td>{{ libMoyen[p.moyen] || p.moyen }}</td>
              <td>{{ libNature[p.nature] || p.nature }}@if (p.corrige) { <span class="badge badge-gray">correction n° {{ p.corrige }}</span> }</td>
              <td>{{ p.payeur_nom }} <span class="mute">{{ p.libelle }}</span></td>
              <td class="num">{{ p.montant_brut | euros }}</td>
              <td>
                @for (a of p.affectations; track a.id) {
                  @if (a.validee) { <a [routerLink]="['/rdv', a.rendez_vous]">{{ a.rdv_code }}</a> ({{ a.montant_affecte | euros }}) }
                }
                @if (+p.reste_a_affecter > 0) { <a class="badge badge-yellow" routerLink="/rapprochement">{{ p.reste_a_affecter | euros }} à affecter</a> }
              </td>
              <td>@if (!ctx.lectureSeule() && +p.montant_brut > 0) {
                <button class="btn btn-ghost" type="button" (click)="ouvrir(p)">Corriger</button> }</td>
            </tr>
          }
        </tbody>
      </table>
      </div>
    }
    @if (suivante()) { <button class="btn btn-ghost plus" type="button" (click)="charger(page + 1)">Afficher plus</button> }
  </section>

  <app-bons-cadeaux />
  <app-attestations />
</div>`,
  styles: [`
.actions { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.bloc { margin-bottom: var(--space-4); }
.titre-carte { font-size: var(--text-lg); margin-bottom: var(--space-3); }
.aide { color: var(--text-mute); margin-bottom: var(--space-3); }
.grille-form { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 0 var(--space-4); .pleine { grid-column: 1 / -1; } }
.filtres { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-4); max-width: 640px; }
.defile { overflow-x: auto; }
.num { text-align: right; white-space: nowrap; }
.mute { color: var(--text-mute); }
.plus { margin-top: var(--space-3); }
.btn, td a { min-height: 44px; display: inline-flex; align-items: center; }
@media (max-width: 899px) { .grille-form, .filtres { grid-template-columns: 1fr; } }
`],
})
export class EncaissementsComponent implements OnInit {
  private api = inject(PaiementsService);
  private accueil = inject(AccueilService);
  protected ctx = inject(ContexteService);
  protected moyens = MOYENS_MANUELS;
  protected libMoyen = LIBELLES_MOYEN;
  protected libNature = LIBELLES_NATURE;
  protected natures = Object.entries(LIBELLES_NATURE);
  protected paiements = signal<Paiement[]>([]);
  protected total = signal(0);
  protected suivante = signal(false);
  protected erreur = signal('');
  protected erreurSaisie = signal('');
  /** Envoi en cours : un paiement est immuable, une double soumission en créerait deux. */
  protected envoi = signal(false);
  protected succes = signal('');
  protected ouvert = signal(false);
  protected corrige = signal<Paiement | null>(null);
  protected chaine = signal<VerificationChaine | null>(null);
  protected filtreNature = '';
  protected nonAffectes = false;
  protected page = 1;
  protected form = this.vide();

  ngOnInit(): void { this.charger(); }

  private vide() {
    return { moyen: 'especes', nature: 'solde', montant_brut: '', date: versSaisie(new Date()), payeur_nom: '', libelle: '' };
  }

  charger(page = 1): void {
    this.page = page;
    this.api.lister({ nature: this.filtreNature, non_affectes: this.nonAffectes || undefined, page }).subscribe({
      next: p => {
        this.paiements.set(page === 1 ? p.results : [...this.paiements(), ...p.results]);
        this.total.set(p.count);
        this.suivante.set(!!p.next);
        this.erreur.set('');
      },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }

  ouvrir(p: Paiement | null): void {
    this.succes.set('');
    this.corrige.set(p);
    this.form = this.vide();
    if (p) { this.form.moyen = this.moyens.some(m => m.valeur === p.moyen) ? p.moyen : 'autre'; this.form.montant_brut = `-${p.montant_brut}`; }
    this.erreurSaisie.set('');
    this.ouvert.set(true);
  }

  saisir(): void {
    if (this.envoi()) return;
    if (!this.form.date) { this.erreurSaisie.set('Indiquez la date et l’heure de l’encaissement.'); return; }
    const montant = this.form.montant_brut.replace(',', '.').replace('−', '-').trim();
    if (!montant || isNaN(Number(montant))) { this.erreurSaisie.set('Indiquez un montant (par exemple 45,00).'); return; }
    this.envoi.set(true);
    this.api.saisir({
      moyen: this.form.moyen, nature: this.form.nature, montant_brut: montant,
      date_encaissement: depuisSaisie(this.form.date), payeur_nom: this.form.payeur_nom, libelle: this.form.libelle,
      corrige: this.corrige()?.id ?? null,
    }).subscribe({
      next: () => {
        this.envoi.set(false); this.ouvert.set(false); this.succes.set('Paiement enregistré.');
        this.charger(); this.accueil.rafraichirCompteur();
      },
      error: e => { this.envoi.set(false); this.erreurSaisie.set(messageErreur(e)); },
    });
  }

  verifier(): void {
    this.api.verifierChaine().subscribe({ next: c => this.chaine.set(c), error: e => this.erreur.set(messageErreur(e)) });
  }
}
