import { Component, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { HttpErrorResponse } from '@angular/common/http';
import { AiStatusService } from '../shared/lab-ai/ai-status.service';
import { AiStatus, manageHref } from '../shared/lab-ai/lab-ai';
import { STYLES_PAGES } from '../shared/styles-pages';
import { SitesService } from './sites.service';
import { EtatGithub } from './modeles';
import { lienSur } from './liens';

/**
 * Parcours « Connexions » des sites (contrat I5), pour un public non technique : pourquoi GitHub,
 * pourquoi Modal, ce que ça coûte, et l'état de chacun (`github/etat`, `ai-status`).
 */
@Component({
  selector: 'app-relier-sites',
  standalone: true,
  imports: [RouterLink],
  template: `
<div class="page">
  <a routerLink="/sites" class="retour">‹ Mes sites</a>
  <h1>Relier GitHub et l'assistant</h1>
  <p class="subtitle">Deux comptes à relier une seule fois. Vous gardez la main sur les deux : l'app ne conserve aucun
    mot de passe, et vous pouvez les délier à tout moment.</p>

  <section class="card bloc etape" aria-labelledby="t-github">
    <h2 id="t-github" class="titre-carte"><span class="num">1</span> GitHub — pour mettre votre site en ligne</h2>
    <p><strong>Pourquoi ?</strong> GitHub est un service qui héberge gratuitement des sites internet (« GitHub Pages »).
      Quand vous cliquez « Publier », l'app dépose votre site dans <em>votre</em> compte GitHub, qui le met en ligne à une
      adresse du type <code>https://votre-compte.github.io/mon-site/</code>.</p>
    <p><strong>Combien ça coûte ?</strong> Rien : un site public sur GitHub Pages est gratuit.</p>
    <p><strong>À savoir :</strong> le site est public, comme toute vitrine — n'y mettez rien de privé. L'app ne peut créer et
      modifier que des dépôts <em>publics</em> de votre compte, jamais vos dépôts privés.</p>
    <ol class="pas">
      <li>Si vous n'avez pas de compte, créez-en un sur <a href="https://github.com/signup" target="_blank" rel="noopener noreferrer">github.com</a>
        (une adresse email et un mot de passe suffisent).</li>
      <li>Cliquez « Relier mon compte GitHub » ci-dessous, puis « Authorize » sur la page de GitHub.</li>
      <li>Revenez ici et cliquez « Vérifier ».</li>
    </ol>
    <div class="etat">
      @if (chargeGithub()) { <span class="mute">Vérification…</span> }
      @else if (github(); as g) {
        @if (g.relie) {
          <span class="badge badge-green">Relié</span> <span>Compte GitHub : <strong>{{ g.compte }}</strong></span>
        } @else {
          <span class="badge badge-yellow">Pas encore relié</span>
          @if (lien(g.connect_url); as l) { <a class="btn btn-primary" [href]="l" target="_blank" rel="noopener noreferrer">Relier mon compte GitHub</a> }
        }
      } @else if (erreurGithub()) { <span class="error-msg">{{ erreurGithub() }}</span> }
      <button class="btn btn-ghost" type="button" (click)="verifierGithub()">Vérifier</button>
    </div>
  </section>

  <section class="card bloc etape" aria-labelledby="t-modal">
    <h2 id="t-modal" class="titre-carte"><span class="num">2</span> Modal — pour l'assistant qui vous aide à construire</h2>
    <p><strong>Pourquoi ?</strong> L'assistant est une intelligence artificielle qui tourne sur <em>votre</em> compte Modal,
      un service de calcul. Ainsi, vos demandes ne passent par aucun autre compte que le vôtre.</p>
    <p><strong>Combien ça coûte ?</strong> L'offre « Starter » de Modal inclut un crédit de 30 $ par mois, largement assez
      pour construire un site. Pour ne jamais rien payer au-delà, réglez votre limite de dépense à 0 $ dans le tableau de bord
      de Modal (« Settings », « Usage and billing »). L'assistant est facultatif : l'éditeur marche sans lui.</p>
    <ol class="pas">
      <li>Créez un compte sur <a href="https://modal.com/signup" target="_blank" rel="noopener noreferrer">modal.com</a>.</li>
      <li>Dans le lab, ouvrez « Mes clés » d'oauth-hub et déposez votre jeton Modal (le lien ci-dessous vous y mène).</li>
      <li>Activez l'IA de Pro Domicile, attendez qu'elle soit prête (quelques minutes la première fois), puis « Vérifier ».</li>
    </ol>
    <div class="etat">
      @if (chargeIa()) { <span class="mute">Vérification…</span> }
      @else if (ia(); as s) {
        @if (s.ready) { <span class="badge badge-green">Prêt</span> <span>L'assistant est prêt.</span> }
        @else {
          <span class="badge badge-yellow">Pas encore prêt</span> <span>{{ s.detail }}</span>
          @if (lienIa(s); as l) { <a class="btn btn-primary" [href]="l" target="_blank" rel="noopener noreferrer">{{ s.manage_label }}</a> }
        }
      } @else { <span class="mute">État de l'assistant indisponible pour le moment.</span> }
      <button class="btn btn-ghost" type="button" (click)="verifierIa()">Vérifier</button>
    </div>
  </section>

  <p><a class="btn btn-primary" routerLink="/sites">Aller à mes sites</a></p>
</div>`,
  styles: [STYLES_PAGES, `
.subtitle { color: var(--text-mute); margin-bottom: var(--space-4); }
.retour { display: inline-flex; align-items: center; min-height: 44px; color: var(--accent); }
.etape p { margin-bottom: var(--space-2); line-height: 1.5; }
.num {
  display: inline-grid; place-items: center; width: 32px; height: 32px; margin-right: var(--space-2);
  border-radius: var(--radius-full); background: var(--accent); color: var(--accent-on); font-size: var(--text-base);
}
.pas { margin: var(--space-2) 0 var(--space-3) var(--space-5); display: grid; gap: var(--space-1); }
.etat { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; }
`],
})
export class RelierComponent implements OnInit {
  private api = inject(SitesService);
  private iaService = inject(AiStatusService);
  protected github = signal<EtatGithub | null>(null);
  protected erreurGithub = signal('');
  protected chargeGithub = signal(true);
  protected ia = signal<AiStatus | null>(null);
  protected chargeIa = signal(true);

  ngOnInit(): void {
    this.verifierGithub();
    this.verifierIa();
  }

  protected verifierGithub(): void {
    this.chargeGithub.set(true);
    this.erreurGithub.set('');
    this.api.etatGithub().subscribe({
      next: g => { this.github.set(g); this.chargeGithub.set(false); },
      error: (e: unknown) => {
        this.github.set(null);
        this.chargeGithub.set(false);
        const code = e instanceof HttpErrorResponse ? e.error?.code : null;
        this.erreurGithub.set(code === 'oauth_hub_non_autorise'
          ? "Le lab n'a pas encore autorisé Pro Domicile à utiliser GitHub. Prévenez l'administrateur du lab."
          : 'Le service de connexion du lab ne répond pas pour le moment. Réessayez dans quelques minutes.');
      },
    });
  }

  protected verifierIa(): void {
    this.chargeIa.set(true);
    this.iaService.load().subscribe(s => { this.ia.set(s); this.chargeIa.set(false); });
  }

  protected lien(u: string | null): string | null {
    return lienSur(u);
  }

  protected lienIa(s: AiStatus): string | null {
    return s.manage_label ? manageHref(s.manage_url, window.location.origin) : null;
  }
}
