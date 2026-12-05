import { Injectable, inject } from '@angular/core';
import { Api } from './api';
import { ApercuImport, ImportFichier, ObjetImport, Page, RapportImport } from './modeles';

/** Imports (rien n'est écrit avant « appliquer ») et exports au même format. */
@Injectable({ providedIn: 'root' })
export class ImportsService {
  private api = inject(Api);

  lister(params: { objet?: ObjetImport; page?: number } = {}) { return this.api.get<Page<ImportFichier>>('imports/', params); }
  /** Dépôt : fichier (multipart), texte collé ou source sans fichier. */
  deposer(objet: ObjetImport, source: string, fichier?: File | null, contenu_colle?: string) {
    if (fichier) {
      const corps = new FormData();
      corps.append('objet', objet);
      corps.append('source', source);
      corps.append('fichier', fichier, fichier.name);
      return this.api.post<ImportFichier>('imports/', corps);
    }
    return this.api.post<ImportFichier>('imports/', { objet, source, contenu_colle: contenu_colle ?? '' });
  }
  lire(id: number) { return this.api.get<ImportFichier>(`imports/${id}/`); }
  analyser(id: number) { return this.api.post<{ job: string; statut: string }>(`imports/${id}/analyser/`); }
  correspondance(id: number, correspondance: Record<string, string>, memoriser = true) {
    return this.api.put<{ job: string; statut: string }>(`imports/${id}/correspondance/`, { correspondance, memoriser });
  }
  apercu(id: number, page = 1) { return this.api.get<ApercuImport>(`imports/${id}/apercu/`, { page }); }
  appliquer(id: number, decisions: Record<string, string>) {
    return this.api.post<{ rapport: RapportImport }>(`imports/${id}/appliquer/`, { decisions });
  }
  annuler(id: number) { return this.api.post<ImportFichier>(`imports/${id}/annuler/`); }
  supprimer(id: number) { return this.api.delete(`imports/${id}/`); }
  gabarit(objet: ObjetImport) { return this.api.blob(`imports/gabarit/${objet}/`); }
  exporter(objet: ObjetImport) { return this.api.blob(`exports/${objet}/`); }
}

/** Propose le téléchargement d'un fichier reçu de l'API (jeton en en-tête, jamais dans l'URL). */
export function telecharger(b: Blob, nom: string): void {
  const url = URL.createObjectURL(b);
  const a = document.createElement('a');
  a.href = url;
  a.download = nom;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
