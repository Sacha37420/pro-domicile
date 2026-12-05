import { Injectable, inject } from '@angular/core';
import { Api } from './api';
import { AdresseClient, Client, FicheSante, Page, SyntheseClient } from './modeles';

/** Clients, adresses, fiche santé, synthèse. */
@Injectable({ providedIn: 'root' })
export class ClientsService {
  private api = inject(Api);

  lister(params: { recherche?: string; archive?: boolean; page?: number } = {}) {
    return this.api.get<Page<Client>>('clients/', params);
  }
  creer(c: Partial<Client>) { return this.api.post<Client>('clients/', c); }
  lire(id: number) { return this.api.get<Client>(`clients/${id}/`); }
  modifier(id: number, c: Partial<Client>) { return this.api.patch<Client>(`clients/${id}/`, c); }
  supprimer(id: number) { return this.api.delete(`clients/${id}/`); }

  adresses(id: number) { return this.api.get<AdresseClient[]>(`clients/${id}/adresses/`); }
  ajouterAdresse(id: number, a: Partial<AdresseClient>) {
    return this.api.post<AdresseClient>(`clients/${id}/adresses/`, a);
  }
  modifierAdresse(id: number, a: Partial<AdresseClient>) { return this.api.patch<AdresseClient>(`adresses/${id}/`, a); }
  supprimerAdresse(id: number) { return this.api.delete(`adresses/${id}/`); }

  synthese(id: number) { return this.api.get<SyntheseClient>(`clients/${id}/synthese/`); }

  ficheSante(id: number) { return this.api.get<FicheSante>(`clients/${id}/fiche-sante/`); }
  enregistrerFicheSante(id: number, f: Partial<FicheSante>) {
    return this.api.put<FicheSante>(`clients/${id}/fiche-sante/`, f);
  }
}
