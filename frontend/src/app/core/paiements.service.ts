import { Injectable, inject } from '@angular/core';
import { Api } from './api';
import {
  DiagnosticSources,
  Affectation, AvisEnvoi, Annulation, AnnulationProposee, ElementATraiter, Facture, Page, Paiement, Rapprochement, Reservation,
  VerificationChaine,
} from './modeles';

export interface PaiementManuel {
  moyen: string; nature?: string; montant_brut: string; date_encaissement: string; libelle?: string;
  payeur_nom?: string; payeur_email?: string; rendez_vous?: number | null; corrige?: number | null;
}
export interface PartRepartition { rendez_vous: number; montant_affecte: string; frais_affectes?: string; }

/** Paiements (journal immuable), affectations, rapprochement, annulations, réservations, À traiter. */
@Injectable({ providedIn: 'root' })
export class PaiementsService {
  private api = inject(Api);

  lister(params: { source?: string; nature?: string; statut?: string; non_affectes?: boolean; du?: string; au?: string; page?: number } = {}) {
    return this.api.get<Page<Paiement>>('paiements/', params);
  }
  lire(id: number) { return this.api.get<Paiement>(`paiements/${id}/`); }
  saisir(p: PaiementManuel) { return this.api.post<Paiement>('paiements/manuel/', p); }
  verifierChaine() { return this.api.get<VerificationChaine>('paiements/verifier-chaine/'); }

  suggestions(page = 1) { return this.api.get<Page<Affectation>>('affectations/a-traiter/', { page }); }
  valider(id: number) { return this.api.post<{ id: number; validee: boolean }>(`affectations/${id}/valider/`); }
  rejeter(id: number) { return this.api.post<{ id: number; rejetee_le: string }>(`affectations/${id}/rejeter/`); }
  affecter(paiement: number, rendez_vous: number, montant_affecte?: string) {
    return this.api.post<Affectation>('affectations/', { paiement, rendez_vous, montant_affecte: montant_affecte || undefined });
  }
  repartir(paiement: number, repartition: PartRepartition[]) {
    return this.api.post<Affectation[]>('affectations/', { paiement, repartition });
  }
  supprimerAffectation(id: number) { return this.api.delete(`affectations/${id}/`); }
  diagnosticSources(du?: string, au?: string) {
    return this.api.get<DiagnosticSources>('diagnostic-sources/', { ...(du ? { du } : {}), ...(au ? { au } : {}) });
  }
  rapprochement(page = 1) { return this.api.get<Rapprochement>('rapprochement/', { page }); }

  aTraiter(type?: string) { return this.api.get<{ total: number; elements: ElementATraiter[] }>('a-traiter/', { type }); }
  reservations(etat?: string, page = 1) {
    return this.api.get<{ count: number; results: Reservation[] }>('reservations-payees/', { etat, page });
  }
  annulationProposee(rdv: number, initiative: 'client' | 'pro') {
    return this.api.get<AnnulationProposee>(`rdv/${rdv}/annulation-proposee/`, { initiative });
  }
  decider(a: { rendez_vous: number; initiative: string; issue_avance: string; nouveau_rdv?: number | null; motif?: string }) {
    return this.api.post<Annulation>('annulations/', a);
  }
}

/** Factures et avoirs (module désactivable). */
@Injectable({ providedIn: 'root' })
export class FacturesService {
  private api = inject(Api);

  lister(params: { statut?: string; type?: string; page?: number } = {}) { return this.api.get<Page<Facture>>('factures/', params); }
  lire(id: number) { return this.api.get<Facture>(`factures/${id}/`); }
  creer(f: { client: number; rendez_vous?: number | null; date: string }) { return this.api.post<Facture>('factures/', f); }
  modifier(id: number, f: Partial<Facture>) { return this.api.patch<Facture>(`factures/${id}/`, f); }
  supprimer(id: number) { return this.api.delete(`factures/${id}/`); }
  emettre(id: number, envoyer_email = false) {
    return this.api.post<{ numero: string; statut: string; pdf: string | null } & AvisEnvoi>(`factures/${id}/emettre/`, { envoyer_email });
  }
  avoir(id: number) { return this.api.post<{ avoir: number }>(`factures/${id}/avoir/`); }
  pdf(id: number) { return this.api.blob(`factures/${id}/pdf/`); }
}
