import { Injectable, computed, inject, signal } from '@angular/core';
import { KeycloakService } from './keycloak.service';

const CLE = 'pro-domicile-professionnel-lu';

/**
 * Qui lit quoi. Un professionnel lit ses propres données. Un comptable choisit le professionnel qui
 * l'a invité : ses appels portent alors l'en-tête `X-Professionnel` (DECISIONS.md, D7) et
 * l'interface passe en lecture seule. Seul l'email du professionnel choisi est gardé, pour la
 * session de l'onglet ; ce n'est pas un secret.
 */
@Injectable({ providedIn: 'root' })
export class ContexteService {
  private kc = inject(KeycloakService);

  readonly professionnelLu = signal<string | null>(sessionStorage.getItem(CLE));
  readonly lectureSeule = computed(() => !!this.professionnelLu());

  get estAdmin(): boolean {
    return this.kc.groups.some(g => g.replace(/^\/+/, '') === 'admins');
  }

  lire(email: string | null): void {
    if (email) sessionStorage.setItem(CLE, email);
    else sessionStorage.removeItem(CLE);
    this.professionnelLu.set(email);
  }
}
