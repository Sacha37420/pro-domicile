import { Injectable, inject } from '@angular/core';
import { Api } from './api';
import { AttestationPlateforme, BonCadeau, Page, StatutBon } from './modeles';

/** Bons cadeaux et attestations annuelles de plateforme. */
@Injectable({ providedIn: 'root' })
export class BonsCadeauxService {
  private api = inject(Api);

  lister(params: { statut?: StatutBon | ''; page?: number } = {}) { return this.api.get<Page<BonCadeau>>('bons-cadeaux/', params); }
  creer(corps: Partial<BonCadeau> & { moyen_paiement?: string }) { return this.api.post<BonCadeau>('bons-cadeaux/', corps); }
  lire(id: number) { return this.api.get<BonCadeau>(`bons-cadeaux/${id}/`); }
  modifier(id: number, corps: Partial<BonCadeau>) { return this.api.patch<BonCadeau>(`bons-cadeaux/${id}/`, corps); }
  annuler(id: number) {
    return this.api.post<{ statut: StatutBon; remboursement: number | null; montant_rembourse: string }>(`bons-cadeaux/${id}/annuler/`);
  }
  pdf(id: number) { return this.api.blob(`bons-cadeaux/${id}/pdf/`); }

  attestations(page = 1) { return this.api.get<Page<AttestationPlateforme>>('attestations-plateforme/', { page }); }
  creerAttestation(corps: { canal: number; annee: number; montant_declare: string }, fichier?: File | null) {
    return this.api.post<AttestationPlateforme>('attestations-plateforme/', formulaire(corps, fichier));
  }
  modifierAttestation(id: number, corps: Partial<{ montant_declare: string }>, fichier?: File | null) {
    return this.api.patch<AttestationPlateforme>(`attestations-plateforme/${id}/`, formulaire(corps, fichier));
  }
  documentAttestation(id: number) { return this.api.blob(`attestations-plateforme/${id}/fichier/`); }
}

function formulaire(corps: Record<string, unknown>, fichier?: File | null): unknown {
  if (!fichier) return corps;
  const f = new FormData();
  for (const [k, v] of Object.entries(corps)) if (v !== undefined && v !== null) f.append(k, String(v));
  f.append('fichier', fichier, fichier.name);
  return f;
}
