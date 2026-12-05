import { Pipe, PipeTransform } from '@angular/core';

const EUROS = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR' });
const HEURE = new Intl.DateTimeFormat('fr-FR', { hour: '2-digit', minute: '2-digit' });
const JOUR = new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' });
const DATE_COURTE = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'short' });
const DATE_HEURE = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium', timeStyle: 'short' });

export function euros(v: string | number | null | undefined): string {
  if (v === null || v === undefined || v === '') return '—';
  return EUROS.format(Number(v));
}

/** Date locale au format AAAA-MM-JJ (paramètres `du`, `au`, `date` de l'API). */
export function isoJour(d: Date): string {
  const p = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

/** Valeur d'un <input type="datetime-local"> (heure locale) depuis une date. */
export function versSaisie(d: Date | string): string {
  const x = typeof d === 'string' ? new Date(d) : d;
  return `${isoJour(x)}T${String(x.getHours()).padStart(2, '0')}:${String(x.getMinutes()).padStart(2, '0')}`;
}

/** Saisie locale → ISO 8601 avec fuseau, attendu par l'API. */
export function depuisSaisie(v: string): string {
  return new Date(v).toISOString();
}

@Pipe({ name: 'euros', standalone: true })
export class EurosPipe implements PipeTransform {
  transform(v: string | number | null | undefined): string { return euros(v); }
}

@Pipe({ name: 'heure', standalone: true })
export class HeurePipe implements PipeTransform {
  transform(v: string | null | undefined): string { return v ? HEURE.format(new Date(v)) : '—'; }
}

@Pipe({ name: 'jour', standalone: true })
export class JourPipe implements PipeTransform {
  transform(v: string | Date | null | undefined): string { return v ? JOUR.format(new Date(v)) : '—'; }
}

@Pipe({ name: 'dateHeure', standalone: true })
export class DateHeurePipe implements PipeTransform {
  transform(v: string | null | undefined): string { return v ? DATE_HEURE.format(new Date(v)) : '—'; }
}

@Pipe({ name: 'dateCourte', standalone: true })
export class DateCourtePipe implements PipeTransform {
  /** « AAAA-MM-JJ » est lu comme une date locale (pas de décalage de fuseau). */
  transform(v: string | null | undefined): string {
    if (!v) return '—';
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(v);
    return DATE_COURTE.format(m ? new Date(+m[1], +m[2] - 1, +m[3]) : new Date(v));
  }
}
