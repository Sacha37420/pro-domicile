import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Observable } from 'rxjs';
import { RendezVousService } from '../../core/rendez-vous.service';
import { PrestationsService } from '../../core/prestations.service';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import {
  Avertissement, BADGE_STATUT, LIBELLES_STATUT, Prestation, RendezVous, ReouvertureRdv, StatutRdv, VariantePrestation,
} from '../../core/modeles';
import { DateHeurePipe, EurosPipe, depuisSaisie, versSaisie } from '../../shared/format';

interface Action { nom: string; libelle: string; depuis: StatutRdv[]; style: string; confirmer?: string; }

/** Actions du cycle de vie, dans l'ordre d'affichage (le serveur vérifie l'état de départ). */
const ACTIONS: Action[] = [
  { nom: 'qualifier', libelle: 'Qualifier', depuis: ['a_qualifier'], style: 'btn-primary' },
  { nom: 'ignorer', libelle: 'Ignorer', depuis: ['a_qualifier'], style: 'btn-ghost' },
  { nom: 'confirmer', libelle: 'Confirmer', depuis: ['prevu'], style: 'btn-primary' },
  { nom: 'effectuer', libelle: 'Marquer effectué', depuis: ['confirme'], style: 'btn-secondary' },
  { nom: 'non-honore', libelle: 'Non honoré', depuis: ['prevu', 'confirme'], style: 'btn-ghost',
    confirmer: 'Marquer ce rendez-vous comme non honoré ?' },
  { nom: 'annuler', libelle: 'Annuler le rendez-vous', depuis: ['prevu', 'confirme'], style: 'btn-danger',
    confirmer: 'Annuler ce rendez-vous ?' },
];

@Component({
  selector: 'app-rdv',
  standalone: true,
  imports: [FormsModule, RouterLink, EurosPipe, DateHeurePipe],
  templateUrl: './rdv.component.html',
  styleUrl: './rdv.component.scss',
})
export class RdvComponent implements OnInit {
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private api = inject(RendezVousService);
  private prestationsApi = inject(PrestationsService);
  protected ctx = inject(ContexteService);

  protected rdv = signal<RendezVous | null>(null);
  protected reouvertures = signal<ReouvertureRdv[]>([]);
  protected erreur = signal('');
  protected info = signal('');
  protected avertissements = signal<Avertissement[]>([]);
  protected libelle = LIBELLES_STATUT;
  protected badge = BADGE_STATUT;
  protected prestations = signal<Prestation[]>([]);
  protected variantes = signal<VariantePrestation[]>([]);
  protected edition = { debut: '', fin: '', avance_demandee: '', nature_avance: '', commentaire: '' };
  protected nouvelleLigne = { prestation: null as number | null, variante: null as number | null, quantite: 1 };
  protected motif = '';

  protected fige = computed(() => this.rdv()?.statut === 'cloture');
  protected modifiable = computed(() => !this.ctx.lectureSeule() && !this.fige());
  protected actions = computed(() => {
    const r = this.rdv();
    return r && !this.ctx.lectureSeule() ? ACTIONS.filter(a => a.depuis.includes(r.statut)) : [];
  });
  protected cloturable = computed(() => {
    const r = this.rdv();
    return !!r && !this.ctx.lectureSeule() && ['prevu', 'confirme', 'effectue'].includes(r.statut);
  });

  private get id(): number { return Number(this.route.snapshot.paramMap.get('id')); }

  ngOnInit(): void {
    this.charger();
    if (!this.ctx.lectureSeule()) {
      this.prestationsApi.lister({ active: true, archivee: false }).subscribe(p => this.prestations.set(p.results));
    }
  }

  charger(): void {
    this.api.lire(this.id).subscribe({
      next: r => this.afficher(r),
      error: e => this.erreur.set(messageErreur(e)),
    });
    this.api.reouvertures(this.id).subscribe({ next: r => this.reouvertures.set(r), error: () => {} });
  }

  private afficher(r: RendezVous): void {
    this.rdv.set(r);
    this.avertissements.set(r.avertissements ?? []);
    this.edition = {
      debut: versSaisie(r.debut), fin: versSaisie(r.fin), avance_demandee: r.avance_demandee,
      nature_avance: r.nature_avance, commentaire: r.commentaire ?? '',
    };
  }

  private executer<T>(obs: Observable<T>, succes: string, apres?: (v: T) => void): void {
    this.erreur.set('');
    this.info.set('');
    obs.subscribe({
      next: v => { this.info.set(succes); if (apres) apres(v); else this.charger(); },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }

  enregistrer(): void {
    this.executer(this.api.modifier(this.id, {
      debut: depuisSaisie(this.edition.debut), fin: depuisSaisie(this.edition.fin),
      avance_demandee: this.edition.avance_demandee || '0', nature_avance: this.edition.nature_avance,
      commentaire: this.edition.commentaire,
    }), 'Rendez-vous enregistré.', r => { this.afficher(r); this.charger(); });
  }

  lancer(a: Action): void {
    if (a.confirmer && !window.confirm(a.confirmer)) return;
    const appels: Record<string, () => Observable<RendezVous>> = {
      qualifier: () => this.api.qualifier(this.id), ignorer: () => this.api.ignorer(this.id),
      confirmer: () => this.api.confirmer(this.id), effectuer: () => this.api.effectuer(this.id),
      'non-honore': () => this.api.nonHonore(this.id), annuler: () => this.api.annuler(this.id),
    };
    this.executer(appels[a.nom](), `Action « ${a.libelle} » faite.`, r => this.afficher(r));
  }

  choisirPrestation(): void {
    this.nouvelleLigne.variante = null;
    this.variantes.set([]);
    if (this.nouvelleLigne.prestation) {
      this.prestationsApi.variantes(this.nouvelleLigne.prestation)
        .subscribe(v => this.variantes.set(v.filter(x => x.active && !x.archivee)));
    }
  }

  ajouterLigne(): void {
    if (!this.nouvelleLigne.prestation) { this.erreur.set('Choisissez une prestation.'); return; }
    this.executer(this.api.ajouterLigne(this.id, {
      prestation: this.nouvelleLigne.prestation, variante: this.nouvelleLigne.variante,
      quantite: this.nouvelleLigne.quantite || 1,
    }), 'Prestation ajoutée.', () => {
      this.nouvelleLigne = { prestation: null, variante: null, quantite: 1 };
      this.variantes.set([]);
      this.charger();
    });
  }

  modifierLigne(id: number, quantite: number, remise: string): void {
    this.executer(this.api.modifierLigne(id, { quantite, remise: remise || '0' }), 'Ligne modifiée.');
  }

  retirerLigne(id: number): void {
    if (!window.confirm('Retirer cette prestation du rendez-vous ?')) return;
    this.executer(this.api.supprimerLigne(id), 'Prestation retirée.');
  }

  rouvrir(): void {
    if (!this.motif.trim()) { this.erreur.set('Le motif de la réouverture est obligatoire.'); return; }
    this.executer(this.api.rouvrir(this.id, this.motif), 'Rendez-vous rouvert.', () => { this.motif = ''; this.charger(); });
  }

  supprimer(): void {
    if (!window.confirm('Supprimer définitivement ce rendez-vous ?')) return;
    this.executer(this.api.supprimer(this.id), 'Rendez-vous supprimé.', () => this.router.navigate(['/agenda']));
  }
}
