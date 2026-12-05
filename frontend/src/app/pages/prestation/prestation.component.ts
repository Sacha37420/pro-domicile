import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { PrestationsService } from '../../core/prestations.service';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { CanalVente, CategoriePrestation, HistoriquePrix, Prestation, PrixCanal, TAUX_TVA, VariantePrestation } from '../../core/modeles';
import { DateHeurePipe, EurosPipe } from '../../shared/format';
import { RecetteComponent } from './recette.component';

/** Fiche prestation, avec sa recette (produits consommés) et son coût de revient (lot 9) ;
 *  le coût du temps arrive avec la rentabilité (lot 13). */
@Component({
  selector: 'app-prestation',
  standalone: true,
  imports: [FormsModule, RouterLink, EurosPipe, DateHeurePipe, RecetteComponent],
  templateUrl: './prestation.component.html',
  styleUrl: './prestation.component.scss',
})
export class PrestationComponent implements OnInit {
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private api = inject(PrestationsService);
  protected ctx = inject(ContexteService);

  protected prestation = signal<Prestation | null>(null);
  protected variantes = signal<VariantePrestation[]>([]);
  protected prixCanaux = signal<PrixCanal[]>([]);
  protected canaux = signal<CanalVente[]>([]);
  protected categories = signal<CategoriePrestation[]>([]);
  protected historique = signal<HistoriquePrix[]>([]);
  protected erreur = signal('');
  protected info = signal('');
  protected proposerArchivage = signal(false);
  protected taux = TAUX_TVA;
  protected form: Partial<Prestation> = {};
  protected nouvelleVariante = { libelle: '', duree_minutes: 30, prix_ttc: '' };
  protected nouveauPrix = { canal: null as number | null, prix_ttc: '' };

  private get id(): number { return Number(this.route.snapshot.paramMap.get('id')); }

  ngOnInit(): void {
    this.charger();
    this.api.listerCanaux().subscribe({ next: p => this.canaux.set(p.results), error: () => {} });
    this.api.listerCategories().subscribe({ next: p => this.categories.set(p.results), error: () => {} });
  }

  charger(): void {
    this.api.lire(this.id).subscribe({
      next: p => { this.prestation.set(p); this.form = { ...p }; },
      error: e => this.ko(e),
    });
    this.api.variantes(this.id).subscribe({ next: v => this.variantes.set(v), error: () => {} });
    this.api.listerPrixCanal(this.id).subscribe({ next: p => this.prixCanaux.set(p.results), error: () => {} });
    this.api.historiquePrix(this.id).subscribe({ next: p => this.historique.set(p.results), error: () => {} });
  }

  private ok(m: string): void { this.info.set(m); this.erreur.set(''); }
  private ko(e: unknown): void { this.erreur.set(messageErreur(e)); this.info.set(''); }

  nomCanal(id: number): string { return this.canaux().find(c => c.id === id)?.nom ?? `Canal ${id}`; }

  /** Règle « Changement de prix historisé » : on demande si les RDV futurs suivent (défaut : non). */
  private demanderSuivi(prixAvant: string, prixApres: string | undefined, tvaChange = false): boolean {
    if ((prixApres === undefined || Number(prixAvant) === Number(prixApres)) && !tvaChange) return false;
    return window.confirm('Le prix change. Les rendez-vous futurs déjà pris (non clôturés) doivent-ils suivre ce nouveau prix ?\n\n'
      + 'OK : ils suivent. Annuler : ils gardent leur prix (les rendez-vous passés ne changent jamais).');
  }

  enregistrer(): void {
    const p = this.prestation()!;
    const f = this.form;
    const suivent = this.demanderSuivi(p.prix_ttc, f.prix_ttc, f.taux_tva !== p.taux_tva);
    this.api.modifier(this.id, {
      nom: f.nom, duree_minutes: f.duree_minutes, prix_ttc: f.prix_ttc, taux_tva: f.taux_tva, active: f.active,
      avance_mode: f.avance_mode, avance_valeur: f.avance_mode ? f.avance_valeur : null, categorie: f.categorie,
      rdv_futurs_suivent: suivent,
    }).subscribe({ next: () => { this.ok('Prestation enregistrée.'); this.charger(); }, error: e => this.ko(e) });
  }

  dupliquer(): void {
    this.api.dupliquer(this.id).subscribe({
      next: r => { this.router.navigate(['/prestations', r.prestation]).then(() => this.charger()); this.ok('Copie créée.'); },
      error: e => this.ko(e),
    });
  }

  archiver(archivee: boolean): void {
    this.api.archiver(this.id, archivee).subscribe({
      next: () => { this.proposerArchivage.set(false); this.ok(archivee ? 'Prestation archivée.' : 'Prestation désarchivée.'); this.charger(); },
      error: e => this.ko(e),
    });
  }

  supprimer(): void {
    if (!window.confirm('Supprimer cette prestation ?')) return;
    this.api.supprimer(this.id).subscribe({
      next: () => this.router.navigate(['/prestations']),
      error: e => { this.ko(e); this.proposerArchivage.set(e?.error?.proposition === 'archiver'); },
    });
  }

  ajouterVariante(): void {
    this.api.ajouterVariante(this.id, this.nouvelleVariante).subscribe({
      next: () => { this.nouvelleVariante = { libelle: '', duree_minutes: 30, prix_ttc: '' }; this.charger(); this.ok('Variante ajoutée.'); },
      error: e => this.ko(e),
    });
  }

  modifierVariante(v: VariantePrestation, libelle: string, duree: string, prix: string, active: boolean): void {
    const suivent = this.demanderSuivi(v.prix_ttc, prix);
    this.api.modifierVariante(v.id, { libelle, duree_minutes: Number(duree), prix_ttc: prix, active, rdv_futurs_suivent: suivent })
      .subscribe({ next: () => { this.charger(); this.ok('Variante enregistrée.'); }, error: e => this.ko(e) });
  }

  archiverVariante(v: VariantePrestation): void {
    this.api.modifierVariante(v.id, { archivee: !v.archivee }).subscribe({ next: () => this.charger(), error: e => this.ko(e) });
  }

  supprimerVariante(v: VariantePrestation): void {
    if (!window.confirm(`Supprimer la variante « ${v.libelle} » ?`)) return;
    this.api.supprimerVariante(v.id).subscribe({ next: () => this.charger(), error: e => this.ko(e) });
  }

  ajouterPrixCanal(): void {
    if (!this.nouveauPrix.canal) return;
    this.api.creerPrixCanal({ prestation: this.id, canal: this.nouveauPrix.canal, prix_ttc: this.nouveauPrix.prix_ttc || null })
      .subscribe({ next: () => { this.nouveauPrix = { canal: null, prix_ttc: '' }; this.charger(); }, error: e => this.ko(e) });
  }

  modifierPrixCanal(pc: PrixCanal, prix: string): void {
    this.api.modifierPrixCanal(pc.id, { prix_ttc: prix || null }).subscribe({ next: () => { this.charger(); this.ok('Prix enregistré.'); }, error: e => this.ko(e) });
  }

  supprimerPrixCanal(pc: PrixCanal): void {
    this.api.supprimerPrixCanal(pc.id).subscribe({ next: () => this.charger(), error: e => this.ko(e) });
  }
}
