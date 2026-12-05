import { Injectable, inject } from '@angular/core';
import { Api } from './api';
import { CalculTVA, Page, PeriodeTVA, SeuilTVA, SuiviSeuil } from './modeles';

/** TVA : une méthode typée par route (adresse lue dans env.js par `Api`). */
@Injectable({ providedIn: 'root' })
export class TvaService {
  private api = inject(Api);

  periodes(page = 1) { return this.api.get<Page<PeriodeTVA>>('periodes-tva/', { page }); }
  periode(id: number) { return this.api.get<PeriodeTVA>(`periodes-tva/${id}/`); }
  creerPeriode(corps: { debut: string; fin: string }) { return this.api.post<PeriodeTVA>('periodes-tva/', corps); }
  calculer(id: number) { return this.api.post<CalculTVA>(`periodes-tva/${id}/calculer/`, {}); }
  declarer(id: number) { return this.api.post<PeriodeTVA>(`periodes-tva/${id}/declarer/`, {}); }
  payer(id: number, payee_le: string) { return this.api.post<PeriodeTVA>(`periodes-tva/${id}/payer/`, { payee_le }); }
  seuilFranchise(annee?: number) { return this.api.get<SuiviSeuil>('tva/seuil-franchise/', annee ? { annee } : {}); }

  seuils(params: { annee?: number | null; page?: number } = {}) { return this.api.get<Page<SeuilTVA>>('seuils-tva/', params); }
  creerSeuil(corps: Partial<SeuilTVA>) { return this.api.post<SeuilTVA>('seuils-tva/', corps); }
  modifierSeuil(id: number, corps: Partial<SeuilTVA>) { return this.api.patch<SeuilTVA>(`seuils-tva/${id}/`, corps); }
  supprimerSeuil(id: number) { return this.api.delete<void>(`seuils-tva/${id}/`); }
}
