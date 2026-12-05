import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpHeaders, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { apiUrl } from './env';
import { ContexteService } from './contexte.service';

export type Params = Record<string, string | number | boolean | null | undefined>;

/** Client HTTP commun : l'adresse vient de `env.js` (`apiUrl()`), jamais d'une constante. */
@Injectable({ providedIn: 'root' })
export class Api {
  private http = inject(HttpClient);
  private ctx = inject(ContexteService);

  private options(params?: Params, sansContexte = false) {
    let headers = new HttpHeaders();
    const pro = this.ctx.professionnelLu();
    if (pro && !sansContexte) headers = headers.set('X-Professionnel', pro);
    let p = new HttpParams();
    for (const [k, v] of Object.entries(params ?? {})) {
      if (v !== null && v !== undefined && v !== '') p = p.set(k, String(v));
    }
    return { headers, params: p };
  }

  private url(chemin: string): string {
    return `${apiUrl()}/api/${chemin}`;
  }

  /** `sansContexte` : appel en son nom propre, même quand un comptable lit un professionnel. */
  get<T>(chemin: string, params?: Params, sansContexte = false): Observable<T> {
    return this.http.get<T>(this.url(chemin), this.options(params, sansContexte));
  }
  /** Fichier (PDF…) servi par l'API : le jeton part en en-tête par l'intercepteur, jamais dans l'URL. */
  blob(chemin: string): Observable<Blob> {
    return this.http.get(this.url(chemin), { ...this.options(), responseType: 'blob' });
  }
  post<T>(chemin: string, corps: unknown = {}): Observable<T> {
    return this.http.post<T>(this.url(chemin), corps, this.options());
  }
  patch<T>(chemin: string, corps: unknown): Observable<T> {
    return this.http.patch<T>(this.url(chemin), corps, this.options());
  }
  put<T>(chemin: string, corps: unknown): Observable<T> {
    return this.http.put<T>(this.url(chemin), corps, this.options());
  }
  delete<T = void>(chemin: string): Observable<T> {
    return this.http.delete<T>(this.url(chemin), this.options());
  }
}
