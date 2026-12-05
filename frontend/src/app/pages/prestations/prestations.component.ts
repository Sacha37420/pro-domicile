import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { PrestationsService } from '../../core/prestations.service';
import { ProfilService } from '../../core/profil.service';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { CategoriePrestation, ModelePrestation, Prestation, TAUX_TVA } from '../../core/modeles';
import { EurosPipe } from '../../shared/format';

@Component({
  selector: 'app-prestations',
  standalone: true,
  imports: [FormsModule, RouterLink, EurosPipe],
  templateUrl: './prestations.component.html',
  styleUrl: './prestations.component.scss',
})
export class PrestationsComponent implements OnInit {
  private api = inject(PrestationsService);
  private profil = inject(ProfilService);
  private router = inject(Router);
  protected ctx = inject(ContexteService);

  protected prestations = signal<Prestation[]>([]);
  protected categories = signal<CategoriePrestation[]>([]);
  protected modeles = signal<ModelePrestation[]>([]);
  protected coches = new Set<number>();
  protected archivees = false;
  protected erreur = signal('');
  protected info = signal('');
  protected taux = TAUX_TVA;
  protected nouvelle = { nom: '', duree_minutes: 60, prix_ttc: '', taux_tva: '20', categorie: null as number | null };
  protected nouvelleCategorie = '';
  protected panneau = signal<'' | 'nouvelle' | 'modeles'>('');

  ngOnInit(): void {
    this.charger();
    this.chargerCategories();
  }

  charger(): void {
    this.api.lister({ archivee: this.archivees }).subscribe({
      next: p => this.prestations.set(p.results), error: e => this.erreur.set(messageErreur(e)),
    });
  }

  chargerCategories(): void {
    this.api.listerCategories().subscribe({ next: p => this.categories.set(p.results), error: () => {} });
  }

  private ok(m: string): void { this.info.set(m); this.erreur.set(''); }
  private ko(e: unknown): void { this.erreur.set(messageErreur(e)); this.info.set(''); }

  ouvrirModeles(): void {
    this.panneau.set('modeles');
    this.coches.clear();
    this.profil.prestationsProposees().subscribe({ next: m => this.modeles.set(m), error: e => this.ko(e) });
  }

  basculer(id: number, coche: boolean): void {
    if (coche) this.coches.add(id); else this.coches.delete(id);
  }

  copierModeles(): void {
    if (!this.coches.size) { this.erreur.set('Cochez au moins un modèle.'); return; }
    this.api.depuisModeles([...this.coches]).subscribe({
      next: r => {
        this.ok(`${r.creees.length} prestation(s) ajoutée(s)` + (r.ignores.length ? `, ${r.ignores.length} déjà présente(s).` : '.'));
        this.panneau.set('');
        this.charger();
      },
      error: e => this.ko(e),
    });
  }

  creer(): void {
    this.api.creer({ ...this.nouvelle, taux_tva: this.nouvelle.taux_tva as Prestation['taux_tva'] }).subscribe({
      next: p => this.router.navigate(['/prestations', p.id]),
      error: e => this.ko(e),
    });
  }

  ajouterCategorie(): void {
    if (!this.nouvelleCategorie.trim()) return;
    this.api.creerCategorie({ nom: this.nouvelleCategorie, ordre: this.categories().length }).subscribe({
      next: () => { this.nouvelleCategorie = ''; this.chargerCategories(); this.ok('Catégorie ajoutée.'); },
      error: e => this.ko(e),
    });
  }

  renommerCategorie(c: CategoriePrestation, nom: string, ordre: string): void {
    this.api.modifierCategorie(c.id, { nom, ordre: Number(ordre) }).subscribe({
      next: () => { this.chargerCategories(); this.charger(); this.ok('Catégorie enregistrée.'); },
      error: e => this.ko(e),
    });
  }

  supprimerCategorie(c: CategoriePrestation): void {
    if (!window.confirm(`Supprimer la catégorie « ${c.nom} » ? Ses prestations restent, sans catégorie.`)) return;
    this.api.supprimerCategorie(c.id).subscribe({
      next: () => { this.chargerCategories(); this.charger(); }, error: e => this.ko(e),
    });
  }
}
