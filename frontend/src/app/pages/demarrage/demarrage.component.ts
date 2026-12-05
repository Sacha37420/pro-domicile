import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { HttpErrorResponse } from '@angular/common/http';
import { ETAPES_ASSISTANT, ProfilService } from '../../core/profil.service';
import { PrestationsService } from '../../core/prestations.service';
import { ReferentielsService } from '../../core/referentiels.service';
import { messageErreur } from '../../core/erreurs';
import { Metier, ModelePrestation, ProfilPro, TypeConnecteur } from '../../core/modeles';
import { EurosPipe } from '../../shared/format';

const ETAPES = ['Votre métier', 'Vos prestations', 'L’essentiel', 'Vos connexions'];

/** Assistant de démarrage : chaque étape enregistre le profil (etape_assistant) ; on reprend
 *  où on s'était arrêtée. Terminé quand etape_assistant atteint ETAPES_ASSISTANT. */
@Component({
  selector: 'app-demarrage',
  standalone: true,
  imports: [FormsModule, EurosPipe],
  templateUrl: './demarrage.component.html',
  styleUrl: './demarrage.component.scss',
})
export class DemarrageComponent implements OnInit {
  private profilApi = inject(ProfilService);
  private prestationsApi = inject(PrestationsService);
  private refs = inject(ReferentielsService);
  private router = inject(Router);

  protected etapes = ETAPES;
  protected etape = signal(0);
  protected metiers = signal<Metier[]>([]);
  protected modeles = signal<ModelePrestation[]>([]);
  protected connecteurs = signal<TypeConnecteur[]>([]);
  protected coches = new Set<number>();
  protected erreur = signal('');
  protected envoi = signal(false);
  protected form: Partial<ProfilPro> = {
    metier_principal: null, metiers_secondaires: [], raison_sociale: '', regime_fiscal: 'franchise_tva',
    adresse_depart: '', avance_nature_defaut: 'arrhes', avance_mode_defaut: '', avance_valeur_defaut: null,
  };

  ngOnInit(): void {
    this.refs.listerMetiers().subscribe({ next: m => this.metiers.set(m.results.filter(x => x.actif)), error: e => this.ko(e) });
    this.profilApi.lire().subscribe({
      next: p => {
        this.form = { ...this.form, ...p };
        const reprise = Math.min(p.etape_assistant ?? 0, ETAPES_ASSISTANT - 1);
        this.etape.set(reprise);
        this.preparer(reprise);
      },
      error: (e: unknown) => { if (!(e instanceof HttpErrorResponse && e.status === 404)) this.ko(e); },
    });
  }

  private ko(e: unknown): void { this.erreur.set(messageErreur(e)); }

  private preparer(n: number): void {
    if (n === 1) {
      this.profilApi.prestationsProposees().subscribe({
        next: m => { this.modeles.set(m); this.coches = new Set(m.map(x => x.id)); }, error: e => this.ko(e),
      });
    }
    if (n === 3) this.profilApi.listerConnecteurs().subscribe({ next: c => this.connecteurs.set(c), error: () => {} });
  }

  basculerSecondaire(id: number, coche: boolean): void {
    const s = new Set(this.form.metiers_secondaires ?? []);
    if (coche) s.add(id); else s.delete(id);
    this.form.metiers_secondaires = [...s];
  }

  basculer(id: number, coche: boolean): void { if (coche) this.coches.add(id); else this.coches.delete(id); }

  private enregistrer(etapeFaite: number, champs: Partial<ProfilPro>, apres: () => void): void {
    this.envoi.set(true);
    this.erreur.set('');
    this.profilApi.enregistrer({ ...champs, etape_assistant: Math.max(etapeFaite, this.form.etape_assistant ?? 0) }).subscribe({
      next: p => { this.envoi.set(false); this.form = { ...this.form, ...p }; apres(); },
      error: e => { this.envoi.set(false); this.ko(e); },
    });
  }

  private aller(n: number): void { this.etape.set(n); this.preparer(n); }

  suivant(): void {
    const n = this.etape();
    if (n === 0) {
      if (!this.form.metier_principal) { this.erreur.set('Choisissez votre métier principal.'); return; }
      this.enregistrer(1, { metier_principal: this.form.metier_principal, metiers_secondaires: this.form.metiers_secondaires }, () => this.aller(1));
    } else if (n === 1) {
      const suite = () => this.enregistrer(2, {}, () => this.aller(2));
      if (!this.coches.size) { suite(); return; }
      this.envoi.set(true);
      this.prestationsApi.depuisModeles([...this.coches]).subscribe({
        next: () => { this.envoi.set(false); suite(); },
        error: e => { this.envoi.set(false); this.ko(e); },
      });
    } else if (n === 2) {
      const f = this.form;
      this.enregistrer(3, {
        raison_sociale: f.raison_sociale, regime_fiscal: f.regime_fiscal, adresse_depart: f.adresse_depart,
        avance_nature_defaut: f.avance_nature_defaut, avance_mode_defaut: f.avance_mode_defaut,
        avance_valeur_defaut: f.avance_mode_defaut ? f.avance_valeur_defaut : null,
      }, () => this.aller(3));
    } else {
      this.enregistrer(ETAPES_ASSISTANT, {}, () => this.router.navigate(['/aujourdhui']));
    }
  }

  precedent(): void { if (this.etape() > 0) this.aller(this.etape() - 1); }
}
