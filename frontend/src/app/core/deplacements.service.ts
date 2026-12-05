import { Injectable, inject } from '@angular/core';
import { Api } from './api';
import { BaremeKm, Incident, IncidentDeclare, Page, Risque, RisqueMensuel, Simulation, Trajet, Vehicule } from './modeles';

/** Module déplacements et risques : une méthode typée par route (adresse lue dans env.js par `Api`). */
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

  risqueMensuel(mois: string) { return this.api.get<RisqueMensuel>('risques/mensuel/', { mois }); }
  declarerIncident(corps: { date: string; risque: number; trajet?: number | null; montant_reel?: string;
                            jours_immobilisation_reels?: string; commentaire?: string }, piece?: File | null) {
    if (!piece) return this.api.post<IncidentDeclare>('incidents/', corps);
    const f = new FormData();
    for (const [k, v] of Object.entries(corps)) if (v !== undefined && v !== null && v !== '') f.append(k, String(v));
    f.append('piece', piece, piece.name);
    return this.api.post<IncidentDeclare>('incidents/', f);
  }
  pieceIncident(id: number) { return this.api.blob(`incidents/${id}/piece/`); }
  recalibrer(id: number, probabilite: string) { return this.api.post<{ id: number; probabilite: string }>(`risques/${id}/recalibrer/`, { probabilite }); }
  declarerSoiree(fin_le?: string) { return this.api.post<{ id: number; fin_le: string }>('soirees/', fin_le ? { fin_le } : {}); }
  risques(page = 1) { return this.api.get<Page<Risque>>('risques/', { page }); }
  creerRisque(corps: Partial<Risque>) { return this.api.post<Risque>('risques/', corps); }
  modifierRisque(id: number, corps: Partial<Risque>) { return this.api.patch<Risque>(`risques/${id}/`, corps); }
  supprimerRisque(id: number) { return this.api.delete<void>(`risques/${id}/`); }
  simuler(mois: string, risques?: Partial<Risque>[]) { return this.api.post<Simulation>('risques/simuler/', { mois, risques }); }
  incidents(page = 1) { return this.api.get<Page<Incident>>('incidents/', { page }); }
}
