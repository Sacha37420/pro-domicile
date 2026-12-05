import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ContexteService } from '../../core/contexte.service';
import { DeplacementsService } from '../../core/deplacements.service';
import { messageErreur } from '../../core/erreurs';
import { Energie, GenreVehicule, LIBELLES_ENERGIE, LIBELLES_GENRE_VEHICULE, MethodeCout, Vehicule } from '../../core/modeles';
import { STYLES_PAGES } from '../../shared/styles-pages';
import { BaremeKmComponent } from './bareme.component';

/** Véhicules : méthode de coût barème fiscal OU coût réel, un seul véhicule par défaut. */
@Component({
  selector: 'app-vehicules',
  standalone: true,
  imports: [FormsModule, BaremeKmComponent],
  template: `
<div class="page">
  <h1>Véhicules</h1>
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
  @if (info()) { <p class="success-msg" role="status">{{ info() }}</p> }
  <section class="card bloc" aria-labelledby="t-vehicules">
    <div class="entete">
      <h2 id="t-vehicules" class="titre-carte">Véhicules</h2>
      @if (!ctx.lectureSeule()) { <button class="btn btn-secondary" type="button" (click)="ouvert.set(!ouvert())">Nouveau véhicule</button> }
    </div>
    @if (ouvert()) {
      <form class="grille-form" (ngSubmit)="creer()">
        <div class="form-group"><label for="v-nom">Nom</label><input id="v-nom" name="nom" [(ngModel)]="form.nom" /></div>
        <div class="form-group"><label for="v-energie">Énergie</label>
          <select id="v-energie" name="energie" [(ngModel)]="form.energie">
            @for (e of energies; track e[0]) { <option [value]="e[0]">{{ e[1] }}</option> }
          </select></div>
        <div class="form-group"><label for="v-genre">Genre</label>
          <select id="v-genre" name="genre" [(ngModel)]="form.genre">
            @for (g of genres; track g[0]) { <option [value]="g[0]">{{ g[1] }}</option> }
          </select></div>
        <div class="form-group"><label for="v-cv">Puissance fiscale (CV)</label><input id="v-cv" name="cv" type="number" min="1" [(ngModel)]="form.puissance_fiscale" /></div>
        <div class="form-group"><label for="v-km">Km professionnels par an (estimés)</label><input id="v-km" name="km" type="number" min="1" [(ngModel)]="form.km_annuels_estimes" /></div>
        <div class="form-group"><label for="v-pro">Part d'usage pro (%)</label><input id="v-pro" name="pro" inputmode="decimal" [(ngModel)]="form.part_usage_pro_pct" /></div>
        <div class="form-group"><label for="v-methode">Méthode de coût</label>
          <select id="v-methode" name="methode" [(ngModel)]="form.methode_cout">
            <option value="bareme_fiscal">Barème fiscal</option><option value="cout_reel">Coût réel</option>
          </select></div>
        @if (form.methode_cout === 'cout_reel') {
          <div class="form-group"><label for="v-conso">Consommation aux 100 km (l ou kWh)</label><input id="v-conso" name="conso" inputmode="decimal" [(ngModel)]="form.consommation_100km" /></div>
          <div class="form-group"><label for="v-prix">Prix de l'énergie (€/l ou €/kWh)</label><input id="v-prix" name="prix" inputmode="decimal" [(ngModel)]="form.prix_energie" /></div>
          <div class="form-group"><label for="v-ent">Entretien (€/km)</label><input id="v-ent" name="ent" inputmode="decimal" [(ngModel)]="form.entretien_par_km" /></div>
          <div class="form-group"><label for="v-pneus">Pneus (€/km)</label><input id="v-pneus" name="pneus" inputmode="decimal" [(ngModel)]="form.pneus_par_km" /></div>
          <div class="form-group"><label for="v-ass">Assurance annuelle (€)</label><input id="v-ass" name="ass" inputmode="decimal" [(ngModel)]="form.assurance_annuelle" /></div>
          <div class="form-group"><label for="v-amort">Amortissement annuel (€)</label><input id="v-amort" name="amort" inputmode="decimal" [(ngModel)]="form.amortissement_annuel" /></div>
        }
        <div class="form-group"><label class="case"><input type="checkbox" name="defaut" [(ngModel)]="form.par_defaut" /> Véhicule par défaut</label></div>
        <div class="pleine"><button class="btn btn-primary" type="submit">Enregistrer le véhicule</button></div>
      </form>
    }
    @if (!vehicules().length) { <p class="empty-msg">Aucun véhicule : sans véhicule, seul le temps de trajet est compté.</p> }
    @else {
      <table>
        <thead><tr><th>Nom</th><th>Énergie</th><th>Genre</th><th>Puissance</th><th>Méthode</th><th>Km/an</th><th>Usage pro</th><th>Par défaut</th><th></th></tr></thead>
        <tbody>
          @for (v of vehicules(); track v.id) {
            <tr>
              <td>{{ v.nom }}</td><td>{{ energiesLib[v.energie] }}</td><td>{{ genresLib[v.genre] }}</td>
              <td>{{ v.puissance_fiscale }} CV</td><td>{{ v.methode_cout === 'cout_reel' ? 'Coût réel' : 'Barème fiscal' }}</td>
              <td class="mono">{{ v.km_annuels_estimes.toLocaleString('fr-FR') }}</td><td>{{ nombre(v.part_usage_pro_pct) }} %</td>
              <td>@if (v.par_defaut) { <span class="badge badge-green">Par défaut</span> }
                  @else if (!ctx.lectureSeule()) { <button class="btn btn-ghost" type="button" (click)="parDefaut(v)">Choisir</button> }</td>
              <td>@if (!ctx.lectureSeule()) { <button class="btn btn-ghost" type="button" (click)="supprimer(v)">Supprimer</button> }</td>
            </tr>
          }
        </tbody>
      </table>
    }
  </section>
  <app-bareme-km />
</div>`,
  styles: [STYLES_PAGES],
})
export class VehiculesComponent implements OnInit {
  private api = inject(DeplacementsService);
  protected ctx = inject(ContexteService);
  protected vehicules = signal<Vehicule[]>([]);
  protected erreur = signal('');
  protected info = signal('');
  protected ouvert = signal(false);
  protected energies = Object.entries(LIBELLES_ENERGIE);
  protected genres = Object.entries(LIBELLES_GENRE_VEHICULE);
  protected energiesLib = LIBELLES_ENERGIE;
  protected genresLib = LIBELLES_GENRE_VEHICULE;
  protected form = this.vide();

  private vide() {
    return { nom: '', energie: 'essence' as Energie, genre: 'voiture_particuliere' as GenreVehicule, puissance_fiscale: 4,
             km_annuels_estimes: 15000, part_usage_pro_pct: '100', methode_cout: 'bareme_fiscal' as MethodeCout,
             consommation_100km: '', prix_energie: '', entretien_par_km: '', pneus_par_km: '', assurance_annuelle: '',
             amortissement_annuel: '', par_defaut: false };
  }

  ngOnInit(): void { this.charger(); }

  charger(): void {
    this.api.vehicules().subscribe({ next: p => this.vehicules.set(p.results), error: e => this.ko(e) });
  }

  private ok(m: string): void { this.info.set(m); this.erreur.set(''); }
  private ko(e: unknown): void { this.erreur.set(messageErreur(e)); this.info.set(''); }
  nombre(v: string): string { return String(Number(v)).replace('.', ','); }

  creer(): void {
    const f = this.form;
    const dec = (v: string) => (v.trim() ? v.replace(',', '.').trim() : null);
    const corps: Partial<Vehicule> = {
      nom: f.nom, energie: f.energie, genre: f.genre, puissance_fiscale: f.puissance_fiscale, km_annuels_estimes: f.km_annuels_estimes,
      part_usage_pro_pct: dec(f.part_usage_pro_pct) ?? '100', methode_cout: f.methode_cout, par_defaut: f.par_defaut,
    };
    if (f.methode_cout === 'cout_reel') {
      Object.assign(corps, { consommation_100km: dec(f.consommation_100km), prix_energie: dec(f.prix_energie),
        entretien_par_km: dec(f.entretien_par_km), pneus_par_km: dec(f.pneus_par_km),
        assurance_annuelle: dec(f.assurance_annuelle), amortissement_annuel: dec(f.amortissement_annuel) });
    }
    this.api.creerVehicule(corps).subscribe({
      next: v => { this.form = this.vide(); this.ouvert.set(false); this.ok(`Véhicule « ${v.nom} » enregistré.`); this.charger(); },
      error: e => this.ko(e),
    });
  }

  parDefaut(v: Vehicule): void {
    this.api.modifierVehicule(v.id, { par_defaut: true }).subscribe({ next: () => this.charger(), error: e => this.ko(e) });
  }

  supprimer(v: Vehicule): void {
    if (!window.confirm(`Supprimer le véhicule « ${v.nom} » ? Ses trajets passés restent.`)) return;
    this.api.supprimerVehicule(v.id).subscribe({ next: () => { this.ok('Véhicule supprimé.'); this.charger(); }, error: e => this.ko(e) });
  }
}
