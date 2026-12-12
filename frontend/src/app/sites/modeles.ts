/** Types de l'API des sites (contrat « pro-domicile-pages » I1, I3). */
import { MessageIA, ReponseIA } from './pur/boucle';

export type EtatSite = 'brouillon' | 'publie' | 'a_republier' | 'erreur';
export type PagesEtat = 'inconnu' | 'actif' | 'a_activer';

export interface ErreurApi {
  code: string;
  detail: string;
}

export interface Site {
  id: string;
  nom: string;
  depot: string;
  etat: EtatSite;
  pages_etat: PagesEtat;
  url_publique: string | null;
  lien_activation: string | null;
  version: number;
  publie_version: number | null;
  publie_le: string | null;
  dernier_commit: string | null;
  erreur: ErreurApi | null;
  taille_medias: number;
  quota_medias: number;
  cree_le: string;
  modifie_le: string;
}

export interface PageMeta {
  chemin: string;
  titre: string;
  description: string;
  langue: string;
}

export interface PageContenu extends PageMeta {
  html: string;
  css: string;
}

export interface Media {
  id: string;
  nom: string;
  nom_publie: string;
  mime: string;
  taille: number;
  ref: string;
  cree_le: string;
}

export interface SiteDetail {
  site: Site;
  projet: Record<string, unknown> | null;
  pages: PageMeta[];
}

export interface ResultatBrouillon {
  site: Site;
  nettoye: { chemin: string; retire: string[] }[];
}

export interface EtatGithub {
  relie: boolean;
  compte: string | null;
  connect_url: string | null;
}

export interface ResultatPublication {
  site: Site;
  commit: string;
  fichiers: number;
  inchanges: number;
}

export interface ContexteAssistant {
  page: string;
  html: string;
  selection: string | null;
  medias: { id: string; nom: string; mime: string }[];
}

export interface RequeteAssistant {
  messages: MessageIA[];
  contexte: ContexteAssistant;
}

export type { ReponseIA };

export const LIBELLES_ETAT: Record<EtatSite, string> = {
  brouillon: 'Brouillon (jamais publié)',
  publie: 'En ligne',
  a_republier: 'Modifié depuis la publication',
  erreur: 'Dernière publication en échec',
};

export const BADGES_ETAT: Record<EtatSite, string> = {
  brouillon: 'badge-gray',
  publie: 'badge-green',
  a_republier: 'badge-yellow',
  erreur: 'badge-red',
};

export const RE_DEPOT = /^[a-z0-9][a-z0-9-]{0,62}$/;

/** Types de fichiers acceptés (I1), pour le sélecteur de fichiers. */
export const TYPES_MEDIAS = 'image/png,image/jpeg,image/webp,image/gif,video/mp4,video/webm,audio/mpeg,audio/ogg,application/pdf';

/** Nom de dépôt proposé à partir du nom du site (« Salon Marie » ⇒ « salon-marie »). */
export function depotDepuisNom(nom: string): string {
  return nom.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()
    .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 63) || 'mon-site';
}

export function tailleLisible(octets: number): string {
  if (octets < 1024) return `${octets} o`;
  if (octets < 1024 * 1024) return `${Math.round(octets / 1024)} ko`;
  return `${(octets / 1024 / 1024).toFixed(1).replace('.', ',')} Mo`;
}
