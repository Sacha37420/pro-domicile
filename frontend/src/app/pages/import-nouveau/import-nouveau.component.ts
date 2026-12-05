import { Component, OnDestroy, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { messageErreur } from '../../core/erreurs';
import { ImportsService, telecharger } from '../../core/imports.service';
import { ApercuImport, ImportFichier, LIBELLES_SOURCE, ObjetImport, RapportImport } from '../../core/modeles';

const ETAPES = ['Quoi importer', 'Déposer', 'Colonnes', 'Aperçu', 'Rapport'];
const SOURCES: Record<ObjetImport, string[]> = {
  prestations: ['csv', 'excel', 'copier_coller', 'modeles_metier', 'historique_agenda', 'export_plateforme', 'export_pro_domicile'],
  clients: ['csv', 'excel', 'copier_coller', 'vcard', 'export_plateforme', 'export_pro_domicile'],
  articles: ['csv', 'excel', 'copier_coller'],
};
const SANS_FICHIER = ['modeles_metier', 'historique_agenda'];
const LIBELLES_CHAMP: Record<string, string> = {
  nom: 'Nom', variante: 'Variante', duree_minutes: 'Durée (min)', prix_ttc: 'Prix TTC', taux_tva: 'TVA', categorie: 'Catégorie',
  prenom: 'Prénom', telephone: 'Téléphone', email: 'Email', adresse: 'Adresse', code_postal: 'Code postal', ville: 'Ville',
  notes: 'Notes', reference: 'Référence', unite: 'Unité', prix: 'Prix d’achat TTC',
};

/** Assistant « Importer » : rien n'est écrit avant « Appliquer » (étape 4). */
@Component({
  selector: 'app-import-nouveau',
  standalone: true,
  imports: [FormsModule, RouterLink],
  template: `
<div class="page">
  <div class="page-header">
    <div><a routerLink="/imports" class="retour">‹ Imports</a><h1>Nouvel import</h1>
      <p class="subtitle">Rien n'est enregistré avant « Appliquer ».</p></div>
  </div>
  <ol class="etapes" aria-label="Étapes">
    @for (e of etapes; track e; let i = $index) {
      <li [class.active]="i === etape()" [class.faite]="i < etape()" [attr.aria-current]="i === etape() ? 'step' : null"><span class="num">{{ i + 1 }}</span>{{ e }}</li>
    }
  </ol>
  @if (erreur()) { <p class="error-msg bandeau" role="alert">{{ erreur() }}</p> }

  <section class="card">
    @switch (etape()) {
      @case (0) {
        <h2 class="titre-carte">1. Quoi importer</h2>
        <fieldset class="choix"><legend>Objet</legend>
          @for (o of objets; track o[0]) {
            <label class="option"><input type="radio" name="objet" [value]="o[0]" [(ngModel)]="objet" (ngModelChange)="source = sources()[0]" /> {{ o[1] }}</label>
          }
        </fieldset>
        <div class="form-group"><label for="i-source">Source</label>
          <select id="i-source" name="source" [(ngModel)]="source">
            @for (s of sources(); track s) { <option [value]="s">{{ libSource[s] }}</option> }
          </select></div>
        @if (objet === 'articles') { <p class="mute">Le prix du fichier n'entre pas en stock : le stock et le coût moyen viennent des achats validés. Vérifiez ensuite l'unité d'usage et le facteur de chaque article.</p> }
        <div class="navigation">
          <button class="btn btn-ghost" type="button" (click)="gabarit()">Télécharger le gabarit CSV</button>
          <button class="btn btn-primary" type="button" (click)="etape.set(1)">Suivant</button>
        </div>
      }
      @case (1) {
        <h2 class="titre-carte">2. Déposer</h2>
        @if (sansFichier()) {
          <p>{{ source === 'modeles_metier' ? 'L’app propose les prestations modèles de vos métiers.' : 'L’app propose les titres de rendez-vous qui reviennent au moins 3 fois sur 12 mois.' }}</p>
        } @else if (source === 'copier_coller') {
          <div class="form-group"><label for="i-colle">Collez le tableau (avec la ligne d'en-têtes)</label>
            <textarea id="i-colle" name="colle" rows="10" [(ngModel)]="colle"></textarea></div>
        } @else {
          <div class="form-group"><label for="i-fichier">Fichier (10 Mo au plus)</label>
            <input id="i-fichier" type="file" accept=".csv,.txt,.xlsx,.xls,.vcf,.vcard" (change)="choisir($event)" /></div>
        }
        <div class="navigation">
          <button class="btn btn-ghost" type="button" (click)="etape.set(0)">Précédent</button>
          <button class="btn btn-primary" type="button" (click)="deposer()" [disabled]="envoi()">Analyser</button>
        </div>
      }
      @case (2) {
        <h2 class="titre-carte">3. Colonnes</h2>
        @if (enAnalyse()) {
          <p role="status" class="analyse"><span class="spinner" aria-hidden="true"></span> Analyse en cours…</p>
        } @else if (apercu(); as a) {
          @if (a.erreur) { <p class="error-msg">{{ a.erreur }}</p> }
          @if (a.colonnes_attendues?.length && a.entetes?.length) {
            <p class="mute">Correspondance {{ a.origine_correspondance === 'memorisee' ? 'reprise de votre dernier import' : 'détectée' }} : vérifiez chaque champ.</p>
            <div class="grille-corr">
              @for (c of a.colonnes_attendues; track c.champ) {
                <div class="form-group"><label [for]="'c-' + c.champ">{{ libChamp[c.champ] || c.champ }}@if (c.requis) { * }</label>
                  <select [id]="'c-' + c.champ" [name]="'c-' + c.champ" [(ngModel)]="corr[c.champ]">
                    <option value="">(aucune colonne)</option>
                    @for (e of a.entetes; track e) { <option [value]="e">{{ e }}</option> }
                  </select></div>
              }
            </div>
            <label class="option"><input type="checkbox" name="memo" [(ngModel)]="memoriser" /> Mémoriser pour mes prochains imports de cette source</label>
          }
          <div class="navigation">
            <button class="btn btn-ghost" type="button" (click)="etape.set(1)">Précédent</button>
            @if (a.colonnes_attendues?.length && a.entetes?.length) { <button class="btn btn-ghost" type="button" (click)="reanalyser()">Relancer l'analyse</button> }
            <button class="btn btn-primary" type="button" (click)="etape.set(3)" [disabled]="!!a.erreur">Voir l'aperçu</button>
          </div>
        }
      }
      @case (3) {
        <h2 class="titre-carte">4. Aperçu</h2>
        @if (apercu(); as a) {
          <p>{{ a.resume.total }} ligne(s) : {{ a.resume.creer }} à créer, {{ a.resume.doublons }} doublon(s), {{ a.resume.erreurs }} en erreur (ignorées).</p>
          <div class="defile"><table>
            <thead><tr><th>Ligne</th><th>Nom</th><th>Détail</th><th>Action</th></tr></thead>
            <tbody>
              @for (l of a.lignes; track l.ligne) {
                <tr [class.en-erreur]="l.erreurs.length">
                  <td>{{ l.ligne }}</td>
                  <td>{{ l.valeurs['nom'] }} {{ l.valeurs['prenom'] || l.valeurs['variante'] || '' }}</td>
                  <td class="mute">@if (l.erreurs.length) { {{ l.erreurs.join(' ; ') }} } @else { {{ detail(l.valeurs) }} }</td>
                  <td>
                    @if (l.erreurs.length) { <span class="badge badge-red">Erreur</span> }
                    @else if (l.doublon) {
                      <label class="sr-only" [for]="'d-' + l.ligne">Doublon de {{ l.doublon.nom }}</label>
                      <select [id]="'d-' + l.ligne" [name]="'d-' + l.ligne" [(ngModel)]="decisions[l.ligne]">
                        <option value="ignorer">Ignorer (existe : {{ l.doublon.nom }})</option>
                        <option value="mettre_a_jour">Mettre à jour</option>
                        <option value="creer">Créer quand même</option>
                      </select>
                    } @else { <span class="badge badge-green">Créer</span> }
                  </td>
                </tr>
              }
            </tbody>
          </table></div>
          @if (a.count > a.lignes.length) { <p class="mute">{{ a.lignes.length }} premières lignes affichées sur {{ a.count }}.</p> }
          <div class="navigation">
            <button class="btn btn-ghost" type="button" (click)="etape.set(2)">Précédent</button>
            <button class="btn btn-primary" type="button" (click)="appliquer()" [disabled]="envoi()">Appliquer</button>
          </div>
        }
      }
      @case (4) {
        <h2 class="titre-carte">5. Rapport</h2>
        @if (rapport(); as r) {
          <p class="success-msg">{{ r.resume.crees }} élément(s) créé(s), {{ r.resume.mis_a_jour }} mis à jour, {{ r.resume.ignores }} ignoré(s), {{ r.resume.erreurs }} ligne(s) en erreur.</p>
          @if (r.erreurs.length) {
            <ul class="mute">@for (e of r.erreurs; track e.ligne) { <li>Ligne {{ e.ligne }} : {{ e.erreurs.join(' ; ') }}</li> }</ul>
          }
          <p class="mute">Vous pouvez annuler cet import depuis l'historique tant que rien de ce qu'il a créé n'a servi.</p>
          <div class="navigation"><a class="btn btn-primary" routerLink="/imports">Historique des imports</a></div>
        }
      }
    }
  </section>
</div>`,
  styles: [`
.retour { display: inline-flex; align-items: center; min-height: 44px; font-size: var(--text-sm); }
.bandeau { margin-bottom: var(--space-3); }
.titre-carte { font-size: var(--text-lg); margin-bottom: var(--space-3); }
.mute { color: var(--text-mute); font-size: var(--text-sm); }
.etapes { list-style: none; display: grid; grid-template-columns: repeat(5, 1fr); gap: var(--space-2); margin: 0 0 var(--space-4); padding: 0;
  li { display: flex; align-items: center; gap: var(--space-2); min-height: 44px; padding: var(--space-2); border-radius: var(--radius-sm);
    border: 1px solid var(--border); color: var(--text-mute); font-size: var(--text-sm); font-weight: 600; background: var(--card); }
  li.active { border-color: var(--accent); color: var(--accent-deep); background: var(--accent-tint); }
  li.faite { color: var(--success); }
  .num { width: 28px; height: 28px; border-radius: var(--radius-full); display: flex; align-items: center; justify-content: center; background: var(--bg); flex-shrink: 0; } }
.choix { border: none; padding: 0; margin: 0 0 var(--space-3); legend { font-weight: 600; margin-bottom: var(--space-2); } }
.option { display: flex; align-items: center; gap: var(--space-2); min-height: 44px; cursor: pointer; input { width: 20px; height: 20px; } }
.grille-corr { display: grid; grid-template-columns: repeat(3, 1fr); gap: 0 var(--space-4); }
.navigation { display: flex; justify-content: flex-end; gap: var(--space-2); margin-top: var(--space-4); flex-wrap: wrap; }
.defile { overflow-x: auto; }
.en-erreur td { color: var(--danger); }
.analyse { display: flex; align-items: center; gap: var(--space-2); min-height: 44px; }
.spinner { width: 20px; height: 20px; border: 2px solid var(--border); border-top-color: var(--accent); border-radius: var(--radius-full); animation: tourne 0.8s linear infinite; }
@keyframes tourne { to { transform: rotate(360deg); } }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
textarea { width: 100%; font-family: var(--font-mono); }
.btn { min-height: 44px; display: inline-flex; align-items: center; }
select { min-height: 44px; }
@media (max-width: 899px) { .etapes { grid-template-columns: 1fr 1fr; } .grille-corr { grid-template-columns: 1fr; } }
`],
})
export class ImportNouveauComponent implements OnInit, OnDestroy {
  private api = inject(ImportsService);
  private route = inject(ActivatedRoute);
  protected etapes = ETAPES;
  protected libSource = LIBELLES_SOURCE;
  protected libChamp = LIBELLES_CHAMP;
  protected objets = Object.entries({ prestations: 'Prestations', clients: 'Clients', articles: 'Articles' });
  protected etape = signal(0);
  protected erreur = signal('');
  protected envoi = signal(false);
  protected enAnalyse = signal(false);
  protected imp = signal<ImportFichier | null>(null);
  protected apercu = signal<ApercuImport | null>(null);
  protected rapport = signal<RapportImport | null>(null);
  protected objet: ObjetImport = 'prestations';
  protected source = 'csv';
  protected colle = '';
  protected fichier: File | null = null;
  protected corr: Record<string, string> = {};
  protected memoriser = true;
  protected decisions: Record<number, string> = {};
  private minuterie: ReturnType<typeof setTimeout> | null = null;

  protected sources = () => SOURCES[this.objet];
  protected sansFichier = () => SANS_FICHIER.includes(this.source);

  ngOnInit(): void {
    const reprendre = Number(this.route.snapshot.queryParamMap.get('reprendre'));
    if (reprendre) {
      this.api.lire(reprendre).subscribe({
        next: i => { this.imp.set(i); this.objet = i.objet; this.source = i.source; this.etape.set(2); this.suivre(); },
        error: e => this.erreur.set(messageErreur(e)),
      });
    }
  }

  ngOnDestroy(): void { if (this.minuterie) clearTimeout(this.minuterie); }

  choisir(ev: Event): void {
    this.fichier = (ev.target as HTMLInputElement).files?.[0] ?? null;
  }

  gabarit(): void {
    this.api.gabarit(this.objet).subscribe({ next: b => telecharger(b, `gabarit-${this.objet}.csv`), error: e => this.erreur.set(messageErreur(e)) });
  }

  deposer(): void {
    if (!this.sansFichier() && this.source !== 'copier_coller' && !this.fichier) { this.erreur.set('Choisissez un fichier.'); return; }
    if (this.source === 'copier_coller' && !this.colle.trim()) { this.erreur.set('Collez le tableau à importer.'); return; }
    this.erreur.set('');
    this.envoi.set(true);
    this.api.deposer(this.objet, this.source, this.source === 'copier_coller' ? null : this.fichier, this.colle).subscribe({
      next: i => {
        this.imp.set(i);
        this.api.analyser(i.id).subscribe({
          next: () => { this.envoi.set(false); this.etape.set(2); this.suivre(); },
          error: e => { this.envoi.set(false); this.erreur.set(messageErreur(e)); },
        });
      },
      error: e => { this.envoi.set(false); this.erreur.set(messageErreur(e)); },
    });
  }

  /** Suivi de la tâche d'analyse (statut de l'import) jusqu'à « à valider ». */
  private suivre(): void {
    const i = this.imp();
    if (!i) return;
    this.enAnalyse.set(true);
    this.api.lire(i.id).subscribe({
      next: x => {
        this.imp.set(x);
        if (x.statut === 'analyse') { this.minuterie = setTimeout(() => this.suivre(), 1500); return; }
        this.enAnalyse.set(false);
        if (x.statut === 'a_valider') this.chargerApercu();
        else if (x.statut === 'depose') this.api.analyser(x.id).subscribe({ next: () => this.suivre(), error: e => this.erreur.set(messageErreur(e)) });
        else this.erreur.set('Cet import n’est plus à valider.');
      },
      error: e => { this.enAnalyse.set(false); this.erreur.set(messageErreur(e)); },
    });
  }

  private chargerApercu(): void {
    this.api.apercu(this.imp()!.id).subscribe({
      next: a => {
        this.apercu.set(a);
        this.corr = { ...(a.correspondance ?? {}) };
        this.decisions = {};
        for (const l of a.lignes) if (l.doublon) this.decisions[l.ligne] = 'ignorer';
      },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }

  reanalyser(): void {
    this.erreur.set('');
    this.api.correspondance(this.imp()!.id, this.corr, this.memoriser).subscribe({
      next: () => this.suivre(),
      error: e => this.erreur.set(messageErreur(e)),
    });
  }

  protected detail(v: Record<string, string>): string {
    return Object.entries(v).filter(([k, x]) => x && !['nom', 'prenom', 'variante'].includes(k))
      .map(([k, x]) => `${LIBELLES_CHAMP[k] ?? k} : ${x}`).join(' · ');
  }

  appliquer(): void {
    this.envoi.set(true);
    this.erreur.set('');
    const d: Record<string, string> = {};
    for (const [k, v] of Object.entries(this.decisions)) d[k] = v;
    this.api.appliquer(this.imp()!.id, d).subscribe({
      next: r => { this.envoi.set(false); this.rapport.set(r.rapport); this.etape.set(4); },
      error: e => { this.envoi.set(false); this.erreur.set(messageErreur(e)); },
    });
  }
}
