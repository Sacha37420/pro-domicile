import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { Api } from '../core/api';
import {
  EtatGithub, Media, PageContenu, ReponseIA, RequeteAssistant, ResultatBrouillon, ResultatPublication, Site, SiteDetail,
} from './modeles';

/**
 * API des sites (contrat « pro-domicile-pages » I1, I3). Le jeton part en en-tête par
 * l'intercepteur (API de l'app, dans `tokenBases()`), jamais dans une URL ; les octets d'un média
 * se lisent par `fetch` authentifié (`contenuMedia`), puis s'affichent par une URL `blob:`.
 */
@Injectable({ providedIn: 'root' })
export class SitesService {
  private api = inject(Api);

  lister(): Observable<Site[]> { return this.api.get<Site[]>('sites/', undefined, true); }
  creer(nom: string, depot: string): Observable<Site> { return this.api.post<Site>('sites/', { nom, depot }); }
  lire(id: string): Observable<SiteDetail> { return this.api.get<SiteDetail>(`sites/${id}/`, undefined, true); }
  renommer(id: string, nom: string): Observable<Site> { return this.api.patch<Site>(`sites/${id}/`, { nom }); }
  supprimer(id: string): Observable<void> { return this.api.delete(`sites/${id}/`); }

  enregistrer(id: string, baseVersion: number, projet: unknown, pages: PageContenu[]): Observable<ResultatBrouillon> {
    return this.api.put<ResultatBrouillon>(`sites/${id}/brouillon/`, { base_version: baseVersion, projet, pages });
  }

  medias(id: string): Observable<Media[]> { return this.api.get<Media[]>(`sites/${id}/medias/`, undefined, true); }
  envoyerMedia(id: string, fichier: File): Observable<Media> {
    const f = new FormData();
    f.append('fichier', fichier, fichier.name);
    return this.api.post<Media>(`sites/${id}/medias/`, f);
  }
  contenuMedia(id: string, mid: string): Observable<Blob> { return this.api.blob(`sites/${id}/medias/${mid}/contenu/`); }
  supprimerMedia(id: string, mid: string): Observable<void> { return this.api.delete(`sites/${id}/medias/${mid}/`); }

  etatGithub(): Observable<EtatGithub> { return this.api.get<EtatGithub>('github/etat/', undefined, true); }
  publier(id: string): Observable<ResultatPublication> { return this.api.post<ResultatPublication>(`sites/${id}/publier/`, {}); }

  assistant(id: string, requete: RequeteAssistant): Observable<ReponseIA> {
    return this.api.post<ReponseIA>(`sites/${id}/assistant/`, requete);
  }
}
