import { Injectable, inject } from '@angular/core';
import { Observable, tap } from 'rxjs';
import { Api } from './api';
import { AvisEnvoi, EcranCloture, LienPaiement, LigneRdv, NatureLien, Page, RendezVous, ReouvertureRdv, ResultatCloture } from './modeles';

export interface NouvelleLigne { prestation: number; variante?: number | null; quantite?: number; remise?: string; }
export interface CorpsCloture {
  lignes?: (Partial<NouvelleLigne> & { id?: number })[]; paiement?: unknown; sorties_stock?: unknown;
  bons?: unknown; facturer?: boolean;
}

/** Rendez-vous. Lien de paiement, annulation proposée et réservations payées s'ajoutent aux
 *  lots 5 et 14. */
@Injectable({ providedIn: 'root' })
export class RendezVousService {
  private api = inject(Api);

  /** Après création, déplacement, annulation ou suppression : termine l'écriture dans l'agenda quand
   *  l'app fait foi (lot 16, D22). Silencieux : un échec est montré dans « À traiter ». */
  private puisEcrire<T>(appel: Observable<T>): Observable<T> {
    return appel.pipe(tap(() => this.api.post('agenda/ecrire/').subscribe({ error: () => undefined })));
  }

  liensPaiement(id: number) { return this.api.get<LienPaiement[]>(`rdv/${id}/lien-paiement/`); }
  creerLienPaiement(id: number, corps: { nature?: NatureLien; montant?: string; envoyer_email?: boolean }) {
    return this.api.post<LienPaiement & AvisEnvoi>(`rdv/${id}/lien-paiement/`, corps);
  }
  renvoyerLienPaiement(id: number, lien: number) { return this.api.post<LienPaiement>(`rdv/${id}/lien-paiement/`, { renvoyer: lien }); }

  lister(params: { du?: string; au?: string; statut?: string; client?: number; page?: number; taille?: number } = {}) {
    return this.api.get<Page<RendezVous>>('rdv/', params);
  }
  creer(r: Record<string, unknown>) { return this.puisEcrire(this.api.post<RendezVous>('rdv/', r)); }
  lire(id: number) { return this.api.get<RendezVous>(`rdv/${id}/`); }
  modifier(id: number, r: Partial<RendezVous>) { return this.puisEcrire(this.api.patch<RendezVous>(`rdv/${id}/`, r)); }
  supprimer(id: number) { return this.puisEcrire(this.api.delete(`rdv/${id}/`)); }

  ajouterLigne(id: number, l: NouvelleLigne) { return this.api.post<LigneRdv>(`rdv/${id}/lignes/`, l); }
  modifierLigne(id: number, l: { quantite?: number; remise?: string }) {
    return this.api.patch<LigneRdv>(`lignes-rdv/${id}/`, l);
  }
  supprimerLigne(id: number) { return this.api.delete(`lignes-rdv/${id}/`); }

  /** Qualifie un RDV importé ; `toujours` mémorise une règle d'import (titre → prestation). */
  qualifier(id: number, corps: { prestation?: number | null; variante?: number | null; client?: number; adresse?: number; toujours?: boolean } = {}) {
    return this.puisEcrire(this.api.post<RendezVous>(`rdv/${id}/qualifier/`, corps));
  }
  /** Ignore un événement importé ; `toujours` mémorise une règle d'import qui l'ignorera à l'avenir. */
  ignorer(id: number, toujours = false) { return this.api.post<RendezVous>(`rdv/${id}/ignorer/`, { toujours }); }
  confirmer(id: number) { return this.api.post<RendezVous>(`rdv/${id}/confirmer/`); }
  effectuer(id: number) { return this.api.post<RendezVous>(`rdv/${id}/effectuer/`); }
  nonHonore(id: number) { return this.api.post<RendezVous>(`rdv/${id}/non-honore/`); }
  annuler(id: number, corps: Record<string, unknown> = {}) { return this.puisEcrire(this.api.post<RendezVous>(`rdv/${id}/annuler/`, corps)); }

  ecranCloture(id: number) { return this.api.get<EcranCloture>(`rdv/${id}/cloture/`); }
  cloturer(id: number, corps: CorpsCloture) { return this.api.post<ResultatCloture>(`rdv/${id}/cloturer/`, corps); }
  rouvrir(id: number, motif: string) { return this.api.post<ReouvertureRdv>(`rdv/${id}/rouvrir/`, { motif }); }
  reouvertures(id: number) { return this.api.get<ReouvertureRdv[]>(`rdv/${id}/reouvertures/`); }
}
