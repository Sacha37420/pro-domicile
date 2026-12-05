import { Injectable, inject } from '@angular/core';
import { Api } from './api';
import { Achat, Article, CoutDeRevient, Fournisseur, LigneAchat, LigneRecette, MouvementStock, Page, SortieStock, StatutAchat, TypeMouvement } from './modeles';

/** Module stock : une méthode typée par route de l'API (adresse lue dans env.js par `Api`). */
@Injectable({ providedIn: 'root' })
export class StockService {
  private api = inject(Api);

  validerAchat(id: number) {
    return this.api.post<{ id: number; statut: StatutAchat; mouvements: { id: number; article: number; quantite: string }[] }>(
      `achats/${id}/valider/`);
  }
  sortiesProposees(rdv: number) { return this.api.get<{ sorties: SortieStock[] }>(`rdv/${rdv}/sorties-stock-proposees/`); }

  fournisseurs(page = 1) { return this.api.get<Page<Fournisseur>>('fournisseurs/', { page }); }
  creerFournisseur(corps: Partial<Fournisseur>) { return this.api.post<Fournisseur>('fournisseurs/', corps); }
  modifierFournisseur(id: number, corps: Partial<Fournisseur>) { return this.api.patch<Fournisseur>(`fournisseurs/${id}/`, corps); }
  supprimerFournisseur(id: number) { return this.api.delete<void>(`fournisseurs/${id}/`); }

  articles(params: { sous_seuil?: boolean; actif?: boolean; page?: number } = {}) { return this.api.get<Page<Article>>('articles/', params); }
  creerArticle(corps: Partial<Article>) { return this.api.post<Article>('articles/', corps); }
  article(id: number) { return this.api.get<Article>(`articles/${id}/`); }
  modifierArticle(id: number, corps: Partial<Article>) { return this.api.patch<Article>(`articles/${id}/`, corps); }
  supprimerArticle(id: number) { return this.api.delete<void>(`articles/${id}/`); }

  achats(params: { statut?: StatutAchat | ''; page?: number } = {}) { return this.api.get<Page<Achat>>('achats/', params); }
  creerAchat(corps: Partial<Achat>) { return this.api.post<Achat>('achats/', corps); }
  achat(id: number) { return this.api.get<Achat>(`achats/${id}/`); }
  modifierAchat(id: number, corps: Partial<Achat>, piece?: File | null) {
    return this.api.patch<Achat>(`achats/${id}/`, piece ? formulaire(corps, piece) : corps);
  }
  supprimerAchat(id: number) { return this.api.delete<void>(`achats/${id}/`); }
  pieceAchat(id: number) { return this.api.blob(`achats/${id}/piece/`); }

  creerLigneAchat(corps: Partial<LigneAchat>) { return this.api.post<LigneAchat>('lignes-achat/', corps); }
  modifierLigneAchat(id: number, corps: Partial<LigneAchat>) { return this.api.patch<LigneAchat>(`lignes-achat/${id}/`, corps); }
  supprimerLigneAchat(id: number) { return this.api.delete<void>(`lignes-achat/${id}/`); }

  mouvements(params: { article?: number | null; type?: TypeMouvement | ''; page?: number } = {}) {
    return this.api.get<Page<MouvementStock>>('mouvements-stock/', params);
  }
  creerMouvement(corps: { article: number; type: 'perte' | 'retour' | 'ajustement_inventaire'; quantite: string; commentaire?: string }) {
    return this.api.post<MouvementStock>('mouvements-stock/', corps);
  }
  inventaire(comptages: { article: number; quantite: string }[]) {
    return this.api.post<{ mouvements: { id: number; article: number; avant: string; compte: string; ecart: string }[] }>(
      'inventaires/', { comptages });
  }

  coutDeRevient(prestation: number, variante?: number | null) {
    return this.api.get<CoutDeRevient>(`prestations/${prestation}/cout-de-revient/`, variante ? { variante } : {});
  }
  recettes(prestation: number) { return this.api.get<Page<LigneRecette>>('recettes/', { prestation }); }
  creerRecette(corps: { prestation: number; article: number; quantite: string; variante?: number | null }) {
    return this.api.post<LigneRecette>('recettes/', corps);
  }
  modifierRecette(id: number, corps: Partial<LigneRecette>) { return this.api.patch<LigneRecette>(`recettes/${id}/`, corps); }
  supprimerRecette(id: number) { return this.api.delete<void>(`recettes/${id}/`); }
}

function formulaire(corps: Record<string, unknown>, piece: File): FormData {
  const f = new FormData();
  for (const [k, v] of Object.entries(corps)) if (v !== undefined && v !== null) f.append(k, String(v));
  f.append('piece', piece, piece.name);
  return f;
}
