import { Component, OnInit, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { messageErreur } from '../../core/erreurs';
import { LIBELLES_NATURE_ACTIVITE, SeuilTVA } from '../../core/modeles';
import { TvaService } from '../../core/tva.service';
import { EurosPipe } from '../../shared/format';
import { STYLES_PAGES } from '../../shared/styles-pages';

/** Seuils de franchise en base de TVA (liste commune). `edition` : saisie par un administrateur des
 *  seuils des années suivantes, chaque ligne avec l'URL de sa source officielle. */
@Component({
  selector: 'app-seuils-tva',
  standalone: true,
  imports: [FormsModule, EurosPipe],
  template: `
<section class="card bloc" aria-labelledby="t-seuils">
  <h2 id="t-seuils" class="titre-carte">Seuils de franchise en base de TVA</h2>
  <p class="mute">Jamais codés en dur : recopiés depuis la source officielle, avec son adresse. Sans seuil de l'année, une alerte apparaît chez les professionnels en franchise.</p>
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
  @if (edition()) {
    <form class="grille-form" (ngSubmit)="ajouter()">
      <div class="form-group"><label for="s-annee">Année</label><input id="s-annee" name="annee" type="number" [(ngModel)]="form.annee" /></div>
      <div class="form-group"><label for="s-nature">Nature d'activité</label>
        <select id="s-nature" name="nature" [(ngModel)]="form.nature_activite">
          @for (n of listeNatures; track n[0]) { <option [value]="n[0]">{{ n[1] }}</option> }
        </select></div>
      <div class="form-group"><label for="s-seuil">Seuil (€)</label><input id="s-seuil" name="seuil" inputmode="decimal" [(ngModel)]="form.seuil_franchise" /></div>
      <div class="form-group"><label for="s-maj">Seuil majoré (€)</label><input id="s-maj" name="maj" inputmode="decimal" [(ngModel)]="form.seuil_majore" /></div>
      <div class="form-group"><label for="s-src">Source officielle (URL)</label><input id="s-src" name="src" type="url" [(ngModel)]="form.source" /></div>
      <div class="form-group"><label for="s-verif">Vérifiée le</label><input id="s-verif" name="verif" type="date" [(ngModel)]="form.verifie_le" /></div>
      <div class="pleine"><button class="btn btn-secondary" type="submit">Ajouter le seuil</button></div>
    </form>
  }
  <table>
    <thead><tr><th>Année</th><th>Nature</th><th>Seuil</th><th>Seuil majoré</th><th>Source</th>@if (edition()) { <th></th> }</tr></thead>
    <tbody>
      @for (s of seuils(); track s.id) {
        <tr>
          <td>{{ s.annee }}</td><td>{{ natures[s.nature_activite] }}</td>
          <td class="mono">{{ s.seuil_franchise | euros }}</td><td class="mono">{{ s.seuil_majore | euros }}</td>
          <td><a [href]="s.source" target="_blank" rel="noopener noreferrer">source</a>@if (s.verifie_le) { <span class="mute"> {{ s.verifie_le }}</span> }</td>
          @if (edition()) { <td><button class="btn btn-ghost" type="button" (click)="supprimer(s)">Supprimer</button></td> }
        </tr>
      }
    </tbody>
  </table>
</section>`,
  styles: [STYLES_PAGES],
})
export class SeuilsTvaComponent implements OnInit {
  private api = inject(TvaService);
  readonly edition = input(false);
  protected seuils = signal<SeuilTVA[]>([]);
  protected erreur = signal('');
  protected natures = LIBELLES_NATURE_ACTIVITE;
  protected listeNatures = Object.entries(LIBELLES_NATURE_ACTIVITE);
  protected form = this.vide();

  private vide() {
    return { annee: new Date().getFullYear() + 1, nature_activite: 'prestations_services' as SeuilTVA['nature_activite'],
             seuil_franchise: '', seuil_majore: '', source: '', verifie_le: '' };
  }

  ngOnInit(): void { this.charger(); }

  charger(): void {
    this.api.seuils().subscribe({ next: p => this.seuils.set(p.results), error: e => this.erreur.set(messageErreur(e)) });
  }

  ajouter(): void {
    const v = this.form;
    this.api.creerSeuil({ annee: Number(v.annee), nature_activite: v.nature_activite,
                          seuil_franchise: v.seuil_franchise.replace(',', '.'),
                          seuil_majore: v.seuil_majore ? v.seuil_majore.replace(',', '.') : null,
                          source: v.source, verifie_le: v.verifie_le || null }).subscribe({
      next: () => { this.form = this.vide(); this.erreur.set(''); this.charger(); },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }

  supprimer(s: SeuilTVA): void {
    if (!window.confirm(`Supprimer le seuil ${s.annee} (${this.natures[s.nature_activite]}) ?`)) return;
    this.api.supprimerSeuil(s.id).subscribe({ next: () => this.charger(), error: e => this.erreur.set(messageErreur(e)) });
  }
}
