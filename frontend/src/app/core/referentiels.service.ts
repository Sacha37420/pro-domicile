import { Injectable, inject } from '@angular/core';
import { Api } from './api';
import { Metier, ModelePrestation, Page } from './modeles';

/** Listes communes. Barème km et seuils de TVA s'ajoutent avec leurs lots (10 et 12). */
@Injectable({ providedIn: 'root' })
export class ReferentielsService {
  private api = inject(Api);

  listerMetiers() { return this.api.get<Page<Metier>>('metiers/', { taille: 200 }); }
  creerMetier(m: Partial<Metier>) { return this.api.post<Metier>('metiers/', m); }
  lireMetier(id: number) { return this.api.get<Metier>(`metiers/${id}/`); }
  modifierMetier(id: number, m: Partial<Metier>) { return this.api.patch<Metier>(`metiers/${id}/`, m); }
  supprimerMetier(id: number) { return this.api.delete(`metiers/${id}/`); }

  listerModeles(metier?: number) {
    return this.api.get<Page<ModelePrestation>>('modeles-prestation/', { metier, taille: 200 });
  }
  creerModele(m: Partial<ModelePrestation>) { return this.api.post<ModelePrestation>('modeles-prestation/', m); }
  lireModele(id: number) { return this.api.get<ModelePrestation>(`modeles-prestation/${id}/`); }
  modifierModele(id: number, m: Partial<ModelePrestation>) {
    return this.api.patch<ModelePrestation>(`modeles-prestation/${id}/`, m);
  }
  supprimerModele(id: number) { return this.api.delete(`modeles-prestation/${id}/`); }
}
