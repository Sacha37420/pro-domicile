import { Injectable, inject } from '@angular/core';
import { Api } from './api';
import {
  CanalVente, CategoriePrestation, HistoriquePrix, Page, Prestation, PrixCanal, VariantePrestation,
} from './modeles';

/** Prestations, variantes, catégories, canaux, prix par canal. Recettes et coût de revient
 *  s'ajoutent avec le stock (lot 9) et la rentabilité (lot 13). */
@Injectable({ providedIn: 'root' })
export class PrestationsService {
  private api = inject(Api);

  lister(params: { active?: boolean; archivee?: boolean } = {}) {
    return this.api.get<Page<Prestation>>('prestations/', { ...params, taille: 200 });
  }
  creer(p: Partial<Prestation>) { return this.api.post<Prestation>('prestations/', p); }
  lire(id: number) { return this.api.get<Prestation>(`prestations/${id}/`); }
  modifier(id: number, p: Partial<Prestation>) { return this.api.patch<Prestation>(`prestations/${id}/`, p); }
  supprimer(id: number) { return this.api.delete(`prestations/${id}/`); }
  depuisModeles(modeles: number[]) {
    return this.api.post<{ creees: Prestation[]; ignores: unknown[] }>('prestations/depuis-modeles/', { modeles });
  }
  dupliquer(id: number) { return this.api.post<{ prestation: number }>(`prestations/${id}/dupliquer/`); }
  archiver(id: number, archivee = true) { return this.api.post<Prestation>(`prestations/${id}/archiver/`, { archivee }); }
  historiquePrix(id: number) { return this.api.get<Page<HistoriquePrix>>(`prestations/${id}/historique-prix/`); }

  variantes(id: number) { return this.api.get<VariantePrestation[]>(`prestations/${id}/variantes/`); }
  ajouterVariante(id: number, v: Partial<VariantePrestation>) {
    return this.api.post<VariantePrestation>(`prestations/${id}/variantes/`, v);
  }
  modifierVariante(id: number, v: Partial<VariantePrestation>) {
    return this.api.patch<VariantePrestation>(`variantes/${id}/`, v);
  }
  supprimerVariante(id: number) { return this.api.delete(`variantes/${id}/`); }

  listerPrixCanal(prestation: number) { return this.api.get<Page<PrixCanal>>('prix-canal/', { prestation }); }
  creerPrixCanal(p: Partial<PrixCanal>) { return this.api.post<PrixCanal>('prix-canal/', p); }
  modifierPrixCanal(id: number, p: Partial<PrixCanal>) { return this.api.patch<PrixCanal>(`prix-canal/${id}/`, p); }
  supprimerPrixCanal(id: number) { return this.api.delete(`prix-canal/${id}/`); }

  listerCanaux() { return this.api.get<Page<CanalVente>>('canaux/', { taille: 200 }); }
  creerCanal(c: Partial<CanalVente>) { return this.api.post<CanalVente>('canaux/', c); }
  modifierCanal(id: number, c: Partial<CanalVente>) { return this.api.patch<CanalVente>(`canaux/${id}/`, c); }
  supprimerCanal(id: number) { return this.api.delete(`canaux/${id}/`); }

  listerCategories() { return this.api.get<Page<CategoriePrestation>>('categories-prestation/', { taille: 200 }); }
  creerCategorie(c: Partial<CategoriePrestation>) { return this.api.post<CategoriePrestation>('categories-prestation/', c); }
  modifierCategorie(id: number, c: Partial<CategoriePrestation>) {
    return this.api.patch<CategoriePrestation>(`categories-prestation/${id}/`, c);
  }
  supprimerCategorie(id: number) { return this.api.delete(`categories-prestation/${id}/`); }
}
