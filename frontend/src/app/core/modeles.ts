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
  nature_activite_tva?: string;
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
  id: number; code_reference: string; debut: string; fin: string; statut: StatutRdv; source: string; titre_externe?: string;
  avance_demandee: Montant; nature_avance: string; commentaire?: string; client: number; client_nom: string;
  adresse: number | null; adresse_texte: string; canal: number | null; canal_nom: string | null; lignes: LigneRdv[];
  montant_attendu_ttc: Montant; avance_payee: Montant; commission_attendue: Montant; avertissements?: Avertissement[];
  annulation?: { id: number; initiative: string; issue_avance: string; montant_concerne: Montant; nouveau_rdv: number | null } | null;
}
export interface ReouvertureRdv { id: number; motif: string; rouvert_le: string; rouvert_par: string; }
export interface EcranCloture {
  statut: StatutRdv; code_reference: string; cloturable: boolean; lignes: LigneRdv[]; montant_attendu_ttc: Montant; avance_demandee: Montant;
  avance_payee: Montant; reste_a_payer: Montant; sorties_stock: unknown[]; paiements_candidats: unknown[]; bons: unknown[];
}
export interface ResultatCloture { statut: StatutRdv; facture: number | null; reste_a_payer: Montant; }
export interface Accueil {
  date: string; km: Montant; minutes_route: number; attendu: Montant; encaisse: Montant; a_traiter: number;
  cout_deplacements?: Montant; cout_risque?: Montant;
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

// ── Lot 5 : paiements, affectations, annulations, factures, À traiter ──
export interface Affectation {
  id: number; paiement: number; rendez_vous: number; montant_affecte: Montant; frais_affectes: Montant; methode: string;
  raison: string; score: string | null; validee: boolean; validee_le: string | null; rejetee_le: string | null;
  rdv_code: string; rdv_debut: string; rdv_client: string; paiement_montant: Montant; paiement_date: string;
  paiement_payeur: string;
}
export interface Paiement {
  id: number; source: string; identifiant_externe: string; nature: string; statut: string; montant_brut: Montant;
  frais_prestataire: Montant; net: Montant; devise: string; date_encaissement: string; libelle: string;
  payeur_nom: string; payeur_email: string; moyen: string; empreinte_chainage: string; canal: number | null;
  corrige: number | null; affectations: Affectation[]; montant_affecte: Montant; reste_a_affecter: Montant;
}
export interface CandidatRapprochement {
  rendez_vous: number; code_reference: string; debut: string; statut: StatutRdv; client: string; score: string;
  raisons: string[]; montant_attendu_ttc: Montant; avance_demandee: Montant;
}
export interface Rapprochement { count: number; paiements: Paiement[]; candidats: Record<string, CandidatRapprochement[]>; }
export interface VerificationChaine { intacte: boolean; rupture_apres: number | null; paiement_en_cause?: number; }
export interface ElementATraiter {
  type: string; gravite: 'urgent' | 'attention' | 'info'; texte: string; lien: string; aide?: string;
  action?: { type: 'renvoyer_lien_paiement'; rdv: number; email_client: boolean; lien_id: number | null; dernier_envoi: string | null };
}
export type NatureLien = 'arrhes' | 'acompte' | 'solde';
export interface LienPaiement { id: number; url: string; nature: NatureLien; montant: Montant; envoye_le: string | null; cree_le: string; }
/** Réponses qui disent pourquoi un email n'est pas parti (`message` vide : rien à signaler). */
export interface AvisEnvoi { message: string; manage_url?: string; manage_label?: string; }
export interface Annulation {
  id: number; rendez_vous: number; rdv_code: string; date: string; initiative: string; issue_avance: string;
  montant_concerne: Montant; motif: string; nouveau_rdv: number | null;
}
export interface AnnulationProposee {
  issue_proposee: string; montant: Montant; dans_delai_sans_frais: boolean; nature_avance: string; delai_heures: number;
}
export interface Reservation {
  rdv: number; code_reference: string; debut: string; client: string; avance_demandee: Montant; avance_payee: Montant;
  nature_avance: string; etat: string; annulation: { id: number; issue_avance: string; montant_concerne: Montant } | null;
}
export interface Facture {
  id: number; numero: string | null; type: 'facture' | 'avoir'; date: string;
  totaux_par_taux: Record<string, { ht: Montant; tva: Montant; ttc: Montant }>; total_ttc: Montant;
  mentions: Record<string, unknown>; pdf: string; statut: 'brouillon' | 'emise' | 'envoyee' | 'payee'; client: number;
  client_nom: string; rendez_vous: number | null; rdv_code: string | null; facture_origine: number | null;
}
export interface SyntheseClient {
  ca: Montant; marge: Montant; impayes: Montant; detail_marge: string;
  rdv: { total: number; par_statut: Record<string, number>;
    derniers: { id: number; debut: string; statut: StatutRdv; code_reference: string; montant_attendu_ttc: Montant }[] };
}
export const MOYENS_MANUELS: { valeur: string; libelle: string }[] = [
  { valeur: 'especes', libelle: 'Espèces' }, { valeur: 'cheque', libelle: 'Chèque' },
  { valeur: 'virement', libelle: 'Virement' }, { valeur: 'lydia', libelle: 'Lydia / Sumeria' },
  { valeur: 'paypal', libelle: 'PayPal' }, { valeur: 'autre', libelle: 'Autre' },
];
export const LIBELLES_MOYEN: Record<string, string> = {
  carte_en_ligne: 'Carte en ligne', terminal: 'Terminal', especes: 'Espèces', cheque: 'Chèque', virement: 'Virement',
  lydia: 'Lydia / Sumeria', paypal: 'PayPal', autre: 'Autre',
};
export const LIBELLES_NATURE: Record<string, string> = {
  arrhes: 'Arrhes', acompte: 'Acompte', solde: 'Solde', vente_bon_cadeau: 'Vente de bon cadeau',
  utilisation_bon_cadeau: 'Utilisation de bon cadeau', versement_plateforme: 'Versement de plateforme',
  remboursement: 'Remboursement', pourboire: 'Pourboire', autre: 'Autre',
};
export const LIBELLES_ISSUE: Record<string, string> = {
  remboursee: 'Remboursée', conservee: 'Conservée', reportee: 'Reportée', restituee_au_double: 'Restituée au double',
};
export const LIBELLES_ETAT_AVANCE: Record<string, string> = {
  a_recevoir: 'À recevoir', recues: 'Reçues', conservees: 'Conservées', remboursees: 'Remboursées',
  reportees: 'Reportées', restituees_au_double: 'Restituées au double',
};
export const LIBELLES_STATUT_FACTURE: Record<string, string> = {
  brouillon: 'Brouillon', emise: 'Émise', envoyee: 'Envoyée', payee: 'Payée',
};
export const BADGE_GRAVITE: Record<string, string> = { urgent: 'badge-red', attention: 'badge-yellow', info: 'badge-blue' };

// ── Lot 6 : imports et exports ──
export type ObjetImport = 'prestations' | 'clients' | 'articles';
export interface ImportFichier {
  id: number; objet: ObjetImport; source: string; fichier: string; contenu_colle: string;
  correspondance: Record<string, string>; statut: 'depose' | 'analyse' | 'a_valider' | 'applique' | 'annule';
  rapport: RapportImport | Record<string, never>; cree_le: string; applique_le: string | null; annule_le: string | null;
  resume: ResumeImport | Record<string, never>; erreur: string;
}
export interface ResumeImport { total: number; creer: number; doublons: number; erreurs: number; }
export interface LigneApercu {
  ligne: number; valeurs: Record<string, string>; erreurs: string[]; action: 'creer' | 'ignorer' | 'erreur';
  doublon: { id: number; nom: string } | null;
}
export interface ApercuImport {
  statut: string; entetes?: string[]; correspondance?: Record<string, string>; origine_correspondance?: string;
  colonnes_attendues?: { champ: string; entete: string; requis: boolean }[]; colonnes_manquantes?: string[];
  erreur?: string; lignes: LigneApercu[]; resume: ResumeImport | Record<string, never>; page: number; count: number;
}
export interface RapportImport {
  crees: Record<string, number[]>; mis_a_jour: { modele: string; id: number; avant: Record<string, unknown> }[];
  ignores: number[]; erreurs: { ligne: number; erreurs: string[] }[];
  resume: { crees: number; mis_a_jour: number; ignores: number; erreurs: number };
}
export const LIBELLES_SOURCE: Record<string, string> = {
  csv: 'Fichier CSV', excel: 'Fichier Excel (.xlsx)', copier_coller: 'Copier-coller', modeles_metier: 'Modèles de mon métier',
  historique_agenda: 'Historique de mon agenda', export_plateforme: 'Export Planity / Treatwell / Wecasa',
  vcard: 'Contacts (vCard)', export_pro_domicile: 'Export Pro Domicile',
};
export const LIBELLES_OBJET: Record<ObjetImport, string> = { prestations: 'Prestations', clients: 'Clients', articles: 'Articles' };
export const LIBELLES_STATUT_IMPORT: Record<string, string> = {
  depose: 'Déposé', analyse: 'En analyse', a_valider: 'À valider', applique: 'Appliqué', annule: 'Annulé',
};

// ── Connexions et agenda (lot 7) ─────────────────────────────────────────────
export type EtatConnexion = 'non_connectee' | 'connectee' | 'erreur' | 'a_reconnecter';
export interface ChampConfiguration { cle: string; libelle: string; type: 'secret' | 'agendas' | 'agenda' | string; }
/** Une connexion : les secrets ne sont jamais relus, seul « renseigné » est rendu. */
export interface Connexion {
  id: number; type: number; type_slug: string; type_nom: string; categorie: string; etat: EtatConnexion;
  derniere_synchro: string | null; historique_importe_le: string | null; dernier_message_erreur: string;
  agendas_selectionnes: string[]; agenda_ecriture: string; liens_stripe_declares: Record<string, unknown>;
  secrets_renseignes: Record<'cle_api' | 'secret_webhook' | 'url_ical', boolean>; adresse_webhook?: string | null;
}
export interface ResultatTest { etat: EtatConnexion; message: string; connect_url?: string; }
export interface AgendaGoogle { id: string; nom: string; principal: boolean; }
export interface ExecutionSynchro {
  id: number; connexion: number; type: string; debut: string; fin: string | null; status: 'en_cours' | 'reussie' | 'echouee';
  progress: number; nombre_importes: number; message: string;
}
export interface ResultatSynchro {
  job: string;
  resultats: { connexion: number; etat: EtatConnexion; message: string; job?: string; execution?: number; connect_url?: string }[];
}
export interface RegleImport {
  id: number; agenda_source: string; motif_titre: string; action: 'ignorer' | 'qualifier_avec_prestation'; active: boolean;
  prestation_defaut: number | null; prestation_nom: string | null;
}
export interface VersionAgenda { debut?: string | null; fin?: string | null; statut?: string; client?: string; adresse?: string; titre?: string; lieu?: string; annule?: boolean; }
export interface ConflitAgenda {
  id: number; rendez_vous: number; client_nom: string; detecte_le: string; version_app: VersionAgenda;
  version_agenda: VersionAgenda; choix: '' | 'garder_app' | 'garder_agenda'; resolu_le: string | null;
}
export const LIBELLES_ETAT_CONNEXION: Record<EtatConnexion, string> = {
  non_connectee: 'Non connectée', connectee: 'Connectée', erreur: 'En erreur', a_reconnecter: 'À reconnecter',
};
export const BADGE_ETAT_CONNEXION: Record<EtatConnexion, string> = {
  non_connectee: 'badge-gray', connectee: 'badge-green', erreur: 'badge-red', a_reconnecter: 'badge-yellow',
};

// ── Bons cadeaux et plateformes (lot 8) ──────────────────────────────────────
export type StatutBon = 'actif' | 'partiellement_utilise' | 'utilise' | 'expire' | 'annule';
export interface BonCadeau {
  id: number; code: string; acheteur_nom: string; acheteur_email: string; beneficiaire_nom: string; beneficiaire_email: string;
  type: 'montant' | 'prestation'; montant_initial: Montant; vendu_le: string; valable_jusqu_au: string;
  nature_tva: 'usage_unique' | 'usages_multiples'; statut: StatutBon; pdf: string; origine: 'stripe' | 'zen_agenda' | 'saisi';
  prestation_offerte: number | null; prestation_nom: string | null; paiement_vente: number | null; solde: Montant;
  avertissement?: string;
}
export interface AttestationPlateforme {
  id: number; annee: number; canal: number; canal_nom: string; montant_declare: Montant; document: string;
  total_app: Montant; ecart: Montant;
}
export const LIBELLES_STATUT_BON: Record<StatutBon, string> = {
  actif: 'Actif', partiellement_utilise: 'Partiellement utilisé', utilise: 'Utilisé', expire: 'Expiré', annule: 'Annulé',
};
export const BADGE_STATUT_BON: Record<StatutBon, string> = {
  actif: 'badge-green', partiellement_utilise: 'badge-blue', utilise: 'badge-gray', expire: 'badge-yellow', annule: 'badge-red',
};

// ── Lot 9 : stock ──
export type UniteUsage = 'ml' | 'g' | 'piece' | 'cm' | 'dose';
export const UNITES_USAGE: { valeur: UniteUsage; libelle: string }[] = [
  { valeur: 'ml', libelle: 'ml' }, { valeur: 'g', libelle: 'g' }, { valeur: 'piece', libelle: 'pièce' },
  { valeur: 'cm', libelle: 'cm' }, { valeur: 'dose', libelle: 'dose' },
];
export interface Fournisseur { id: number; nom: string; email: string; site: string; pays: string; }
export interface Article {
  id: number; nom: string; reference: string; unite_usage: UniteUsage; unite_achat: string; facteur_conversion: string;
  seuil_alerte: string | null; taux_tva_achat: TauxTva; actif: boolean; import_origine: number | null;
  quantite_en_stock: string; cump_ht: string; sous_seuil: boolean;
}
export interface LigneAchat {
  id: number; achat: number; article: number; article_nom: string; unite_achat: string; quantite_achat: string;
  prix_unitaire_ht: string; taux_tva: TauxTva; tva_recuperable_pct: string; montant_ht: string;
}
export type StatutAchat = 'brouillon' | 'valide';
export interface Achat {
  id: number; date: string; numero_facture_fournisseur: string; fournisseur: number | null; fournisseur_nom: string | null;
  total_ht: Montant; total_tva: Montant; total_ttc: Montant; piece: string; a_une_piece: boolean; paye_le: string | null;
  statut: StatutAchat; lignes: LigneAchat[];
}
export type TypeMouvement = 'entree_achat' | 'sortie_rdv' | 'ajustement_inventaire' | 'perte' | 'retour';
export const LIBELLES_TYPE_MOUVEMENT: Record<TypeMouvement, string> = {
  entree_achat: 'Entrée (achat)', sortie_rdv: 'Sortie (rendez-vous)', ajustement_inventaire: 'Ajustement d’inventaire',
  perte: 'Perte', retour: 'Retour',
};
export interface MouvementStock {
  id: number; type: TypeMouvement; quantite: string; cout_unitaire_ht: string; date: string; commentaire: string;
  article: number; article_nom: string; unite_usage: UniteUsage; achat: number | null; rendez_vous: number | null;
}
export interface LigneRecette {
  id: number; prestation: number; variante: number | null; variante_libelle: string | null; article: number;
  article_nom: string; unite_usage: UniteUsage; quantite: string;
}
export interface SortieStock { article: number; article_nom: string; unite_usage: UniteUsage; quantite: string; }
export interface CoutDeRevient {
  total: Montant;
  detail: {
    regime: 'franchise_tva' | 'reel'; module_stock_actif: boolean; cout_matieres: Montant;
    matieres: { article: number; nom: string; quantite: string; unite_usage: UniteUsage; cump_ht: string; cout_ht: Montant;
                tva_non_recuperable: Montant; cout: Montant; variante: number | null }[];
    temps: { minutes: number; cout: Montant | null };
  };
}

// ── Lot 10 : déplacements ──
export type Energie = 'essence' | 'gazole' | 'electrique' | 'hybride' | 'gpl';
export type GenreVehicule = 'voiture_particuliere' | 'utilitaire' | 'deux_roues';
export type MethodeCout = 'bareme_fiscal' | 'cout_reel';
export const LIBELLES_ENERGIE: Record<Energie, string> = {
  essence: 'Essence', gazole: 'Gazole', electrique: 'Électrique', hybride: 'Hybride', gpl: 'GPL',
};
export const LIBELLES_GENRE_VEHICULE: Record<GenreVehicule, string> = {
  voiture_particuliere: 'Voiture particulière', utilitaire: 'Utilitaire', deux_roues: 'Deux-roues',
};
export interface Vehicule {
  id: number; nom: string; energie: Energie; genre: GenreVehicule; puissance_fiscale: number; methode_cout: MethodeCout;
  consommation_100km: string | null; prix_energie: string | null; entretien_par_km: string | null; pneus_par_km: string | null;
  assurance_annuelle: string | null; amortissement_annuel: string | null; km_annuels_estimes: number;
  part_usage_pro_pct: string; tva_recuperable_energie_pct: string; par_defaut: boolean;
}
export type GenreBareme = 'voiture' | 'deux_roues_moto' | 'cyclomoteur';
export const LIBELLES_GENRE_BAREME: Record<GenreBareme, string> = {
  voiture: 'Voiture', deux_roues_moto: 'Motocyclette', cyclomoteur: 'Cyclomoteur',
};
export interface BaremeKm {
  id: number; annee: number; genre: GenreBareme; puissance_min: number; puissance_max: number | null; km_min: number;
  km_max: number | null; coefficient_a: string; constante_b: string; majoration_electrique_pct: string; source: string;
  publie_le: string | null;
}
export interface Trajet {
  id: number; date: string; depart_le: string; km: string; duree_minutes: number; methode: 'itineraire_api' | 'saisie';
  de_nuit: boolean; lendemain_de_soiree: boolean; cout_certain: Montant; cout_risque_attendu: Montant;
  rdv_arrivee: number | null; client_nom: string | null; retour: boolean; vehicule: number | null; vehicule_nom: string | null;
}

// ── Lot 11 : risques ──
export type CategorieRisque = 'stationnement' | 'vitesse' | 'fourriere' | 'sinistre' | 'comportement' | 'autre';
export type UniteExposition = 'par_trajet' | 'par_100_km' | 'par_1000_km' | 'par_rdv_en_zone_urbaine' | 'par_trajet_de_nuit'
  | 'par_trajet_lendemain_de_soiree';
export const LIBELLES_CATEGORIE_RISQUE: Record<CategorieRisque, string> = {
  stationnement: 'Stationnement', vitesse: 'Vitesse', fourriere: 'Fourrière', sinistre: 'Sinistre',
  comportement: 'Comportement', autre: 'Autre',
};
export const LIBELLES_UNITE_EXPOSITION: Record<UniteExposition, string> = {
  par_trajet: 'Par trajet', par_100_km: 'Par 100 km', par_1000_km: 'Par 1 000 km',
  par_rdv_en_zone_urbaine: 'Par RDV en zone urbaine', par_trajet_de_nuit: 'Par trajet de nuit',
  par_trajet_lendemain_de_soiree: 'Par trajet le lendemain d’une soirée',
};
export interface Risque {
  id: number; libelle: string; categorie: CategorieRisque; unite_exposition: UniteExposition; probabilite: string;
  montant_moyen: Montant; jours_immobilisation: string; hausse_assurance_annuelle: Montant;
  conditions: { jours?: number[]; heures?: [number, number]; zones?: string[] }; actif: boolean;
}
export interface Incident {
  id: number; date: string; montant_reel: Montant; jours_immobilisation_reels: string; piece: string; a_une_piece: boolean;
  commentaire: string; risque: number; risque_libelle: string; trajet: number | null;
}
export interface IncidentDeclare extends Incident {
  probabilite_actuelle: string; probabilite_proposee: string; expositions: string; incidents: number;
}
export interface RisqueMensuel {
  mois: string; trajets: number; total: string; cout_mensuel: Montant;
  par_risque: { risque: number | null; libelle: string; probabilite: string; cout_attendu: Montant }[];
}
export interface Simulation { cout_mensuel: Montant; probabilite_mensuelle: string; par_risque: RisqueMensuel['par_risque']; trajets: number; }

// ── TVA (lot 12) ──
export type StatutPeriodeTVA = 'ouverte' | 'calculee' | 'declaree' | 'payee';
export const LIBELLES_STATUT_PERIODE_TVA: Record<StatutPeriodeTVA, string> = {
  ouverte: 'Ouverte', calculee: 'Calculée', declaree: 'Déclarée', payee: 'Payée',
};
export interface CaseTVA { case: string | null; libelle: string; montant: Montant; }
export interface ElementTVA { date: string; libelle: string; contribution: Record<string, Montant>; correction: boolean; note: string; }
export interface PeriodeTVA {
  id: number; debut: string; fin: string; statut: StatutPeriodeTVA; formulaire: 'CA3' | 'CA12';
  tva_collectee_par_taux: Record<string, { base: Montant; tva: Montant }>;
  tva_deductible_biens_services: Montant; tva_deductible_immobilisations: Montant; tva_autoliquidee: Montant;
  credit_reporte: Montant; montant_du: Montant; declaree_le: string | null; payee_le: string | null;
  cases: CaseTVA[]; mention: string;
  instantane_calcul?: { elements?: Record<string, ElementTVA>; avertissement?: string; credit?: Montant; calcule_le?: string };
}
export interface CalculTVA { cases: CaseTVA[]; instantane: PeriodeTVA['instantane_calcul']; montant_du: Montant; }
export interface SeuilTVA {
  id: number; annee: number; nature_activite: 'prestations_services' | 'ventes'; seuil_franchise: Montant;
  seuil_majore: Montant | null; source: string; verifie_le: string | null;
}
export const LIBELLES_NATURE_ACTIVITE: Record<SeuilTVA['nature_activite'], string> = {
  prestations_services: 'Prestations de services', ventes: 'Ventes de marchandises',
};
export interface SuiviSeuil {
  annee: number; nature_activite: SeuilTVA['nature_activite']; ca_annee: Montant; alerte_pct: Montant; franchise: boolean;
  absent: boolean; seuil: Montant | null; seuil_majore: Montant | null; source: string; pourcentage: Montant | null;
  alerte: boolean; depasse: boolean; message: string;
}

// ── Charges et rentabilité (lot 13) ──
export type CategorieCharge = 'assurance' | 'telephone' | 'logiciel' | 'cotisations' | 'formation' | 'loyer' | 'materiel_amorti' | 'autre';
export const LIBELLES_CATEGORIE_CHARGE: Record<CategorieCharge, string> = {
  assurance: 'Assurance', telephone: 'Téléphone', logiciel: 'Logiciel', cotisations: 'Cotisations',
  formation: 'Formation', loyer: 'Loyer', materiel_amorti: 'Matériel amorti', autre: 'Autre',
};
export type PeriodiciteCharge = 'mensuelle' | 'trimestrielle' | 'annuelle' | 'ponctuelle';
export const LIBELLES_PERIODICITE_CHARGE: Record<PeriodiciteCharge, string> = {
  mensuelle: 'Mensuelle', trimestrielle: 'Trimestrielle', annuelle: 'Annuelle', ponctuelle: 'Ponctuelle',
};
export interface ChargeFixe {
  id: number; libelle: string; categorie: CategorieCharge; montant: Montant | null; taux_ca_pct: Montant | null;
  periodicite: PeriodiciteCharge; taux_tva: string; active: boolean; duree_amortissement_annees: number | null;
  date_debut: string | null;
}
export type AxeRentabilite = 'prestation' | 'client' | 'zone' | 'jour_semaine' | 'mois';
export const LIBELLES_AXE: Record<AxeRentabilite, string> = {
  prestation: 'Prestation', client: 'Client', zone: 'Zone', jour_semaine: 'Jour de la semaine', mois: 'Mois',
};
export interface LigneRentabilite {
  cle: string; libelle: string; rdv: number; ca: Montant; cout: Montant; marge: Montant; marge_pct: Montant | null;
  minutes: Montant; taux_horaire_reel: Montant | null;
  rdvs: { id: number; code_reference: string; debut: string; ca: Montant; marge: Montant }[];
}
export interface TotauxRentabilite {
  rdv: number; ca: Montant; couts_variables: Montant; charges_fixes: Montant; charges_absorbees: Montant;
  cotisations: Montant; marge_nette: Montant; heures: Montant; taux_horaire_reel: Montant | null;
  charges_fixes_mensuelles: Montant; taux_marge_sur_couts_variables_pct: Montant | null;
  seuil_de_rentabilite_mensuel: Montant | null; seuil_en_rdv_par_mois: number | null;
}
export interface Rentabilite {
  axe: AxeRentabilite; du: string; au: string; regime: string; montants: 'HT' | 'TTC'; avec_risque: boolean;
  lignes: LigneRentabilite[]; totaux: TotauxRentabilite;
}
export interface SimulationPrix {
  prestation: number; prix_actuel: Montant; nouveau_prix: Montant; rdv: number; du: string; au: string;
  ca_actuel: Montant; ca_simule: Montant; marge_actuelle: Montant; marge_simulee: Montant; ecart: Montant; note: string;
}
export interface TermeExplication { libelle: string; valeur: Montant | number | string; source: string; formule?: string; }
export interface Explication { calcul: string; id: string; total: Montant | null; formule: string; termes: TermeExplication[]; unite?: string; }

// ── Diagnostic des sources (lot 15) ──
export type MethodeAffectation = 'lien_direct' | 'saisie_depuis_rdv' | 'code_reference' | 'score_auto' | 'manuelle';
export const LIBELLES_METHODE: Record<MethodeAffectation, string> = {
  lien_direct: 'Lien de paiement', saisie_depuis_rdv: 'Saisie depuis le RDV', code_reference: 'Code de référence',
  score_auto: 'Score', manuelle: 'Manuelle',
};
export interface DiagnosticSource {
  source: string; libelle: string; paiements: number; affectes: number; en_suggestion: number; non_affectes: number;
  taux_affectation_pct: Montant; par_methode: Record<MethodeAffectation, { nombre: number; pct: Montant }>; conseil: string;
}
export interface DiagnosticSources { du: string; au: string; par_source: DiagnosticSource[]; }

// ── Aide (lot 17) ────────────────────────────────────────────────────────────
export type CategorieAide = 'premiers_pas' | 'connecteur' | 'comprendre_les_chiffres' | 'faq' | 'depannage';
export const LIBELLES_CATEGORIE_AIDE: Record<CategorieAide, string> = {
  premiers_pas: 'Premiers pas', connecteur: 'Connecteur', comprendre_les_chiffres: 'Comprendre les chiffres',
  faq: 'FAQ', depannage: 'Dépannage',
};
export interface SectionAide { id: string; titre?: string; contenu: string; }
export interface ArticleAide {
  id: number; slug: string; titre: string; categorie: CategorieAide; sections: SectionAide[]; mots_cles: string;
  version: number; mis_a_jour_le: string; publie: boolean; connecteur: number | null;
}
export interface IllustrationAide { id: number; article: string; legende: string; ordre: number; fichier: string; adresse: string; }
export interface ArticleAideLu extends ArticleAide {
  sommaire: { id: string; titre: string }[];
  /** HTML rendu et assaini par le serveur (aucun HTML brut venu du texte). */
  sections_rendues: { id: string; titre: string; html: string }[];
  illustrations: IllustrationAide[];
}
export interface CarteConnecteurAide { id: number; slug: string; nom: string; categorie: string; statut: string; guide: string | null; }
export interface AccueilAide {
  connectes: CarteConnecteurAide[]; disponibles: CarteConnecteurAide[]; bientot: CarteConnecteurAide[];
  articles: { categorie: CategorieAide; libelle: string; articles: { slug: string; titre: string; categorie: CategorieAide; mis_a_jour_le: string; publie: boolean }[] }[];
  /** Préfixe de route → ancre d'aide (`slug#section`) pour le bouton « ? ». */
  ecrans: Record<string, string>;
}
export type RaisonEchec = 'sans_code' | 'montant_different' | 'plusieurs_candidats' | 'payeur_inconnu' | 'hors_fenetre';
export interface DiagnosticConnexion {
  guide: string; paiements: number; jours: number;
  par_methode: Record<string, { nombre: number; part: number }>;
  echecs: Record<RaisonEchec, { nombre: number; libelle: string; aide: string }>;
}

/** `slug#section` → lien de routeur vers la page d'article et son ancre. */
export function lienAide(ancre: string): { chemin: string; fragment?: string } {
  const [slug, section] = ancre.split('#');
  return { chemin: `/aide/${slug}`, fragment: section || undefined };
}
