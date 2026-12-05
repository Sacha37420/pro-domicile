import { Component, OnInit, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { DeplacementsService } from '../../core/deplacements.service';
import { messageErreur } from '../../core/erreurs';
import { BaremeKm, GenreBareme, LIBELLES_GENRE_BAREME } from '../../core/modeles';
import { STYLES_PAGES } from '../../shared/styles-pages';

/** Barème kilométrique fiscal (liste commune). Lu par tous ; `edition` : saisie par un administrateur
 *  des barèmes des années suivantes, chaque ligne avec l'URL de sa source officielle. */
@Component({
  selector: 'app-bareme-km',
  standalone: true,
  imports: [FormsModule],
  template: `
<section class="card bloc" aria-labelledby="t-bareme">
  <div class="entete">
    <h2 id="t-bareme" class="titre-carte">Barème kilométrique fiscal</h2>
    <div class="actions">
      <select [(ngModel)]="annee" (ngModelChange)="charger()" aria-label="Année du barème">
        <option [ngValue]="null">Toutes les années</option>
        @for (a of annees(); track a) { <option [ngValue]="a">{{ a }}</option> }
      </select>
    </div>
  </div>
  <p class="mute">Coût annuel = a × d + b (d = km annuels), majoré pour un véhicule électrique. Un barème s'applique jusqu'à la publication d'un plus récent.</p>
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
  @if (edition()) {
    <form class="grille-form" (ngSubmit)="ajouter()">
      <div class="form-group"><label for="b-annee">Année</label><input id="b-annee" name="annee" type="number" [(ngModel)]="form.annee" /></div>
      <div class="form-group"><label for="b-genre">Genre</label>
        <select id="b-genre" name="genre" [(ngModel)]="form.genre">
          @for (g of genres; track g[0]) { <option [value]="g[0]">{{ g[1] }}</option> }
        </select></div>
      <div class="form-group"><label for="b-pmin">Puissance de… (CV)</label><input id="b-pmin" name="pmin" type="number" [(ngModel)]="form.puissance_min" /></div>
      <div class="form-group"><label for="b-pmax">à… (vide : et plus)</label><input id="b-pmax" name="pmax" type="number" [(ngModel)]="form.puissance_max" /></div>
      <div class="form-group"><label for="b-kmin">Tranche de… (km)</label><input id="b-kmin" name="kmin" type="number" [(ngModel)]="form.km_min" /></div>
      <div class="form-group"><label for="b-kmax">à… (vide : et plus)</label><input id="b-kmax" name="kmax" type="number" [(ngModel)]="form.km_max" /></div>
      <div class="form-group"><label for="b-a">a (€/km)</label><input id="b-a" name="a" inputmode="decimal" [(ngModel)]="form.coefficient_a" /></div>
      <div class="form-group"><label for="b-b">b (€)</label><input id="b-b" name="b" inputmode="decimal" [(ngModel)]="form.constante_b" /></div>
      <div class="form-group"><label for="b-maj">Majoration électrique (%)</label><input id="b-maj" name="maj" inputmode="decimal" [(ngModel)]="form.majoration_electrique_pct" /></div>
      <div class="form-group"><label for="b-src">Source officielle (URL)</label><input id="b-src" name="src" type="url" [(ngModel)]="form.source" /></div>
      <div class="form-group"><label for="b-pub">Publié le</label><input id="b-pub" name="pub" type="date" [(ngModel)]="form.publie_le" /></div>
      <div class="pleine"><button class="btn btn-secondary" type="submit">Ajouter la ligne</button></div>
    </form>
  }
  <table>
    <thead><tr><th>Année</th><th>Genre</th><th>Puissance</th><th>Tranche (km/an)</th><th>a</th><th>b</th><th>Élec.</th><th>Source</th>@if (edition()) { <th></th> }</tr></thead>
    <tbody>
      @for (b of lignes(); track b.id) {
        <tr>
          <td>{{ b.annee }}</td><td>{{ libelles[b.genre] }}</td>
          <td>{{ plage(b.puissance_min, b.puissance_max, ' CV') }}</td><td>{{ plage(b.km_min, b.km_max, '') }}</td>
          <td class="mono">{{ b.coefficient_a }}</td><td class="mono">{{ b.constante_b }}</td><td>+{{ nombre(b.majoration_electrique_pct) }} %</td>
          <td><a [href]="b.source" target="_blank" rel="noopener noreferrer">source</a>@if (b.publie_le) { <span class="mute"> {{ b.publie_le }}</span> }</td>
          @if (edition()) { <td><button class="btn btn-ghost" type="button" (click)="supprimer(b)">Supprimer</button></td> }
        </tr>
      }
    </tbody>
  </table>
</section>`,
  styles: [STYLES_PAGES],
})
export class BaremeKmComponent implements OnInit {
  readonly edition = input(false);
  private api = inject(DeplacementsService);
  protected lignes = signal<BaremeKm[]>([]);
  protected annees = signal<number[]>([]);
  protected erreur = signal('');
  protected annee: number | null = null;
  protected libelles = LIBELLES_GENRE_BAREME;
  protected genres = Object.entries(LIBELLES_GENRE_BAREME);
  protected form = this.vide();

  private vide() {
    return { annee: new Date().getFullYear(), genre: 'voiture' as GenreBareme, puissance_min: 0, puissance_max: null as number | null,
             km_min: 0, km_max: null as number | null, coefficient_a: '', constante_b: '0', majoration_electrique_pct: '20',
             source: '', publie_le: '' };
  }

  ngOnInit(): void {
    this.api.bareme({ page: 1 }).subscribe({
      next: p => {
        const annees = [...new Set(p.results.map(b => b.annee))].sort((a, b) => b - a);
        this.annees.set(annees);
        this.annee = annees[0] ?? null;
        this.charger();
      },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }

  charger(): void {
    this.api.bareme({ annee: this.annee }).subscribe({ next: p => this.lignes.set(p.results), error: e => this.erreur.set(messageErreur(e)) });
  }

  nombre(v: string): string { return String(Number(v)).replace('.', ','); }
  plage(min: number, max: number | null, unite: string): string {
    if (max === null) return `${min ? min.toLocaleString('fr-FR') : 0}${unite} et plus`;
    return min === 0 ? `jusqu'à ${max.toLocaleString('fr-FR')}${unite}` : `${min.toLocaleString('fr-FR')} à ${max.toLocaleString('fr-FR')}${unite}`;
  }

  ajouter(): void {
    const f = this.form;
    this.api.creerLigneBareme({ ...f, coefficient_a: f.coefficient_a.replace(',', '.'), constante_b: f.constante_b.replace(',', '.'),
                                majoration_electrique_pct: f.majoration_electrique_pct.replace(',', '.'), publie_le: f.publie_le || null }).subscribe({
      next: () => { this.erreur.set(''); this.annee = f.annee; this.ngOnInit(); },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }

  supprimer(b: BaremeKm): void {
    if (!window.confirm(`Supprimer cette ligne du barème ${b.annee} ?`)) return;
    this.api.supprimerLigneBareme(b.id).subscribe({ next: () => this.charger(), error: e => this.erreur.set(messageErreur(e)) });
  }
}
