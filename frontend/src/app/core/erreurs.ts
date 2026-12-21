import { HttpErrorResponse } from '@angular/common/http';

/** Message lisible tiré d'une réponse d'erreur de l'API (jamais l'exception brute). */
export function messageErreur(err: unknown): string {
  if (!(err instanceof HttpErrorResponse)) return 'Une erreur inattendue est survenue.';
  if (err.status === 0) return 'Le serveur ne répond pas. Vérifiez votre connexion puis réessayez.';
  const data = err.error;
  if (data && typeof data === 'object') {
    if (typeof data.detail === 'string') return data.detail;
    const morceaux: string[] = [];
    for (const [champ, valeur] of Object.entries(data)) {
      const texte = aplatir(valeur);
      if (texte) morceaux.push(champ === 'non_field_errors' || champ === 'detail' ? texte : `${libelleChamp(champ)} : ${texte}`);
    }
    if (morceaux.length) return morceaux.join(' — ');
  }
  if (err.status === 401) return 'Votre session a expiré : reconnectez-vous, puis réessayez.';
  if (err.status === 403) return 'Action non autorisée.';
  if (err.status === 404) return 'Élément introuvable : il a peut-être été supprimé, actualisez la page.';
  if (err.status === 413) return 'Fichier ou contenu trop volumineux.';
  return 'Le serveur n’a pas pu traiter la demande : réessayez dans un instant.';
}

/** Nom de champ d'API lisible (« prix_ttc » → « Prix ttc ») : jamais le nom brut à l'écran. */
function libelleChamp(champ: string): string {
  const t = champ.replace(/_/g, ' ').trim();
  return t ? t.charAt(0).toUpperCase() + t.slice(1) : t;
}

/** Champs en erreur (clés de premier niveau), pour revenir à la bonne étape d'un assistant. */
export function champsEnErreur(err: unknown): string[] {
  if (err instanceof HttpErrorResponse && err.error && typeof err.error === 'object') return Object.keys(err.error);
  return [];
}

function aplatir(v: unknown): string {
  if (typeof v === 'string') return v;
  if (Array.isArray(v)) return v.map(aplatir).filter(Boolean).join(' ');
  if (v && typeof v === 'object') return Object.values(v).map(aplatir).filter(Boolean).join(' ');
  return '';
}
