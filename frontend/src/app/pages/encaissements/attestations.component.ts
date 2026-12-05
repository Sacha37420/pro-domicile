import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { BonsCadeauxService } from '../../core/bons-cadeaux.service';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { telecharger } from '../../core/imports.service';
import { AttestationPlateforme, CanalVente } from '../../core/modeles';
import { PrestationsService } from '../../core/prestations.service';
import { EurosPipe } from '../../shared/format';

/** Attestations annuelles des plateformes : écart entre le montant déclaré et l'encaissé de l'app. */
@Component({
  selector: 'app-attestations',
  standalone: true,
  imports: [FormsModule, EurosPipe],
  template: `
<section class="card bloc" aria-labelledby="t-attest">
  <h2 id="t-attest" class="titre-carte">Attestations des plateformes</h2>
  <p class="mute">Chaque année, saisissez le montant de l'attestation de la plateforme : l'app affiche l'écart avec ce qu'elle a encaissé sur ce canal.</p>
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
  @if (attestations().length) {
    <table>
      <thead><tr><th>Année</th><th>Canal</th><th>Déclaré</th><th>Encaissé (app)</th><th>Écart</th><th></th></tr></thead>
      <tbody>
        @for (a of attestations(); track a.id) {
          <tr>
            <td>{{ a.annee }}</td><td>{{ a.canal_nom }}</td>
            <td class="mono">{{ a.montant_declare | euros }}</td><td class="mono">{{ a.total_app | euros }}</td>
            <td class="mono" [class.ecart]="+a.ecart !== 0">{{ a.ecart | euros }}</td>
            <td>@if (a.document) { <button class="btn btn-ghost" type="button" (click)="document(a)">Document</button> }</td>
          </tr>
        }
      </tbody>
    </table>
  } @else { <p class="empty-msg">Aucune attestation.</p> }
  @if (!ctx.lectureSeule()) {
    @if (plateformes().length) {
      <form class="ajout" (ngSubmit)="creer()">
        <div class="form-group"><label for="a-canal">Canal</label>
          <select id="a-canal" name="canal" [(ngModel)]="form.canal">
            @for (c of plateformes(); track c.id) { <option [ngValue]="c.id">{{ c.nom }}</option> }
          </select></div>
        <div class="form-group"><label for="a-annee">Année</label><input id="a-annee" name="annee" type="number" min="2000" [(ngModel)]="form.annee" /></div>
        <div class="form-group"><label for="a-montant">Montant déclaré (€)</label><input id="a-montant" name="montant" inputmode="decimal" [(ngModel)]="form.montant_declare" /></div>
        <div class="form-group"><label for="a-doc">Document (PDF ou image)</label>
          <input id="a-doc" name="doc" type="file" accept="application/pdf,image/jpeg,image/png" (change)="choisir($event)" /></div>
        <button class="btn btn-secondary" type="submit">Ajouter</button>
      </form>
    } @else { <p class="mute">Ajoutez d'abord un canal de vente de type « plateforme » (Réglages).</p> }
  }
</section>`,
  styles: [`
.bloc { margin-bottom: var(--space-4); overflow-x: auto; }
.titre-carte { font-size: var(--text-lg); margin-bottom: var(--space-3); }
.mute { color: var(--text-mute); font-size: var(--text-sm); }
.ecart { color: var(--danger); font-weight: 600; }
.ajout { display: flex; gap: var(--space-3); align-items: flex-end; flex-wrap: wrap; margin-top: var(--space-4); .form-group { margin-bottom: 0; } }
.btn { min-height: 44px; }
`],
})
export class AttestationsComponent implements OnInit {
  private api = inject(BonsCadeauxService);
  private prestationsApi = inject(PrestationsService);
  protected ctx = inject(ContexteService);
  protected attestations = signal<AttestationPlateforme[]>([]);
  private canaux = signal<CanalVente[]>([]);
  protected plateformes = computed(() => this.canaux().filter(c => c.type === 'plateforme'));
  protected erreur = signal('');
  protected form = { canal: null as number | null, annee: new Date().getFullYear() - 1, montant_declare: '' };
  private fichier: File | null = null;

  ngOnInit(): void {
    this.charger();
    this.prestationsApi.listerCanaux().subscribe({
      next: p => { this.canaux.set(p.results); this.form.canal = this.plateformes()[0]?.id ?? null; },
      error: () => {},
    });
  }

  charger(): void {
    this.api.attestations().subscribe({ next: p => this.attestations.set(p.results), error: e => this.erreur.set(messageErreur(e)) });
  }

  choisir(e: Event): void { this.fichier = (e.target as HTMLInputElement).files?.[0] ?? null; }

  creer(): void {
    if (!this.form.canal) { this.erreur.set('Choisissez le canal.'); return; }
    this.api.creerAttestation({ canal: this.form.canal, annee: Number(this.form.annee), montant_declare: this.form.montant_declare.replace(',', '.') },
      this.fichier).subscribe({
      next: () => { this.form.montant_declare = ''; this.fichier = null; this.erreur.set(''); this.charger(); },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }

  document(a: AttestationPlateforme): void {
    this.api.documentAttestation(a.id).subscribe({ next: b => telecharger(b, a.document.split('/').pop() || 'attestation'),
      error: e => this.erreur.set(messageErreur(e)) });
  }
}
