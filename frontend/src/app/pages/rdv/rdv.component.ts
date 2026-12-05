import { LienPaiementComponent } from './lien-paiement.component';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { LowerCasePipe } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Observable } from 'rxjs';
import { RendezVousService } from '../../core/rendez-vous.service';
import { PrestationsService } from '../../core/prestations.service';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { PaiementsService } from '../../core/paiements.service';
import { AgendaService } from '../../core/agenda.service';
import {
  AnnulationProposee, Avertissement, BADGE_STATUT, ConflitAgenda, LIBELLES_ISSUE, LIBELLES_STATUT, Prestation, RendezVous, ReouvertureRdv, StatutRdv, VariantePrestation,
} from '../../core/modeles';
import { DateHeurePipe, EurosPipe, depuisSaisie, versSaisie } from '../../shared/format';

interface Action { nom: string; libelle: string; depuis: StatutRdv[]; style: string; confirmer?: string; }

/** Actions du cycle de vie, dans l'ordre d'affichage (le serveur vérifie l'état de départ). */
const ACTIONS: Action[] = [
  { nom: 'confirmer', libelle: 'Confirmer', depuis: ['prevu'], style: 'btn-primary' },
  { nom: 'effectuer', libelle: 'Marquer effectué', depuis: ['confirme'], style: 'btn-secondary' },
  { nom: 'non-honore', libelle: 'Non honoré', depuis: ['prevu', 'confirme'], style: 'btn-ghost',
    confirmer: 'Marquer ce rendez-vous comme non honoré ?' },
  { nom: 'annuler', libelle: 'Annuler le rendez-vous', depuis: ['a_qualifier', 'prevu', 'confirme'], style: 'btn-danger' },
];

@Component({
  selector: 'app-rdv',
  standalone: true,
  imports: [FormsModule, RouterLink, LowerCasePipe, EurosPipe, DateHeurePipe, LienPaiementComponent],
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
  private paiementsApi = inject(PaiementsService);
  protected libIssue = LIBELLES_ISSUE;
  protected issues = Object.entries(LIBELLES_ISSUE);
  protected annulationOuverte = signal(false);
  protected proposee = signal<AnnulationProposee | null>(null);
  protected annul = { initiative: 'client' as 'client' | 'pro', issue_avance: '', nouveau_rdv: '', motif: '' };
  private agendaApi = inject(AgendaService);
  protected conflits = signal<ConflitAgenda[]>([]);
  protected qualif = { prestation: null as number | null, toujours: false, ignorerToujours: false };
  protected aQualifier = computed(() => this.rdv()?.statut === 'a_qualifier' && !this.ctx.lectureSeule());
  /** RDV annulé (par l'agenda) avec une avance payée et sans décision : le sort de l'avance reste à choisir. */
  protected issueADecider = computed(() => {
    const r = this.rdv();
    return !!r && !this.ctx.lectureSeule() && r.statut === 'annule' && !r.annulation && Number(r.avance_payee) > 0;
  });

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
    if (!this.ctx.lectureSeule()) {
      this.agendaApi.conflits({ rendez_vous: this.id }).subscribe({ next: p => this.conflits.set(p.results), error: () => {} });
    }
  }

  /** Qualifier un RDV importé (pipeline « qualifier un RDV importé ») ; « toujours » crée la règle d'import. */
  qualifier(): void {
    if (this.qualif.toujours && !this.qualif.prestation) {
      this.erreur.set('« Toujours comme ça » demande de choisir la prestation.');
      return;
    }
    this.executer(this.api.qualifier(this.id, { prestation: this.qualif.prestation, toujours: this.qualif.toujours }),
      this.qualif.toujours ? 'Rendez-vous qualifié. Les prochains rendez-vous de ce titre le seront automatiquement.' : 'Rendez-vous qualifié.',
      r => { this.afficher(r); this.charger(); });
  }

  ignorer(): void {
    this.executer(this.api.ignorer(this.id, this.qualif.ignorerToujours),
      this.qualif.ignorerToujours ? 'Événement ignoré, et ceux de même titre le seront à l’avenir.' : 'Événement ignoré.',
      r => { this.afficher(r); this.charger(); });
  }

  libelleStatut(s: string): string { return (this.libelle as Record<string, string>)[s] ?? s; }

  resoudre(c: ConflitAgenda, choix: 'garder_app' | 'garder_agenda'): void {
    this.executer(this.agendaApi.resoudre(c.id, choix),
      choix === 'garder_app' ? 'Version de l’app gardée (l’agenda n’est pas modifié).' : 'Version de l’agenda reprise.');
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

  /** Annulation : l'app propose l'issue de l'avance (selon nature, délai, initiative), l'utilisateur confirme ou change. */
  ouvrirAnnulation(): void {
    this.annul = { initiative: 'client', issue_avance: '', nouveau_rdv: '', motif: '' };
    this.annulationOuverte.set(true);
    this.proposer();
  }

  proposer(): void {
    this.paiementsApi.annulationProposee(this.id, this.annul.initiative).subscribe({
      next: p => { this.proposee.set(p); this.annul.issue_avance = p.issue_proposee; },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }

  confirmerAnnulation(): void {
    const corps = {
      initiative: this.annul.initiative, issue_avance: this.annul.issue_avance, motif: this.annul.motif,
      nouveau_rdv: this.annul.issue_avance === 'reportee' ? Number(this.annul.nouveau_rdv) || null : null,
    };
    if (this.issueADecider()) {
      this.executer(this.paiementsApi.decider({ rendez_vous: this.id, ...corps }), 'Sort de l’avance enregistré.',
        () => { this.annulationOuverte.set(false); this.charger(); });
      return;
    }
    this.executer(this.api.annuler(this.id, corps), 'Rendez-vous annulé.', r => {
      this.annulationOuverte.set(false);
      this.afficher(r);
      this.charger();
    });
  }

  lancer(a: Action): void {
    if (a.nom === 'annuler') { this.ouvrirAnnulation(); return; }
    if (a.confirmer && !window.confirm(a.confirmer)) return;
    const appels: Record<string, () => Observable<RendezVous>> = {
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
