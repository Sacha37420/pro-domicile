import { Injectable, inject } from '@angular/core';
import { tap } from 'rxjs';
import { Api } from './api';
import { ConflitAgenda, Page, RegleImport, ResultatSynchro } from './modeles';

/** Agenda : règles d'import, conflits, synchronisation à la demande. */
@Injectable({ providedIn: 'root' })
export class AgendaService {
  private api = inject(Api);

  regles(page = 1) { return this.api.get<Page<RegleImport>>('regles-import/', { page }); }
  creerRegle(corps: Partial<RegleImport>) { return this.api.post<RegleImport>('regles-import/', corps); }
  modifierRegle(id: number, corps: Partial<RegleImport>) { return this.api.patch<RegleImport>(`regles-import/${id}/`, corps); }
  supprimerRegle(id: number) { return this.api.delete(`regles-import/${id}/`); }
  conflits(params: { rendez_vous?: number; page?: number } = {}) { return this.api.get<Page<ConflitAgenda>>('conflits-agenda/', params); }
  resoudre(id: number, choix: 'garder_app' | 'garder_agenda') {
    return this.api.post<ConflitAgenda>(`conflits-agenda/${id}/resoudre/`, { choix }).pipe(
      tap(() => this.ecrire().subscribe({ error: () => undefined })));
  }
  /** Termine les écritures d'agenda en attente (tâche ecrire_agenda), avec la session de l'utilisateur. */
  ecrire() { return this.api.post<{ reussies: number; echouees: number }>('agenda/ecrire/'); }
  synchroniser() { return this.api.post<ResultatSynchro>('agenda/synchroniser/'); }
}
