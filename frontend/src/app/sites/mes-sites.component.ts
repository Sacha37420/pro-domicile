import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { HttpErrorResponse } from '@angular/common/http';
import { messageErreur } from '../core/erreurs';
import { STYLES_PAGES } from '../shared/styles-pages';
import { SitesService } from './sites.service';
import { BADGES_ETAT, EtatGithub, LIBELLES_ETAT, RE_DEPOT, Site, depotDepuisNom, tailleLisible } from './modeles';
import { lienGithub, lienSur } from './liens';

/**
 * « Mes sites » (contrat I5) : liste, création, état, lien public, « Publier »,
 * « Activer GitHub Pages » quand GitHub ne l'a pas fait de lui-même.
 */
@Component({
  selector: 'app-mes-sites',
  standalone: true,
  imports: [FormsModule, RouterLink],
  template: `
<div class="page">
  <div class="page-header">
    <div>
      <h1>Mes sites</h1>
      <p class="subtitle">Votre site internet, construit ici, publié gratuitement sur GitHub Pages.</p>
    </div>
    <div class="actions"><a class="btn btn-ghost" routerLink="/sites/connexions">Relier GitHub et l'assistant</a></div>
  </div>

  @if (github(); as g) {
    @if (!g.relie) {
      <p class="avertissement" role="status">Pour mettre un site en ligne, reliez d'abord votre compte GitHub (gratuit).
        <a class="btn btn-secondary" routerLink="/sites/connexions">Voir comment faire</a></p>
    }
  }
  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}
    @if (lienGithub(); as l) { <a [href]="l" target="_blank" rel="noopener noreferrer">Relier mon compte GitHub</a> }</p> }
  @if (info()) { <p class="success-msg" role="status">{{ info() }}</p> }

  <section class="card bloc" aria-labelledby="t-nouveau">
    <div class="entete">
      <h2 id="t-nouveau" class="titre-carte">Nouveau site</h2>
      <button class="btn btn-secondary" type="button" (click)="ouvert.set(!ouvert())" [attr.aria-expanded]="ouvert()">
        {{ ouvert() ? 'Fermer' : 'Créer un site' }}</button>
    </div>
    @if (ouvert()) {
      <form class="grille-form" (ngSubmit)="creer()">
        <div class="form-group"><label for="s-nom">Nom du site</label>
          <input id="s-nom" name="nom" maxlength="80" [(ngModel)]="nom" (ngModelChange)="proposerDepot()" placeholder="Salon Marie" /></div>
        <div class="form-group"><label for="s-depot">Adresse (nom du dépôt GitHub)</label>
          <input id="s-depot" name="depot" maxlength="63" [(ngModel)]="depot" (ngModelChange)="depotModifie = true" />
          <span class="mute">Votre site sera à https://&lt;votre-compte&gt;.github.io/{{ depot || '…' }}/ — minuscules, chiffres et tirets.</span></div>
        <div class="pleine"><button class="btn btn-primary" type="submit" [disabled]="!nom.trim() || !depotValide()">Créer et ouvrir l'éditeur</button></div>
      </form>
    }
  </section>

  @if (chargement()) { <p class="loading-msg">Chargement…</p> }
  @else if (!sites().length) { <p class="empty-msg">Aucun site pour l'instant. Créez-en un : un modèle simple vous attend dans l'éditeur.</p> }
  @for (s of sites(); track s.id) {
    <section class="card bloc site" [attr.aria-labelledby]="'t-' + s.id">
      <div class="entete">
        <div>
          @if (renomme() === s.id) {
            <form class="actions" (ngSubmit)="renommer(s)">
              <label class="sr-only" [for]="'n-' + s.id">Nouveau nom</label>
              <input [id]="'n-' + s.id" name="nouveauNom" maxlength="80" [(ngModel)]="nouveauNom" />
              <button class="btn btn-primary" type="submit">Valider</button>
              <button class="btn btn-ghost" type="button" (click)="renomme.set(null)">Annuler</button>
            </form>
          } @else {
            <h2 [id]="'t-' + s.id" class="titre-carte">{{ s.nom }}</h2>
          }
          <span class="badge" [class]="'badge ' + badges[s.etat]">{{ libelles[s.etat] }}</span>
          <span class="mute"> · dépôt « {{ s.depot }} » · médias {{ taille(s.taille_medias) }} sur {{ taille(s.quota_medias) }}</span>
        </div>
        <div class="actions">
          <a class="btn btn-primary" [routerLink]="['/sites', s.id, 'editeur']">Modifier</a>
          <button class="btn btn-secondary" type="button" [disabled]="enPublication() === s.id" (click)="publier(s)">
            {{ enPublication() === s.id ? 'Publication…' : (s.etat === 'brouillon' ? 'Publier' : 'Publier à nouveau') }}</button>
        </div>
      </div>
      @if (s.url_publique) {
        <p>En ligne : <a [href]="gh(s.url_publique)" target="_blank" rel="noopener noreferrer">{{ s.url_publique }}</a>
          @if (s.publie_le) { <span class="mute"> — publié le {{ date(s.publie_le) }} (version {{ s.publie_version }})</span> }</p>
      }
      @if (s.pages_etat === 'a_activer' && s.lien_activation) {
        <div class="avertissement">
          <p><strong>Dernière étape, à faire une fois :</strong> GitHub n'a pas encore mis votre site en ligne.</p>
          <ol>
            <li>Ouvrez <a [href]="gh(s.lien_activation)" target="_blank" rel="noopener noreferrer">les réglages « Pages » de votre dépôt</a>.</li>
            <li>Sous « Build and deployment », choisissez « Deploy from a branch », la branche « main » et le dossier « / (root) ».</li>
            <li>Cliquez « Save ». Le site apparaît en une à deux minutes.</li>
          </ol>
        </div>
      }
      @if (s.erreur) { <p class="error-msg">Dernière publication : {{ s.erreur.detail }}</p> }
      <div class="actions secondaires">
        <button class="btn btn-ghost" type="button" (click)="renomme.set(s.id); nouveauNom = s.nom">Renommer</button>
        <button class="btn btn-ghost" type="button" (click)="supprimer(s)">Supprimer</button>
      </div>
    </section>
  }
</div>`,
  styles: [STYLES_PAGES, `
.subtitle { color: var(--text-mute); }
.avertissement { padding: var(--space-3); background: var(--warning-tint); border-radius: var(--radius-sm); margin-bottom: var(--space-4); }
.avertissement ol { margin: var(--space-2) 0 0 var(--space-5); }
.site p { margin-top: var(--space-2); }
.secondaires { margin-top: var(--space-3); }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
input { min-height: 44px; }
`],
})
export class MesSitesComponent implements OnInit {
  private api = inject(SitesService);
  private router = inject(Router);
  protected sites = signal<Site[]>([]);
  protected github = signal<EtatGithub | null>(null);
  protected chargement = signal(true);
  protected erreur = signal('');
  protected info = signal('');
  protected lienGithub = signal<string | null>(null);
  protected ouvert = signal(false);
  protected renomme = signal<string | null>(null);
  protected enPublication = signal<string | null>(null);
  protected nom = '';
  protected depot = '';
  protected nouveauNom = '';
  protected depotModifie = false;
  protected readonly libelles = LIBELLES_ETAT;
  protected readonly badges = BADGES_ETAT;
  protected readonly taille = tailleLisible;

  ngOnInit(): void {
    this.charger();
    this.api.etatGithub().subscribe({ next: g => this.github.set(g), error: () => this.github.set(null) });
  }

  private charger(): void {
    this.api.lister().subscribe({
      next: s => { this.sites.set(s); this.chargement.set(false); },
      error: e => { this.erreur.set(messageErreur(e)); this.chargement.set(false); },
    });
  }

  protected gh(u: string | null): string | null { return lienGithub(u); }

  protected date(iso: string): string {
    return new Date(iso).toLocaleDateString('fr-FR', { day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit' });
  }

  protected proposerDepot(): void {
    if (!this.depotModifie) this.depot = depotDepuisNom(this.nom);
  }

  protected depotValide(): boolean {
    return RE_DEPOT.test(this.depot);
  }

  protected creer(): void {
    this.erreur.set('');
    this.api.creer(this.nom.trim(), this.depot).subscribe({
      next: s => { void this.router.navigate(['/sites', s.id, 'editeur']); },
      error: e => this.erreur.set(e instanceof HttpErrorResponse && e.error?.code === 'depot_pris'
        ? `Vous avez déjà un site à l'adresse « ${this.depot} » : choisissez-en une autre.` : messageErreur(e)),
    });
  }

  protected renommer(s: Site): void {
    this.api.renommer(s.id, this.nouveauNom.trim()).subscribe({
      next: n => { this.sites.update(l => l.map(x => (x.id === n.id ? n : x))); this.renomme.set(null); },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }

  protected supprimer(s: Site): void {
    const msg = `Supprimer « ${s.nom} » ? Le brouillon et ses médias seront effacés de l'app.`
      + (s.url_publique ? `\n\nLe site déjà publié reste en ligne sur GitHub (dépôt « ${s.depot} ») : pour le retirer, supprimez ce dépôt sur GitHub.` : '');
    if (!confirm(msg)) return;
    this.api.supprimer(s.id).subscribe({
      next: () => {
        this.sites.update(l => l.filter(x => x.id !== s.id));
        this.info.set(s.url_publique ? `« ${s.nom} » supprimé de l'app. Le dépôt GitHub « ${s.depot} » existe toujours.` : `« ${s.nom} » supprimé.`);
      },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }

  protected publier(s: Site): void {
    this.enPublication.set(s.id);
    this.erreur.set('');
    this.info.set('');
    this.lienGithub.set(null);
    this.api.publier(s.id).subscribe({
      next: r => {
        this.sites.update(l => l.map(x => (x.id === r.site.id ? r.site : x)));
        this.info.set(`« ${s.nom} » publié : ${r.fichiers} fichier(s) envoyé(s), ${r.inchanges} inchangé(s).`);
        this.enPublication.set(null);
      },
      error: e => {
        const corps = e instanceof HttpErrorResponse ? e.error : null;
        if (corps?.code === 'github_non_relie') this.lienGithub.set(lienSur(corps.connect_url));
        this.erreur.set(messageErreur(e));
        this.enPublication.set(null);
        this.charger();
      },
    });
  }
}
