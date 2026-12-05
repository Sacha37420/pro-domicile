import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { HttpErrorResponse } from '@angular/common/http';
import { catchError, map, of } from 'rxjs';
import { ContexteService } from './contexte.service';
import { ETAPES_ASSISTANT, ProfilService } from './profil.service';

/** Redirige vers `/demarrage` tant que l'assistant n'est pas terminé (le comptable n'y passe pas). */
export const demarrageTermine: CanActivateFn = () => {
  const ctx = inject(ContexteService);
  if (ctx.lectureSeule()) return true;
  const router = inject(Router);
  return inject(ProfilService).lire().pipe(
    map(p => (p.etape_assistant ?? 0) >= ETAPES_ASSISTANT ? true : router.parseUrl('/demarrage')),
    catchError((e: unknown) =>
      of(e instanceof HttpErrorResponse && e.status === 404 ? router.parseUrl('/demarrage') : true)),
  );
};

/** Page réservée au groupe admins (l'API refuse de toute façon l'écriture aux autres). */
export const adminSeulement: CanActivateFn = () => {
  const ctx = inject(ContexteService);
  return ctx.estAdmin ? true : inject(Router).parseUrl('/aujourdhui');
};
