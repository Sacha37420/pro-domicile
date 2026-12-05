import { Injectable, inject } from '@angular/core';
import { Api } from './api';
import { BaremeKm, Page, Trajet, Vehicule } from './modeles';

/** Module déplacements : une méthode typée par route (adresse lue dans env.js par `Api`).
 *  Les routes des risques (soirées, incidents, simulation) s'y ajoutent avec le lot risques. */
@Injectable({ providedIn: 'root' })
export class DeplacementsService {
  private api = inject(Api);

  recalculer(date: string) { return this.api.post<{ job: string }>('trajets/recalculer/', { date }); }

  vehicules(page = 1) { return this.api.get<Page<Vehicule>>('vehicules/', { page }); }
  creerVehicule(corps: Partial<Vehicule>) { return this.api.post<Vehicule>('vehicules/', corps); }
  modifierVehicule(id: number, corps: Partial<Vehicule>) { return this.api.patch<Vehicule>(`vehicules/${id}/`, corps); }
  supprimerVehicule(id: number) { return this.api.delete<void>(`vehicules/${id}/`); }

  trajets(params: { du?: string; au?: string; page?: number } = {}) { return this.api.get<Page<Trajet>>('trajets/', params); }
  corrigerTrajet(id: number, km: string) { return this.api.patch<Trajet>(`trajets/${id}/`, { km }); }

  bareme(params: { annee?: number | null; page?: number } = {}) { return this.api.get<Page<BaremeKm>>('bareme-km/', params); }
  ligneBareme(id: number) { return this.api.get<BaremeKm>(`bareme-km/${id}/`); }
  creerLigneBareme(corps: Partial<BaremeKm>) { return this.api.post<BaremeKm>('bareme-km/', corps); }
  modifierLigneBareme(id: number, corps: Partial<BaremeKm>) { return this.api.patch<BaremeKm>(`bareme-km/${id}/`, corps); }
  supprimerLigneBareme(id: number) { return this.api.delete<void>(`bareme-km/${id}/`); }
}
