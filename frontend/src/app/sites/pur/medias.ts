/**
 * Références aux médias d'un site (contrat I5) : la forme canonique est `media:<uuid>` ; dans le
 * canevas, l'image est affichée par une URL `blob:` créée après un `fetch` avec le jeton (jamais
 * de jeton dans une URL). À l'enregistrement, toute `blob:` connue redevient `media:<uuid>`, une
 * `blob:` inconnue est retirée.
 *
 * Sans Angular : testé sous Node (`medias.spec.ts`).
 */

export const RE_MEDIA = /media:([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/gi;
/** Une URL `blob:` s'arrête au premier blanc, guillemet, parenthèse, chevron ou barre oblique inverse. */
export const RE_BLOB = /blob:[^\s"'()<>\\]+/g;

/** Identifiants (minuscules, sans doublon, dans l'ordre d'apparition) des médias cités. */
export function refsMedias(texte: string): string[] {
  const vus = new Set<string>();
  for (const m of String(texte ?? '').matchAll(RE_MEDIA)) vus.add(m[1].toLowerCase());
  return [...vus];
}

export class TableMedias {
  private parId = new Map<string, string>();
  private parBlob = new Map<string, string>();

  poser(id: string, blob: string): void {
    const cle = id.toLowerCase();
    const ancien = this.parId.get(cle);
    if (ancien) this.parBlob.delete(ancien);
    this.parId.set(cle, blob);
    this.parBlob.set(blob, cle);
  }

  blob(id: string): string | undefined {
    return this.parId.get(id.toLowerCase());
  }

  id(blob: string): string | undefined {
    return this.parBlob.get(blob);
  }

  connu(id: string): boolean {
    return this.parId.has(id.toLowerCase());
  }

  /** Oublie un média ; rend l'URL `blob:` à révoquer, s'il y en avait une. */
  oublier(id: string): string | undefined {
    const cle = id.toLowerCase();
    const blob = this.parId.get(cle);
    if (blob) this.parBlob.delete(blob);
    this.parId.delete(cle);
    return blob;
  }

  toutes(): string[] {
    return [...this.parBlob.keys()];
  }

  /** `media:<uuid>` ⇒ `blob:` pour les médias chargés ; les autres restent tels quels. */
  versBlob(texte: string): string {
    return String(texte ?? '').replace(RE_MEDIA, (tout, id: string) => this.parId.get(id.toLowerCase()) ?? tout);
  }

  /** `blob:` connue ⇒ `media:<uuid>` ; `blob:` inconnue ⇒ retirée (chaîne vide). */
  versMedia(texte: string): { texte: string; inconnues: number } {
    let inconnues = 0;
    const out = String(texte ?? '').replace(RE_BLOB, b => {
      const id = this.parBlob.get(b);
      if (id) return `media:${id}`;
      inconnues++;
      return '';
    });
    return { texte: out, inconnues };
  }
}

export interface MediaInfo {
  id: string;
  nom: string;
  mime: string;
}

const ECHAP: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
export function echapper(texte: string): string {
  return String(texte ?? '').replace(/[&<>"']/g, c => ECHAP[c]);
}

/** Nom lisible sans extension (texte alternatif par défaut d'une image). */
export function nomSansExtension(nom: string): string {
  return String(nom ?? '').replace(/\.[a-z0-9]{1,5}$/i, '').replace(/[-_]+/g, ' ').trim();
}

/**
 * Fragment HTML qui insère un média selon son type : image, vidéo, audio, ou lien vers un PDF.
 * `null` si le type n'est pas pris en charge.
 */
export function htmlMedia(media: MediaInfo, alt?: string | null): string | null {
  const ref = `media:${media.id.toLowerCase()}`;
  const mime = (media.mime ?? '').toLowerCase();
  if (mime.startsWith('image/')) {
    const texte = alt == null || alt === '' ? nomSansExtension(media.nom) : alt;
    return `<img src="${ref}" alt="${echapper(texte)}" style="max-width:100%;height:auto">`;
  }
  if (mime.startsWith('video/')) return `<video src="${ref}" controls style="max-width:100%"></video>`;
  if (mime.startsWith('audio/')) return `<audio src="${ref}" controls></audio>`;
  if (mime === 'application/pdf') {
    return `<a href="${ref}" target="_blank" rel="noopener">${echapper(nomSansExtension(media.nom) || 'Document')} (PDF)</a>`;
  }
  return null;
}
