import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { forkJoin } from 'rxjs';
import { ProfilService } from '../../core/profil.service';
import { PrestationsService } from '../../core/prestations.service';
import { ReferentielsService } from '../../core/referentiels.service';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { CanalVente, Metier, PartageComptable, ProfilPro, TAUX_TVA, TypeConnecteur } from '../../core/modeles';
import { DateHeurePipe } from '../../shared/format';

export const MODULES: { cle: string; libelle: string }[] = [
  { cle: 'stock', libelle: 'Stock de produits' }, { cle: 'deplacements', libelle: 'Déplacements et kilomètres' },
  { cle: 'risques', libelle: 'Risques (soirées, impayés…)' }, { cle: 'tva', libelle: 'TVA' },
  { cle: 'avances', libelle: 'Avances (arrhes, acomptes)' },
];

/** Réglages. Les connexions (agenda, paiements) ont leur page : Réglages › Connexions. */
@Component({
  selector: 'app-reglages',
  standalone: true,
  imports: [FormsModule, RouterLink, DateHeurePipe],
  templateUrl: './reglages.component.html',
  styleUrl: './reglages.component.scss',
})
export class ReglagesComponent implements OnInit {
  private profilApi = inject(ProfilService);
  private prestationsApi = inject(PrestationsService);
  private refs = inject(ReferentielsService);
  protected ctx = inject(ContexteService);

  protected profil = signal<ProfilPro | null>(null);
  protected metiers = signal<Metier[]>([]);
  protected canaux = signal<CanalVente[]>([]);
  protected partages = signal<PartageComptable[]>([]);
  protected connecteurs = signal<TypeConnecteur[]>([]);
  protected erreur = signal('');
  protected info = signal('');
  protected form: Partial<ProfilPro> = {};
  protected modules = MODULES;
  protected taux = TAUX_TVA;
  protected nouveauCanal: Partial<CanalVente> = { nom: '', type: 'direct', commission_pourcentage: '0', commission_fixe: '0' };
  protected emailComptable = '';

  ngOnInit(): void {
    forkJoin({ p: this.profilApi.lire(), m: this.refs.listerMetiers() }).subscribe({
      next: ({ p, m }) => {
        this.profil.set(p);
        this.form = { ...p, modules_actives: { ...p.modules_actives }, metiers_secondaires: [...(p.metiers_secondaires ?? [])] };
        this.metiers.set(m.results.filter(x => x.actif));
      },
      error: e => this.ko(e),
    });
    this.chargerCanaux();
    if (!this.ctx.lectureSeule()) this.chargerPartages();
    this.profilApi.listerConnecteurs().subscribe({ next: c => this.connecteurs.set(c), error: () => {} });
  }

  private ok(m: string): void { this.info.set(m); this.erreur.set(''); window.scrollTo({ top: 0 }); }
  private ko(e: unknown): void { this.erreur.set(messageErreur(e)); this.info.set(''); window.scrollTo({ top: 0 }); }

  chargerCanaux(): void { this.prestationsApi.listerCanaux().subscribe({ next: p => this.canaux.set(p.results), error: () => {} }); }
  chargerPartages(): void {
    this.profilApi.listerPartages().subscribe({ next: p => this.partages.set(p.results.filter(x => x.owner_email !== x.email_comptable)), error: () => {} });
  }

  basculerSecondaire(id: number, coche: boolean): void {
    const s = new Set(this.form.metiers_secondaires ?? []);
    if (coche) s.add(id); else s.delete(id);
    this.form.metiers_secondaires = [...s];
  }

  enregistrer(): void {
    const f = { ...this.form };
    delete f.owner_email;
    delete f.donnees_sante_possibles;
    if (!f.avance_mode_defaut) f.avance_valeur_defaut = null;
    this.profilApi.enregistrer(f).subscribe({
      next: p => { this.profil.set(p); this.ok('Réglages enregistrés.'); },
      error: e => this.ko(e),
    });
  }

  ajouterCanal(): void {
    this.prestationsApi.creerCanal(this.nouveauCanal).subscribe({
      next: () => { this.nouveauCanal = { nom: '', type: 'direct', commission_pourcentage: '0', commission_fixe: '0' }; this.chargerCanaux(); this.ok('Canal ajouté.'); },
      error: e => this.ko(e),
    });
  }

  modifierCanal(c: CanalVente, nom: string, pct: string, fixe: string, delai: string): void {
    this.prestationsApi.modifierCanal(c.id, { nom, commission_pourcentage: pct || '0', commission_fixe: fixe || '0', delai_versement_jours: Number(delai) || 0 })
      .subscribe({ next: () => { this.chargerCanaux(); this.ok('Canal enregistré.'); }, error: e => this.ko(e) });
  }

  supprimerCanal(c: CanalVente): void {
    if (!window.confirm(`Supprimer le canal « ${c.nom} » ?`)) return;
    this.prestationsApi.supprimerCanal(c.id).subscribe({ next: () => this.chargerCanaux(), error: e => this.ko(e) });
  }

  inviter(): void {
    if (!this.emailComptable.trim()) return;
    this.profilApi.creerPartage(this.emailComptable.trim()).subscribe({
      next: () => { this.emailComptable = ''; this.chargerPartages(); this.ok('Comptable invitée : elle choisira votre nom à sa connexion.'); },
      error: e => this.ko(e),
    });
  }

  activer(p: PartageComptable, actif: boolean): void {
    this.profilApi.modifierPartage(p.id, { actif }).subscribe({ next: () => this.chargerPartages(), error: e => this.ko(e) });
  }

  retirer(p: PartageComptable): void {
    if (!window.confirm(`Retirer l'accès de ${p.email_comptable} ?`)) return;
    this.profilApi.supprimerPartage(p.id).subscribe({ next: () => this.chargerPartages(), error: e => this.ko(e) });
  }
}
