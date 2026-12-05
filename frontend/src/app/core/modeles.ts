/** Types des réponses de l'API (montants : chaînes décimales, telles que rendues par DRF). */
export type Montant = string;
export type TauxTva = '20' | '10' | '5.5' | '0';

export interface Page<T> { count: number; next: string | null; previous: string | null; results: T[]; }

export interface Metier {
  id: number; nom: string; slug: string; actif: boolean; donnees_sante_possibles: boolean;
  modules_par_defaut: Record<string, boolean>; ordre_affichage: number;
}
export interface ModelePrestation {
  id: number; metier: number; metier_nom?: string; nom: string; duree_minutes: number | null; taux_tva: TauxTva;
  prix_indicatif_min: Montant | null; prix_indicatif_max: Montant | null; [k: string]: unknown;
}
export interface ProfilPro {
  owner_email?: string; raison_sociale: string; siret: string; regime_fiscal: string; exigibilite_tva: string;
  periodicite_declaration: string; adresse_depart: string; cout_horaire_temps: Montant | null;
  modules_actives: Record<string, boolean>; agenda_qui_fait_foi?: string; module_factures_actif: boolean;
  avance_nature_defaut: string; avance_mode_defaut: string; avance_valeur_defaut: Montant | null;
  delai_annulation_heures: number; conditions_reservation: string; delai_relance_avance_heures: number;
  traitement_tva_avance_conservee: string; traitement_tva_bon_expire: string; bon_cadeau_nature_tva_defaut: string;
  prefixe_facture: string; heure_debut_nuit: number; heure_fin_nuit: number; alerte_seuil_franchise_pct: Montant;
  metier_principal: number | null; metiers_secondaires: number[]; etape_assistant?: number;
  donnees_sante_possibles?: boolean; [k: string]: unknown;
}
export interface PartageComptable {
  id: number; owner_email: string; email_comptable: string; invite_le: string; accepte_le: string | null; actif: boolean;
}
export interface Client {
  id: number; nom: string; prenom: string; telephone: string; email: string; notes: string;
  consentement_rgpd: string | null; source: string; archive: boolean; [k: string]: unknown;
}
export interface AdresseClient {
  id: number; client: number; libelle: string; adresse: string; code_postal: string; ville: string;
  zone: string; instructions_acces?: string; par_defaut: boolean; geocodage_message: string; [k: string]: unknown;
}
export interface FicheSante { contre_indications: string; allergies: string; consentement_explicite: boolean; mis_a_jour_le?: string; }
export interface CategoriePrestation { id: number; nom: string; ordre: number; }
export interface Prestation {
  id: number; nom: string; duree_minutes: number; prix_ttc: Montant; taux_tva: TauxTva; active: boolean;
  avance_mode: string; avance_valeur: Montant | null; archivee: boolean; categorie: number | null;
  categorie_nom: string | null; nb_variantes: number; rdv_futurs_suivent?: boolean; [k: string]: unknown;
}
export interface VariantePrestation {
  id: number; prestation: number; libelle: string; duree_minutes: number; prix_ttc: Montant; active: boolean;
  archivee: boolean; rdv_futurs_suivent?: boolean; [k: string]: unknown;
}
export interface HistoriquePrix {
  id: number; variante_libelle: string | null; prix_ttc: Montant; taux_tva: TauxTva; date_effet: string;
  modifie_par: string; rdv_futurs_mis_a_jour: boolean;
}
export interface CanalVente {
  id: number; nom: string; type: string; commission_pourcentage: Montant; commission_fixe: Montant;
  taux_tva_commission: TauxTva; mode_encaissement: string; delai_versement_jours: number; [k: string]: unknown;
}
export interface PrixCanal { id: number; prestation: number; canal: number; prix_ttc: Montant | null; }
export interface TypeConnecteur {
  id: number; slug: string; nom: string; categorie: string; statut: string; guide_slug: string | null; [k: string]: unknown;
}

export type StatutRdv = 'a_qualifier' | 'prevu' | 'confirme' | 'effectue' | 'cloture' | 'annule' | 'non_honore' | 'ignore';
export interface LigneRdv {
  id: number; rendez_vous: number; prestation: number; prestation_nom: string; variante: number | null;
  variante_libelle: string | null; quantite: number; remise: Montant; prix_unitaire_ttc: Montant; taux_tva: TauxTva;
  montant_ttc: Montant; duree_minutes: number;
}
export interface Avertissement { type: string; message: string; rdv?: { id: number; code_reference: string; debut: string }[]; }
export interface RendezVous {
  id: number; code_reference: string; debut: string; fin: string; statut: StatutRdv; source: string;
  avance_demandee: Montant; nature_avance: string; commentaire?: string; client: number; client_nom: string;
  adresse: number | null; adresse_texte: string; canal: number | null; canal_nom: string | null; lignes: LigneRdv[];
  montant_attendu_ttc: Montant; avance_payee: Montant; commission_attendue: Montant; avertissements?: Avertissement[];
}
export interface ReouvertureRdv { id: number; motif: string; rouvert_le: string; rouvert_par: string; }
export interface EcranCloture {
  statut: StatutRdv; cloturable: boolean; lignes: LigneRdv[]; montant_attendu_ttc: Montant; avance_demandee: Montant;
  avance_payee: Montant; reste_a_payer: Montant; sorties_stock: unknown[]; paiements_candidats: unknown[]; bons: unknown[];
}
export interface ResultatCloture { statut: StatutRdv; facture: number | null; reste_a_payer: Montant; }
export interface Accueil {
  date: string; km: Montant; minutes_route: number; attendu: Montant; encaisse: Montant; a_traiter: number;
  tournee: {
    rdv: number; code_reference: string; debut: string; fin: string; statut: StatutRdv;
    client: { id: number; nom: string }; adresse: string; prestations: string[]; montant_attendu_ttc: Montant;
    trajet: { km?: string; minutes?: number } | null;
  }[];
}

export const LIBELLES_STATUT: Record<StatutRdv, string> = {
  a_qualifier: 'À qualifier', prevu: 'Prévu', confirme: 'Confirmé', effectue: 'Effectué', cloture: 'Clôturé',
  annule: 'Annulé', non_honore: 'Non honoré', ignore: 'Ignoré',
};
export const BADGE_STATUT: Record<StatutRdv, string> = {
  a_qualifier: 'badge-yellow', prevu: 'badge-blue', confirme: 'badge-blue', effectue: 'badge-green',
  cloture: 'badge-gray', annule: 'badge-red', non_honore: 'badge-red', ignore: 'badge-gray',
};
export const TAUX_TVA: TauxTva[] = ['20', '10', '5.5', '0'];
