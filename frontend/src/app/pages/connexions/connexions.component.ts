import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { AgendaService } from '../../core/agenda.service';
import { ConnexionsService } from '../../core/connexions.service';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import {
  AgendaGoogle, BADGE_ETAT_CONNEXION, CanalVente, ChampConfiguration, Connexion, ExecutionSynchro, LIBELLES_ETAT_CONNEXION,
  DiagnosticConnexion, LIBELLES_METHODE, MethodeAffectation, Prestation, RegleImport, TypeConnecteur, lienAide,
} from '../../core/modeles';
import { AideService } from '../../core/aide.service';
import { PrestationsService } from '../../core/prestations.service';
import { ProfilService } from '../../core/profil.service';
import { DateHeurePipe } from '../../shared/format';

const CONNECTEURS_OAUTH = ['google_agenda', 'zen_agenda', 'outlook'];
/** Connecteurs où l'app peut écrire les RDV quand elle fait foi (iCal : lecture seule). */
const CONNECTEURS_ECRITURE = ['google_agenda', 'outlook'];

/** Réglages › Connexions : sources reliées (agenda d'abord), test, synchronisation, règles d'import.
 *  Une clé saisie n'est jamais réaffichée : seul « renseignée » l'est. */
@Component({
  selector: 'app-connexions',
  standalone: true,
  imports: [FormsModule, RouterLink, DateHeurePipe],
  templateUrl: './connexions.component.html',
  styleUrl: './connexions.component.scss',
})
export class ConnexionsComponent implements OnInit {
  private api = inject(ConnexionsService);
  private agendaApi = inject(AgendaService);
  private aideApi = inject(AideService);
  private profilApi = inject(ProfilService);
  private prestationsApi = inject(PrestationsService);
  protected ctx = inject(ContexteService);

  protected connexions = signal<Connexion[]>([]);
  protected connecteurs = signal<TypeConnecteur[]>([]);
  protected regles = signal<RegleImport[]>([]);
  protected executions = signal<ExecutionSynchro[]>([]);
  protected prestations = signal<Prestation[]>([]);
  protected agendas = signal<Record<number, AgendaGoogle[]>>({});
  protected erreur = signal('');
  protected info = signal('');
  protected lienGoogle = signal('');
  protected enCours = signal(false);
  protected libEtat = LIBELLES_ETAT_CONNEXION;
  protected badgeEtat = BADGE_ETAT_CONNEXION;

  /** Ajout : connecteur choisi et valeurs saisies (jamais préremplies pour un secret). */
  protected ajout = { type: null as number | null, valeurs: {} as Record<string, string> };
  protected edition = signal<number | null>(null);
  protected valeurs: Record<string, string> = {};
  protected canauxPlateforme = signal<CanalVente[]>([]);
  protected releve = { canal: null as number | null };
  private fichierReleve: File | null = null;
  protected nouveauLien = { id: '', nature: 'acompte' };
  protected nouvelleRegle = { agenda_source: '*', motif_titre: '', action: 'ignorer' as RegleImport['action'], prestation_defaut: null as number | null };

  protected disponibles = computed(() => {
    const pris = new Set(this.connexions().map(c => c.type));
    return this.connecteurs().filter(t => t.statut === 'disponible' && !pris.has(t.id) && t.slug !== 'import_fichier');
  });
  protected typeChoisi = computed(() => this.connecteurs().find(t => t.id === this.ajoutType()) ?? null);
  private ajoutType = signal<number | null>(null);
  protected agendasSources = computed(() => {
    const s = new Set<string>(['*']);
    this.connexions().filter(c => c.categorie === 'agenda').forEach(c => {
      if (CONNECTEURS_OAUTH.includes(c.type_slug)) c.agendas_selectionnes.forEach(a => s.add(a)); else s.add(c.type_slug);
    });
    return [...s];
  });

  ngOnInit(): void {
    this.charger();
    this.profilApi.listerConnecteurs().subscribe({ next: c => this.connecteurs.set(c), error: e => this.ko(e) });
    this.prestationsApi.lister({ active: true, archivee: false }).subscribe({ next: p => this.prestations.set(p.results), error: () => {} });
    this.prestationsApi.listerCanaux().subscribe({
      next: p => { this.canauxPlateforme.set(p.results.filter(c => c.type === 'plateforme')); this.releve.canal = this.canauxPlateforme()[0]?.id ?? null; },
      error: () => {},
    });
  }

  // ── Stripe : adresse de webhook et liens déclarés ──
  copier(texte: string): void {
    navigator.clipboard?.writeText(texte).then(() => this.ok('Adresse copiée : collez-la dans Stripe (Développeurs › Webhooks).'), () => {});
  }

  regenerer(c: Connexion): void {
    if (!window.confirm('Générer une nouvelle adresse ? L’ancienne cesse aussitôt de fonctionner : mettez à jour l’endpoint dans Stripe.')) return;
    this.api.regenererJetonWebhook(c.id).subscribe({
      next: () => { this.ok('Nouvelle adresse générée : mettez-la à jour dans Stripe.'); this.charger(); },
      error: e => this.ko(e),
    });
  }

  liens(c: Connexion): [string, string][] { return Object.entries(c.liens_stripe_declares ?? {}) as [string, string][]; }

  declarerLien(c: Connexion): void {
    const id = this.nouveauLien.id.trim();
    if (!id) { this.erreur.set('Collez l’identifiant du lien de paiement (plink_…) ou du produit (prod_…).'); return; }
    this.enregistrerLiens(c, { ...(c.liens_stripe_declares ?? {}), [id]: this.nouveauLien.nature });
  }

  retirerLien(c: Connexion, id: string): void {
    const liens = { ...(c.liens_stripe_declares ?? {}) } as Record<string, unknown>;
    delete liens[id];
    this.enregistrerLiens(c, liens);
  }

  private enregistrerLiens(c: Connexion, liens: Record<string, unknown>): void {
    this.api.modifier(c.id, { liens_stripe_declares: liens }).subscribe({
      next: () => { this.nouveauLien = { id: '', nature: 'acompte' }; this.ok('Liens déclarés enregistrés.'); this.charger(); },
      error: e => this.ko(e),
    });
  }

  // ── Relevé de plateforme ──
  choisirReleve(e: Event): void { this.fichierReleve = (e.target as HTMLInputElement).files?.[0] ?? null; }

  importerReleve(): void {
    if (!this.releve.canal || !this.fichierReleve) { this.erreur.set('Choisissez le canal et le relevé.'); return; }
    this.api.importerReleve(this.releve.canal, this.fichierReleve).subscribe({
      next: r => {
        const err = r.erreurs.length ? ` ${r.erreurs.length} ligne(s) illisible(s) : ${r.erreurs.map(x => x.ligne).join(', ')}.` : '';
        this.ok(`${r.importes} versement(s) importé(s), ${r.ignores} déjà connu(s).${err} Validez la répartition dans Rapprochement.`);
      },
      error: e => this.ko(e),
    });
  }

  charger(): void {
    this.api.lister().subscribe({ next: p => this.connexions.set(p.results), error: e => this.ko(e) });
    this.agendaApi.regles().subscribe({ next: p => this.regles.set(p.results), error: () => {} });
    this.api.executions().subscribe({ next: p => this.executions.set(p.results.slice(0, 10)), error: () => {} });
  }

  private ok(m: string): void { this.info.set(m); this.erreur.set(''); }
  private ko(e: unknown): void { this.erreur.set(messageErreur(e)); this.info.set(''); }

  champs(t: TypeConnecteur | null | undefined): ChampConfiguration[] {
    return ((t?.['champs_configuration'] as ChampConfiguration[] | undefined) ?? []).filter(c => c.type === 'secret');
  }
  typeDe(c: Connexion): TypeConnecteur | undefined { return this.connecteurs().find(t => t.id === c.type); }
  estGoogle(c: Connexion): boolean { return CONNECTEURS_OAUTH.includes(c.type_slug); }
  ecrit(c: Connexion): boolean { return CONNECTEURS_ECRITURE.includes(c.type_slug); }
  compte(c: Connexion): string { return c.type_slug === 'outlook' ? 'Microsoft' : 'Google'; }
  nomConnexion(id: number): string { return this.connexions().find(c => c.id === id)?.type_nom ?? `n° ${id}`; }
  renseigne(c: Connexion, cle: string): boolean { return !!(c.secrets_renseignes as Record<string, boolean>)[cle]; }

  choisirType(id: number | null): void { this.ajout.type = id; this.ajoutType.set(id); this.ajout.valeurs = {}; }

  private secretsSaisis(valeurs: Record<string, string>): Record<string, string> {
    return Object.fromEntries(Object.entries(valeurs).filter(([, v]) => v && v.trim()).map(([k, v]) => [k, v.trim()]));
  }

  ajouter(): void {
    if (!this.ajout.type) { this.erreur.set('Choisissez un connecteur.'); return; }
    this.api.creer({ type: this.ajout.type, ...this.secretsSaisis(this.ajout.valeurs) }).subscribe({
      next: c => {
        this.choisirType(null);
        this.ok(this.estGoogle(c) ? `Connexion ajoutée : cliquez « Tester » pour relier ${this.compte(c)} et choisir vos agendas.`
          : 'Connexion ajoutée : la reprise des 12 derniers mois est lancée en tâche de fond.');
        this.charger();
      },
      error: e => this.ko(e),
    });
  }

  ouvrirEdition(c: Connexion): void { this.edition.set(this.edition() === c.id ? null : c.id); this.valeurs = {}; }

  enregistrer(c: Connexion): void {
    const corps = this.secretsSaisis(this.valeurs);
    if (!Object.keys(corps).length) { this.erreur.set('Saisissez la nouvelle valeur (l’ancienne n’est jamais réaffichée).'); return; }
    this.api.modifier(c.id, corps).subscribe({
      next: () => { this.valeurs = {}; this.edition.set(null); this.ok('Réglage enregistré.'); this.charger(); },
      error: e => this.ko(e),
    });
  }

  tester(c: Connexion): void {
    this.lienGoogle.set('');
    this.api.tester(c.id).subscribe({
      next: r => {
        if (r.etat === 'connectee') this.ok(r.message); else this.erreur.set(r.message);
        if (r.connect_url) this.lienGoogle.set(r.connect_url);
        if (r.etat === 'connectee' && this.estGoogle(c)) this.chargerAgendas(c);
        this.charger();
      },
      error: e => this.ko(e),
    });
  }

  chargerAgendas(c: Connexion): void {
    this.api.agendas(c.id).subscribe({
      next: r => this.agendas.update(a => ({ ...a, [c.id]: r.agendas })),
      error: e => this.ko(e),
    });
  }

  basculerAgenda(c: Connexion, id: string, coche: boolean): void {
    const s = new Set(c.agendas_selectionnes);
    if (coche) s.add(id); else s.delete(id);
    this.api.modifier(c.id, { agendas_selectionnes: [...s] }).subscribe({
      next: () => { this.ok('Agendas à lire enregistrés.'); this.charger(); },
      error: e => this.ko(e),
    });
  }

  protected diagnostics = signal<Record<number, DiagnosticConnexion>>({});
  protected aide = lienAide;
  basculerDiagnostic(c: Connexion): void {
    if (this.diagnostics()[c.id]) { this.diagnostics.update(d => { const n = { ...d }; delete n[c.id]; return n; }); return; }
    this.aideApi.diagnosticConnexion(c.id).subscribe({
      next: d => this.diagnostics.update(x => ({ ...x, [c.id]: d })),
      error: e => this.ko(e),
    });
  }
  methodes(d: DiagnosticConnexion) { return Object.entries(d.par_methode); }
  echecs(d: DiagnosticConnexion) { return Object.entries(d.echecs).filter(([, e]) => e.nombre > 0); }
  libMethode(m: string): string { return LIBELLES_METHODE[m as MethodeAffectation] ?? m; }
  pourcent(p: number): string { return `${Math.round(p * 100)} %`; }

  choisirEcriture(c: Connexion, id: string): void {
    this.api.modifier(c.id, { agenda_ecriture: id }).subscribe({
      next: () => { this.ok(id ? 'Agenda d’écriture enregistré : vos RDV y seront écrits quand l’app fait foi.' : 'L’app n’écrit plus dans cet agenda.'); this.charger(); },
      error: e => this.ko(e),
    });
  }

  synchroniser(): void {
    this.enCours.set(true);
    this.lienGoogle.set('');
    this.agendaApi.synchroniser().subscribe({
      next: r => {
        this.enCours.set(false);
        const ko = r.resultats.filter(x => x.etat === 'erreur' || x.etat === 'a_reconnecter');
        const lien = r.resultats.find(x => x.connect_url)?.connect_url;
        if (lien) this.lienGoogle.set(lien);
        if (ko.length) this.erreur.set(ko.map(x => `${this.nomConnexion(x.connexion)} : ${x.message}`).join(' '));
        else this.ok(r.resultats.map(x => `${this.nomConnexion(x.connexion)} : ${x.message}`).join(' '));
        this.charger();
      },
      error: e => { this.enCours.set(false); this.ko(e); },
    });
  }

  reprise(c: Connexion): void {
    if (!window.confirm(`Relire les 12 derniers mois de « ${c.type_nom} » ? Les rendez-vous déjà importés ne sont pas dupliqués.`)) return;
    this.api.reprise(c.id).subscribe({
      next: r => { if (r.etat === 'erreur' || r.etat === 'a_reconnecter') this.erreur.set(r.message); else this.ok(r.message); this.charger(); },
      error: e => this.ko(e),
    });
  }

  supprimer(c: Connexion): void {
    if (!window.confirm(`Supprimer la connexion « ${c.type_nom} » ? Les rendez-vous déjà importés restent.`)) return;
    this.api.supprimer(c.id).subscribe({ next: () => { this.ok('Connexion supprimée.'); this.charger(); }, error: e => this.ko(e) });
  }

  // ── Règles d'import ──
  ajouterRegle(): void {
    const r = this.nouvelleRegle;
    this.agendaApi.creerRegle({ ...r, prestation_defaut: r.action === 'ignorer' ? null : r.prestation_defaut }).subscribe({
      next: () => {
        this.nouvelleRegle = { agenda_source: '*', motif_titre: '', action: 'ignorer', prestation_defaut: null };
        this.ok('Règle ajoutée.');
        this.charger();
      },
      error: e => this.ko(e),
    });
  }

  activerRegle(r: RegleImport, active: boolean): void {
    this.agendaApi.modifierRegle(r.id, { active }).subscribe({ next: () => this.charger(), error: e => this.ko(e) });
  }

  supprimerRegle(r: RegleImport): void {
    if (!window.confirm(`Supprimer la règle « ${r.motif_titre} » ?`)) return;
    this.agendaApi.supprimerRegle(r.id).subscribe({ next: () => this.charger(), error: e => this.ko(e) });
  }
}
