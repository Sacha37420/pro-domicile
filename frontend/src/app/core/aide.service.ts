import { Injectable, inject } from '@angular/core';
import { Observable, shareReplay } from 'rxjs';
import { Api } from './api';
import { AccueilAide, ArticleAide, ArticleAideLu, CategorieAide, DiagnosticConnexion, IllustrationAide, Page, TypeConnecteur } from './modeles';

/** Aide : accueil ordonné, articles (recherche, rendu assaini par le serveur), illustrations (storage),
 *  connecteurs. L'adresse de l'API vient de env.js (via Api). */
@Injectable({ providedIn: 'root' })
export class AideService {
  private api = inject(Api);
  private accueil$?: Observable<AccueilAide>;

  accueil() { return this.api.get<AccueilAide>('aide/'); }
  /** Accueil gardé pour la session (table écran → ancre du bouton « ? »). */
  accueilEnCache(): Observable<AccueilAide> {
    return this.accueil$ ??= this.accueil().pipe(shareReplay({ bufferSize: 1, refCount: false }));
  }
  articles(params: { q?: string; categorie?: CategorieAide | ''; page?: number } = {}) {
    return this.api.get<Page<ArticleAide>>('aide/articles/', params);
  }
  article(slug: string) { return this.api.get<ArticleAideLu>(`aide/articles/${slug}/`); }
  creerArticle(a: Partial<ArticleAide>) { return this.api.post<ArticleAide>('aide/articles/', a); }
  modifierArticle(slug: string, a: Partial<ArticleAide>) { return this.api.patch<ArticleAide>(`aide/articles/${slug}/`, a); }
  supprimerArticle(slug: string) { return this.api.delete(`aide/articles/${slug}/`); }
  deposerIllustration(article: string, fichier: File, legende = '', ordre = 0) {
    const corps = new FormData();
    corps.append('article', article);
    corps.append('fichier', fichier);
    corps.append('legende', legende);
    corps.append('ordre', String(ordre));
    return this.api.post<IllustrationAide>('aide/illustrations/', corps);
  }
  supprimerIllustration(id: number) { return this.api.delete(`aide/illustrations/${id}/`); }
  /** Octets d'une illustration (jeton en en-tête, jamais dans l'URL). */
  fichierIllustration(adresse: string) { return this.api.blob(adresse); }

  connecteurs(params: { categorie?: string; statut?: string } = {}) { return this.api.get<TypeConnecteur[]>('connecteurs/', params); }
  creerConnecteur(t: Partial<TypeConnecteur>) { return this.api.post<TypeConnecteur>('connecteurs/', t); }
  modifierConnecteur(id: number, t: Partial<TypeConnecteur>) { return this.api.patch<TypeConnecteur>(`connecteurs/${id}/`, t); }

  diagnosticConnexion(id: number) { return this.api.get<DiagnosticConnexion>(`connexions/${id}/diagnostic/`); }
}
