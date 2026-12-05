import { Injectable, inject, signal } from '@angular/core';
import { Api } from './api';
import { Accueil } from './modeles';

/** Accueil. `GET /api/a-traiter/` s'ajoute au lot 5. */
@Injectable({ providedIn: 'root' })
export class AccueilService {
  private api = inject(Api);
  /** Compteur « À traiter », rafraîchi après une action qui le change (clôture…). */
  readonly aTraiter = signal<number | null>(null);

  aujourdhui(date?: string) { return this.api.get<Accueil>('aujourdhui/', { date }); }

  rafraichirCompteur(): void {
    this.aujourdhui().subscribe({ next: a => this.aTraiter.set(a.a_traiter), error: () => {} });
  }
}
