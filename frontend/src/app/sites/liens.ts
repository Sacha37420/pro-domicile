/**
 * Liens rendus par le serveur et posés dans la page : `connect_url` (oauth-hub) n'est suivi que
 * s'il reste sur l'origine du lab ; un lien vers GitHub que s'il est en https sur github.com.
 */
export function lienSur(url: unknown, origine: string = window.location.origin): string | null {
  if (typeof url !== 'string' || !url) return null;
  try {
    const u = new URL(url, origine);
    return u.origin === new URL(origine).origin && (u.protocol === 'https:' || u.protocol === 'http:') ? u.href : null;
  } catch {
    return null;
  }
}

export function lienGithub(url: unknown): string | null {
  if (typeof url !== 'string') return null;
  try {
    const u = new URL(url);
    return u.protocol === 'https:' && (u.hostname === 'github.com' || u.hostname.endsWith('.github.io')) ? u.href : null;
  } catch {
    return null;
  }
}
