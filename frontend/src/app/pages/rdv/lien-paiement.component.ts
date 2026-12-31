import { Component, OnInit, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { LienPaiement, NatureLien } from '../../core/modeles';
import { RendezVousService } from '../../core/rendez-vous.service';
import { Avis, avis, bilanLien } from '../../shared/avis';
import { AvisComponent } from '../../shared/avis.component';
import { DateHeurePipe, EurosPipe } from '../../shared/format';

/** « Lien de paiement » de la fiche RDV : crée un lien Stripe (avance ou solde) qui porte le RDV —
 *  le paiement reçu lui est affecté directement — et l'envoie au client par email si demandé. */
@Component({
  selector: 'app-lien-paiement',
  standalone: true,
  imports: [FormsModule, EurosPipe, DateHeurePipe, AvisComponent],
  template: `
<section class="card" aria-labelledby="t-lien">
  <h2 id="t-lien" class="titre-carte">Lien de paiement</h2>
  <app-avis [avis]="echec()" />
  @if (info()) { <p class="success-msg" role="status">{{ info() }}</p> }
  @if (!ctx.lectureSeule() && actif()) {
    <form class="ligne" (ngSubmit)="creer()">
      <label>Nature
        <select name="nature" [(ngModel)]="nature">
          <option value="">Avance (nature du RDV)</option><option value="arrhes">Arrhes</option>
          <option value="acompte">Acompte</option><option value="solde">Solde</option>
        </select></label>
      <label>Montant (€)<input name="montant" inputmode="decimal" [(ngModel)]="montant" placeholder="reste dû" /></label>
      <label class="case"><input type="checkbox" name="email" [(ngModel)]="envoyerEmail" /> Envoyer au client par email</label>
      <button class="btn btn-secondary" type="submit" [disabled]="enCours()">Créer le lien</button>
    </form>
  }
  @for (l of liens(); track l.id) {
    <div class="lien">
      <span>{{ l.nature }} · {{ l.montant | euros }} · créé le {{ l.cree_le | dateHeure }}@if (l.envoye_le) { · envoyé le {{ l.envoye_le | dateHeure }} }</span>
      <a [href]="l.url" target="_blank" rel="noopener noreferrer">Ouvrir</a>
      <button class="btn btn-ghost" type="button" (click)="copier(l)">Copier</button>
      @if (!ctx.lectureSeule() && actif()) { <button class="btn btn-ghost" type="button" (click)="renvoyer(l)">Envoyer par email</button> }
    </div>
  } @empty { <p class="mute">Aucun lien créé pour ce RDV.</p> }
</section>`,
  styles: [`
.ligne { display: flex; flex-wrap: wrap; gap: var(--space-3); align-items: flex-end; margin-bottom: var(--space-3); }
.ligne label { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); color: var(--text-mute); }
.ligne label.case { flex-direction: row; align-items: center; min-height: 44px; }
.ligne select, .ligne input:not([type=checkbox]) { min-height: 44px; }
.lien { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); min-height: 44px; border-top: 1px solid var(--border); }
.lien a { min-height: 44px; display: inline-flex; align-items: center; }
.btn { min-height: 44px; }
.mute { color: var(--text-mute); font-size: var(--text-sm); }
`],
})
export class LienPaiementComponent implements OnInit {
  private api = inject(RendezVousService);
  protected ctx = inject(ContexteService);
  readonly rdv = input.required<number>();
  readonly actif = input(true);
  protected liens = signal<LienPaiement[]>([]);
  protected echec = signal<Avis | null>(null);
  protected info = signal('');
  protected enCours = signal(false);
  protected nature: NatureLien | '' = '';
  protected montant = '';
  protected envoyerEmail = false;

  ngOnInit(): void { this.charger(); }

  charger(): void { this.api.liensPaiement(this.rdv()).subscribe({ next: l => this.liens.set(l), error: () => {} }); }

  creer(): void {
    const email = this.envoyerEmail;
    this.enCours.set(true);
    this.api.creerLienPaiement(this.rdv(), { ...(this.nature ? { nature: this.nature } : {}),
                                             ...(this.montant ? { montant: this.montant.replace(',', '.') } : {}),
                                             envoyer_email: email }).subscribe({
      next: l => { const b = bilanLien(l, email, window.location.origin);
                   this.enCours.set(false); this.info.set(b.fait); this.echec.set(b.avis);
                   this.montant = ''; this.charger(); },
      error: e => { this.enCours.set(false); this.refus(e); },
    });
  }

  private refus(e: unknown): void {
    this.info.set('');
    this.echec.set(avis(messageErreur(e), (e as { error?: unknown } | null)?.error, window.location.origin));
  }

  renvoyer(l: LienPaiement): void {
    this.api.renvoyerLienPaiement(this.rdv(), l.id).subscribe({
      next: () => { this.info.set('Lien envoyé au client.'); this.echec.set(null); this.charger(); },
      error: e => this.refus(e),
    });
  }

  copier(l: LienPaiement): void {
    navigator.clipboard?.writeText(l.url).then(() => this.info.set('Lien copié.'), () => this.info.set(l.url));
  }
}
