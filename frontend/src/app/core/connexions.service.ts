import { Injectable, inject } from '@angular/core';
import { Api } from './api';
import { AgendaGoogle, Connexion, ExecutionSynchro, Page, ResultatSynchro, ResultatTest } from './modeles';

/** Connexions aux sources (agenda, paiements). Les secrets s'écrivent, ils ne se relisent jamais. */
@Injectable({ providedIn: 'root' })
export class ConnexionsService {
  private api = inject(Api);

  lister(params: { categorie?: string; page?: number } = {}) { return this.api.get<Page<Connexion>>('connexions/', params); }
  creer(corps: Record<string, unknown>) { return this.api.post<Connexion>('connexions/', corps); }
  modifier(id: number, corps: Record<string, unknown>) { return this.api.patch<Connexion>(`connexions/${id}/`, corps); }
  supprimer(id: number) { return this.api.delete(`connexions/${id}/`); }
  tester(id: number) { return this.api.post<ResultatTest>(`connexions/${id}/tester/`); }
  agendas(id: number) { return this.api.get<{ agendas: AgendaGoogle[] }>(`connexions/${id}/agendas/`); }
  reprise(id: number) { return this.api.post<ResultatSynchro['resultats'][number]>(`connexions/${id}/reprise/`); }
  regenererJetonWebhook(id: number) { return this.api.post<{ adresse_webhook: string }>(`connexions/${id}/regenerer-jeton-webhook/`); }
  /** Relevé de versements d'une plateforme (CSV ou Excel) : un paiement par versement, sans doublon. */
  importerReleve(canal: number, fichier: File) {
    const f = new FormData();
    f.append('canal', String(canal));
    f.append('fichier', fichier, fichier.name);
    return this.api.post<{ importes: number; ignores: number; erreurs: { ligne: number; erreur: string }[] }>('imports/releve-plateforme/', f);
  }
  executions(connexion?: number) { return this.api.get<Page<ExecutionSynchro>>('executions-synchro/', { connexion }); }
}
