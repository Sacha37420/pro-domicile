import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Observable } from 'rxjs';
import { RouterLink } from '@angular/router';
import { AccueilService } from '../../core/accueil.service';
import { messageErreur } from '../../core/erreurs';
import { AvisEnvoi, BADGE_GRAVITE, ElementATraiter, LienPaiement, lienAide } from '../../core/modeles';
import { PaiementsService } from '../../core/paiements.service';
import { RendezVousService } from '../../core/rendez-vous.service';
import { Avis, avis, bilanLien } from '../../shared/avis';
import { AvisComponent } from '../../shared/avis.component';

const TYPES: { valeur: string; libelle: string }[] = [
  { valeur: '', libelle: 'Tout' },
  { valeur: 'rdv_a_qualifier', libelle: 'RDV à qualifier' },
  { valeur: 'rdv_a_cloturer', libelle: 'RDV passés non clôturés' },
  { valeur: 'paiement_non_affecte', libelle: 'Paiements non affectés' },
  { valeur: 'suggestion_a_valider', libelle: 'Suggestions à valider' },
  { valeur: 'avance_non_payee', libelle: 'Avances non payées' },
  { valeur: 'annulation_sans_issue', libelle: 'Annulations sans issue' },
];

/** Liste unique « À traiter », calculée par le serveur à chaque lecture. */
@Component({
  selector: 'app-a-traiter',
  standalone: true,
  imports: [FormsModule, RouterLink, AvisComponent],
  template: `
<div class="page">
  <div class="page-header">
    <div><h1>À traiter</h1><p class="subtitle">{{ total() }} élément(s) attendent votre décision</p></div>
  </div>
  <div class="filtres">
    <div class="form-group">
      <label for="type">Afficher</label>
      <select id="type" [(ngModel)]="type" (ngModelChange)="charger()">
        @for (t of types; track t.valeur) { <option [value]="t.valeur">{{ t.libelle }}</option> }
      </select>
    </div>
  </div>
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
  <app-avis [avis]="echec()" />
  @if (info()) { <p class="success-msg" role="status">{{ info() }}</p> }
  <section class="card">
    @if (!elements().length && !erreur()) { <p class="empty-msg">Rien à traiter. Tout est à jour.</p> }
    <ul class="liste">
      @for (e of elements(); track $index) {
        <li>
          <span class="badge" [class]="badge[e.gravite] || 'badge-gray'">{{ e.gravite }}</span>
          <span class="texte">{{ e.texte }}</span>
          @if (e.action?.type === 'renvoyer_lien_paiement' && e.action?.email_client) {
            <button class="btn btn-secondary" type="button" (click)="envoyerLien(e)">{{ e.action?.lien_id ? 'Renvoyer le lien' : 'Envoyer un lien' }}</button>
          }
          <a class="btn btn-ghost" [routerLink]="e.lien">Ouvrir</a>
          @if (e.aide) { <a class="btn btn-ghost" [routerLink]="aide(e.aide).chemin" [fragment]="aide(e.aide).fragment">Comment corriger ?</a> }
        </li>
      }
    </ul>
  </section>
</div>`,
  styles: [`
.filtres { max-width: 360px; }
.liste { list-style: none; margin: 0; padding: 0; }
.liste li { display: flex; align-items: center; gap: var(--space-3); padding: var(--space-2) 0; border-bottom: 1px solid var(--border); min-height: 44px; }
.liste li:last-child { border-bottom: none; }
.texte { flex: 1; }
.btn { min-height: 44px; display: inline-flex; align-items: center; }
@media (max-width: 899px) { .liste li { flex-wrap: wrap; } .texte { flex-basis: 100%; order: 3; } }
`],
})
export class ATraiterComponent implements OnInit {
  protected aide = lienAide;
  private api = inject(PaiementsService);
  private accueil = inject(AccueilService);
  protected types = TYPES;
  protected badge = BADGE_GRAVITE;
  protected type = '';
  protected elements = signal<ElementATraiter[]>([]);
  protected total = signal(0);
  protected erreur = signal('');
  protected info = signal('');
  protected echec = signal<Avis | null>(null);
  private rdvApi = inject(RendezVousService);

  ngOnInit(): void { this.charger(); }

  /** Relance d'une avance non payée : renvoie le dernier lien, ou en crée un et l'envoie. */
  envoyerLien(e: ElementATraiter): void {
    const a = e.action;
    if (!a) return;
    const appel: Observable<LienPaiement & Partial<AvisEnvoi>> = a.lien_id ? this.rdvApi.renvoyerLienPaiement(a.rdv, a.lien_id) : this.rdvApi.creerLienPaiement(a.rdv, { envoyer_email: true });
    appel.subscribe({
      next: l => {
        const b = l.message ? bilanLien({ ...l, envoye_le: null }, true, window.location.origin) : null;
        this.info.set(b ? b.fait : 'Lien de paiement envoyé au client.');
        this.echec.set(b?.avis ?? null);
        this.charger();
      },
      error: err => { this.info.set(''); this.echec.set(avis(messageErreur(err), err?.error, window.location.origin)); },
    });
  }

  charger(): void {
    this.api.aTraiter(this.type || undefined).subscribe({
      next: r => {
        this.elements.set(r.elements);
        this.total.set(r.total);
        this.erreur.set('');
        if (!this.type) this.accueil.aTraiter.set(r.total);
      },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }
}
