/**
 * Boucle de l'assistant (contrat I3) : le serveur est sans état, le frontend garde la conversation,
 * exécute les appels d'outils, renvoie un message `role: "tool"` par appel et relance — au plus
 * 8 tours (appels à `assistant/`) par demande de l'utilisateur.
 *
 * Sans Angular : testé sous Node (`boucle.spec.ts`).
 */
import { AppelOutil, ResultatOutil } from './outils';

export interface MessageIA {
  role: 'user' | 'assistant' | 'tool';
  content: string | null;
  tool_calls?: AppelOutil[];
  tool_call_id?: string;
}

export interface ReponseIA {
  content: string | null;
  tool_calls: AppelOutil[];
  finish_reason: string;
}

export const MAX_TOURS = 8;
export const MAX_MESSAGES = 40;
export const MAX_CARACTERES = 60000;

export interface Tour {
  numero: number;
  reponse: ReponseIA;
  resultats: ResultatOutil[];
}

export interface Demande {
  historique: readonly MessageIA[];
  demande: string;
  /** Un appel à `POST sites/<id>/assistant/` (le contexte de la page est ajouté par l'appelant). */
  appeler(messages: MessageIA[]): Promise<ReponseIA>;
  /** Applique tous les appels d'une réponse (un pas d'annulation) ; un résultat par appel. */
  appliquer(appels: AppelOutil[], numero: number): Promise<ResultatOutil[]>;
  surTour?(tour: Tour): void;
  /** L'utilisateur a demandé l'arrêt. */
  arrete?(): boolean;
  maxTours?: number;
}

export interface FinDemande {
  messages: MessageIA[];
  tours: number;
  /** `reponse` : l'assistant a fini ; `limite` : 8 tours atteints ; `arrete` ; `erreur`. */
  fin: 'reponse' | 'limite' | 'arrete' | 'erreur';
  erreur?: unknown;
}

function taille(m: MessageIA): number {
  return JSON.stringify(m).length;
}

/**
 * Historique envoyé au serveur : au plus `maxMessages` messages et `maxCaracteres` caractères,
 * les plus anciens retirés d'abord ; il commence toujours par un message de l'utilisateur (un
 * résultat d'outil sans l'appel qui l'a demandé n'aurait pas de sens).
 */
export function tronquer(messages: readonly MessageIA[], maxMessages = MAX_MESSAGES, maxCaracteres = MAX_CARACTERES): MessageIA[] {
  let debut = Math.max(0, messages.length - maxMessages);
  let total = messages.slice(debut).reduce((s, m) => s + taille(m), 0);
  while (debut < messages.length - 1 && total > maxCaracteres) {
    total -= taille(messages[debut]);
    debut++;
  }
  while (debut < messages.length - 1 && messages[debut].role !== 'user') debut++;
  const garde = messages.slice(debut);
  return garde.length && garde[0].role === 'user' ? garde : garde.slice(-1);
}

/** Message `role: "tool"` qui rend le résultat d'un appel à l'assistant. */
export function messageOutil(appel: AppelOutil, res: ResultatOutil): MessageIA {
  const corps: ResultatOutil = { ok: res.ok };
  if (res.erreur) corps.erreur = res.erreur;
  if (res.id) corps.id = res.id;
  return { role: 'tool', tool_call_id: appel.id, content: JSON.stringify(corps) };
}

export async function lancerDemande(d: Demande): Promise<FinDemande> {
  const max = Math.min(d.maxTours ?? MAX_TOURS, MAX_TOURS);
  const messages: MessageIA[] = [...d.historique, { role: 'user', content: d.demande }];
  let tours = 0;
  try {
    while (tours < max) {
      if (d.arrete?.()) return { messages, tours, fin: 'arrete' };
      const reponse = await d.appeler(tronquer(messages));
      tours++;
      const appels = Array.isArray(reponse.tool_calls) ? reponse.tool_calls : [];
      messages.push(appels.length
        ? { role: 'assistant', content: reponse.content ?? null, tool_calls: appels }
        : { role: 'assistant', content: reponse.content ?? '' });
      if (!appels.length) {
        d.surTour?.({ numero: tours, reponse, resultats: [] });
        return { messages, tours, fin: 'reponse' };
      }
      if (d.arrete?.()) {
        // Les appels ne sont pas joués : on le dit à l'assistant pour garder une conversation valide.
        for (const a of appels) messages.push(messageOutil(a, { ok: false, erreur: "Arrêté par l'utilisateur." }));
        return { messages, tours, fin: 'arrete' };
      }
      const resultats = await d.appliquer(appels, tours);
      appels.forEach((a, i) => messages.push(messageOutil(a, resultats[i] ?? { ok: false, erreur: 'Non exécuté.' })));
      d.surTour?.({ numero: tours, reponse, resultats });
    }
    return { messages, tours, fin: 'limite' };
  } catch (erreur) {
    return { messages, tours, fin: 'erreur', erreur };
  }
}
