import { Injectable, inject } from '@angular/core';
import { Api } from './api';
import { AxeRentabilite, ChargeFixe, Explication, Page, Rentabilite, SimulationPrix } from './modeles';

/** Charges fixes, rentabilité, simulateur et explications : une méthode typée par route. */
@Injectable({ providedIn: 'root' })
export class RentabiliteService {
  private api = inject(Api);

  charges(page = 1) { return this.api.get<Page<ChargeFixe>>('charges-fixes/', { page }); }
  creerCharge(corps: Partial<ChargeFixe>) { return this.api.post<ChargeFixe>('charges-fixes/', corps); }
  modifierCharge(id: number, corps: Partial<ChargeFixe>) { return this.api.patch<ChargeFixe>(`charges-fixes/${id}/`, corps); }
  supprimerCharge(id: number) { return this.api.delete<void>(`charges-fixes/${id}/`); }

  rentabilite(axe: AxeRentabilite, du?: string, au?: string) {
    return this.api.get<Rentabilite>('rentabilite/', { axe, ...(du ? { du } : {}), ...(au ? { au } : {}) });
  }
  simulerPrix(corps: { prestation: number; nouveau_prix: string; du?: string; au?: string }) {
    return this.api.post<SimulationPrix>('rentabilite/simulation-prix/', corps);
  }
  expliquer(calcul: string, id: number | string) { return this.api.get<Explication>(`explications/${calcul}/${id}/`); }
}
