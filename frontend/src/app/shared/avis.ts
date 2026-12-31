/**
 * Avis d'échec partiel, surtout d'un email : une phrase, et parfois le lien vers la page du lab où
 * corriger (`manage_url`, suivi seulement sous `/oauth-hub/`). Fichier sans Angular, joué sous Node.
 */
import { manageHref } from './lab-ai/lab-ai';

export interface Avis { texte: string; lien: { href: string; libelle: string } | null; }

/** `texte` : la phrase à montrer ; `corps` : la réponse (succès ou erreur) qui peut porter le lien. */
export function avis(texte: string, corps: unknown, origine: string): Avis {
  const c = (corps && typeof corps === 'object' ? corps : {}) as { manage_url?: unknown; manage_label?: unknown };
  const href = typeof c.manage_url === 'string' ? manageHref(c.manage_url, origine) : null;
  const libelle = typeof c.manage_label === 'string' && c.manage_label ? c.manage_label : 'Régler l’envoi d’emails';
  return { texte, lien: href ? { href, libelle } : null };
}

/** Émission ou envoi d'une facture : ce qui a réussi, et l'avis s'il manque quelque chose. */
export function bilanFacture(
  r: { numero: string; statut: string; message: string }, email: boolean, origine: string,
): { fait: string; avis: Avis | null } {
  const envoyee = r.statut === 'envoyee';
  const nonEnvoyee = email && !envoyee;
  return {
    fait: nonEnvoyee ? '' : `Facture ${r.numero} ${envoyee ? 'envoyée' : 'émise'}.`,
    avis: nonEnvoyee
      ? avis(`Facture ${r.numero} émise, mais pas envoyée. ${r.message}`.trim(), r, origine)
      : r.message ? avis(r.message, r, origine) : null,
  };
}

/** Lien de paiement créé : dit « envoyé » seulement si l'email est parti. */
export function bilanLien(
  l: { envoye_le: string | null; message?: string }, email: boolean, origine: string,
): { fait: string; avis: Avis | null } {
  if (l.envoye_le) return { fait: 'Lien créé et envoyé au client.', avis: null };
  if (!email) return { fait: 'Lien créé : copiez-le pour l’envoyer.', avis: null };
  return { fait: '', avis: avis(`Lien créé, mais pas envoyé au client. ${l.message ?? ''}`.trim(), l, origine) };
}
