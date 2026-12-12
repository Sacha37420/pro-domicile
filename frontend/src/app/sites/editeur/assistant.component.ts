import { Component, Input, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { HttpErrorResponse } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import { AiErrorComponent } from '../../shared/lab-ai/ai-error.component';
import { AiStatusBannerComponent } from '../../shared/lab-ai/ai-status-banner.component';
import { readAiError } from '../../shared/lab-ai/lab-ai';
import { messageErreur } from '../../core/erreurs';
import { SitesService } from '../sites.service';
import { ContexteAssistant } from '../modeles';
import { MAX_TOURS, MessageIA, lancerDemande } from '../pur/boucle';
import { AppelOutil, ResultatOutil, libelleAppel } from '../pur/outils';

/** Ce que l'éditeur fournit au panneau de l'assistant. */
export interface PontAssistant {
  contexte(): ContexteAssistant;
  /** Applique les appels d'une réponse : un seul pas d'annulation. */
  appliquer(appels: AppelOutil[]): Promise<{ resultats: ResultatOutil[]; reponse: number }>;
  peutAnnuler(reponse: number): boolean;
  annuler(reponse: number): boolean;
}

interface Bulle {
  role: 'user' | 'assistant';
  texte: string;
  actions?: { libelle: string; ok: boolean; erreur?: string }[];
  /** Numéro de réponse appliquée (pour « Annuler la réponse »). */
  reponse?: number;
  annulee?: boolean;
}

/**
 * Panneau de l'assistant (contrat I3, I5) : bandeau d'état de l'IA (modal-ia v7), conversation,
 * actions faites dans la page, « Annuler la réponse », erreurs `ai_*` par `<app-ai-error>`.
 */
@Component({
  selector: 'app-assistant-site',
  standalone: true,
  imports: [FormsModule, AiStatusBannerComponent, AiErrorComponent],
  template: `
<app-ai-status-banner />
<h2>Assistant</h2>
<p class="mute">Décrivez ce que vous voulez : « ajoute une section avec mes trois prestations et leurs prix »,
  « mets le titre en plus grand sur mobile », « insère la photo du salon après le titre ». Il agit dans la page ;
  chaque réponse s'annule d'un clic.</p>

<div class="fil" aria-live="polite">
  @for (b of bulles(); track $index) {
    <div class="bulle" [class.moi]="b.role === 'user'">
      @if (b.texte) { <p>{{ b.texte }}</p> }
      @if (b.actions?.length) {
        <ul class="actions-ia">
          @for (a of b.actions; track $index) {
            <li [class.ko]="!a.ok">{{ a.ok ? '✓' : '✗' }} {{ a.libelle }}@if (a.erreur) { — <span class="mute">{{ a.erreur }}</span> }</li>
          }
        </ul>
        @if (b.annulee) { <p class="mute">Réponse annulée.</p> }
        @else if (b.reponse && pont.peutAnnuler(b.reponse)) {
          <button type="button" class="btn btn-ghost" (click)="annuler(b)">Annuler la réponse</button>
        }
      }
    </div>
  }
  @if (enCours()) { <p class="mute" role="status">L'assistant travaille… (tour {{ tour() }} sur {{ maxTours }} au plus)</p> }
</div>

@if (erreurIa()) { <app-ai-error [error]="erreurIa()" /> }
@if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }

<form class="saisie" (ngSubmit)="envoyer()">
  <label for="a-demande" class="sr-only">Votre demande</label>
  <textarea id="a-demande" name="demande" rows="3" maxlength="2000" [(ngModel)]="demande"
            placeholder="Votre demande…" [disabled]="enCours()" (keydown.control.enter)="envoyer()"></textarea>
  <div class="boutons">
    @if (enCours()) {
      <button type="button" class="btn btn-ghost" (click)="arreter()">Arrêter</button>
    } @else {
      <button type="submit" class="btn btn-primary" [disabled]="!demande.trim()">Envoyer</button>
      <button type="button" class="btn btn-ghost" [disabled]="!bulles().length" (click)="recommencer()">Nouvelle conversation</button>
    }
  </div>
</form>`,
  styles: [`
:host { display: flex; flex-direction: column; gap: var(--space-3); }
h2 { font-size: var(--text-lg); }
.mute { color: var(--text-mute); font-size: var(--text-sm); }
.fil { display: flex; flex-direction: column; gap: var(--space-2); }
.bulle { padding: var(--space-2) var(--space-3); border-radius: var(--radius-md); background: var(--bg); font-size: var(--text-sm); }
.bulle.moi { background: var(--accent-tint); align-self: flex-end; max-width: 90%; }
.bulle p { margin: 0 0 var(--space-1); white-space: pre-wrap; }
.actions-ia { list-style: none; margin: var(--space-1) 0; display: grid; gap: 2px; }
.actions-ia .ko { color: var(--danger); }
.saisie { display: grid; gap: var(--space-2); }
textarea { width: 100%; min-height: 88px; }
.boutons { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.btn { min-height: 44px; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
`],
})
export class AssistantComponent {
  @Input({ required: true }) siteId!: string;
  @Input({ required: true }) pont!: PontAssistant;
  private api = inject(SitesService);

  protected bulles = signal<Bulle[]>([]);
  protected enCours = signal(false);
  protected tour = signal(0);
  protected erreur = signal('');
  protected erreurIa = signal<unknown>(null);
  protected demande = '';
  protected readonly maxTours = MAX_TOURS;
  private historique: MessageIA[] = [];
  private stop = false;

  protected async envoyer(): Promise<void> {
    const texte = this.demande.trim();
    if (!texte || this.enCours()) return;
    this.demande = '';
    this.erreur.set('');
    this.erreurIa.set(null);
    this.stop = false;
    this.enCours.set(true);
    this.tour.set(0);
    this.bulles.update(b => [...b, { role: 'user', texte }]);
    let numero = 0;
    const fin = await lancerDemande({
      historique: this.historique,
      demande: texte,
      appeler: messages => {
        this.tour.update(t => t + 1);
        return firstValueFrom(this.api.assistant(this.siteId, { messages, contexte: this.pont.contexte() }));
      },
      appliquer: async appels => {
        const r = await this.pont.appliquer(appels);
        numero = r.reponse;
        return r.resultats;
      },
      arrete: () => this.stop,
      surTour: ({ reponse, resultats }) => {
        const appels = reponse.tool_calls ?? [];
        const actions = appels.map((a, i) => ({ libelle: libelleAppel(a), ok: !!resultats[i]?.ok, erreur: resultats[i]?.erreur }));
        const bulle: Bulle = { role: 'assistant', texte: reponse.content ?? '', actions };
        if (appels.length && resultats.some(r => r.ok)) bulle.reponse = numero;
        if (bulle.texte || actions.length) this.bulles.update(b => [...b, bulle]);
      },
    });
    this.historique = fin.messages;
    if (fin.fin === 'erreur') {
      // La demande sans réponse est retirée de l'historique : elle sera reposée telle quelle.
      if (this.historique.at(-1)?.role === 'user') this.historique = this.historique.slice(0, -1);
      if (readAiError(fin.erreur)) this.erreurIa.set(fin.erreur);
      else this.erreur.set(fin.erreur instanceof HttpErrorResponse ? messageErreur(fin.erreur) : "L'assistant n'a pas pu répondre.");
    } else if (fin.fin === 'limite') {
      this.erreur.set(`L'assistant s'est arrêté après ${MAX_TOURS} échanges. Demandez-lui de continuer si le travail n'est pas fini.`);
    } else if (fin.fin === 'arrete') {
      this.bulles.update(b => [...b, { role: 'assistant', texte: 'Arrêté.' }]);
    }
    this.enCours.set(false);
  }

  protected arreter(): void {
    this.stop = true;
  }

  protected annuler(b: Bulle): void {
    if (b.reponse && this.pont.annuler(b.reponse)) {
      this.bulles.update(l => l.map(x => (x === b ? { ...x, annulee: true } : x)));
      this.historique.push({ role: 'user', content: "(J'ai annulé ta dernière réponse : la page est revenue à l'état d'avant.)" });
      this.historique.push({ role: 'assistant', content: "D'accord." });
    } else {
      this.erreur.set("Cette réponse ne peut plus être annulée : la page a changé depuis. Utilisez « Annuler » de la barre d'outils.");
    }
  }

  protected recommencer(): void {
    this.historique = [];
    this.bulles.set([]);
    this.erreur.set('');
    this.erreurIa.set(null);
  }
}
