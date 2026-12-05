import { Injectable, inject, signal } from '@angular/core';
import { Api } from './api';
import { Accueil } from './modeles';

/** Accueil et compteur « À traiter » (liste détaillée : PaiementsService.aTraiter). */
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
