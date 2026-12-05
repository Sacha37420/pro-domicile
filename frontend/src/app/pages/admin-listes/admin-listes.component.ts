import { BaremeKmComponent } from '../deplacements/bareme.component';
import { SeuilsTvaComponent } from '../tva/seuils.component';
import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ReferentielsService } from '../../core/referentiels.service';
import { messageErreur } from '../../core/erreurs';
import { Metier, ModelePrestation, TAUX_TVA } from '../../core/modeles';

/** Listes communes (groupe admins). Barème kilométrique et seuils de TVA s'ajoutent aux lots 10
 *  et 12, avec leurs données copiées des sources officielles. */
@Component({
  selector: 'app-admin-listes',
  standalone: true,
  imports: [BaremeKmComponent, SeuilsTvaComponent, FormsModule],
  templateUrl: './admin-listes.component.html',
  styleUrl: './admin-listes.component.scss',
})
export class AdminListesComponent implements OnInit {
  private api = inject(ReferentielsService);
  protected metiers = signal<Metier[]>([]);
  protected modeles = signal<ModelePrestation[]>([]);
  protected filtreMetier: number | null = null;
  protected erreur = signal('');
  protected info = signal('');
  protected taux = TAUX_TVA;
  protected nouveauMetier = { nom: '', slug: '', donnees_sante_possibles: false };
  protected nouveauModele = { nom: '', duree_minutes: 60, taux_tva: '20' };

  ngOnInit(): void { this.chargerMetiers(); this.chargerModeles(); }

  private ok(m: string): void { this.info.set(m); this.erreur.set(''); }
  private ko(e: unknown): void { this.erreur.set(messageErreur(e)); this.info.set(''); }

  chargerMetiers(): void { this.api.listerMetiers().subscribe({ next: p => this.metiers.set(p.results), error: e => this.ko(e) }); }
  chargerModeles(): void {
    this.api.listerModeles(this.filtreMetier ?? undefined).subscribe({ next: p => this.modeles.set(p.results), error: e => this.ko(e) });
  }

  creerMetier(): void {
    this.api.creerMetier(this.nouveauMetier).subscribe({
      next: () => { this.nouveauMetier = { nom: '', slug: '', donnees_sante_possibles: false }; this.chargerMetiers(); this.ok('Métier ajouté.'); },
      error: e => this.ko(e),
    });
  }

  modifierMetier(m: Metier, nom: string, ordre: string, actif: boolean, sante: boolean): void {
    this.api.modifierMetier(m.id, { nom, ordre_affichage: Number(ordre), actif, donnees_sante_possibles: sante })
      .subscribe({ next: () => { this.chargerMetiers(); this.ok('Métier enregistré.'); }, error: e => this.ko(e) });
  }

  supprimerMetier(m: Metier): void {
    if (!window.confirm(`Supprimer le métier « ${m.nom} » ?`)) return;
    this.api.supprimerMetier(m.id).subscribe({ next: () => this.chargerMetiers(), error: e => this.ko(e) });
  }

  creerModele(): void {
    if (!this.filtreMetier) { this.erreur.set('Choisissez d’abord le métier du modèle (filtre).'); return; }
    this.api.creerModele({ ...this.nouveauModele, metier: this.filtreMetier, taux_tva: this.nouveauModele.taux_tva as ModelePrestation['taux_tva'] })
      .subscribe({ next: () => { this.nouveauModele = { nom: '', duree_minutes: 60, taux_tva: '20' }; this.chargerModeles(); this.ok('Modèle ajouté.'); },
        error: e => this.ko(e) });
  }

  modifierModele(m: ModelePrestation, nom: string, duree: string, tva: string, min: string, max: string): void {
    this.api.modifierModele(m.id, { nom, duree_minutes: duree ? Number(duree) : null, taux_tva: tva as ModelePrestation['taux_tva'],
      prix_indicatif_min: min || null, prix_indicatif_max: max || null })
      .subscribe({ next: () => { this.chargerModeles(); this.ok('Modèle enregistré.'); }, error: e => this.ko(e) });
  }

  supprimerModele(m: ModelePrestation): void {
    if (!window.confirm(`Supprimer le modèle « ${m.nom} » ?`)) return;
    this.api.supprimerModele(m.id).subscribe({ next: () => this.chargerModeles(), error: e => this.ko(e) });
  }
}
