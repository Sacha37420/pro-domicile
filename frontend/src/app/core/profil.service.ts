import { Injectable, inject } from '@angular/core';
import { map } from 'rxjs/operators';
import { Api } from './api';
import { ModelePrestation, Page, PartageComptable, ProfilPro, TypeConnecteur } from './modeles';

/** Nombre d'étapes de l'assistant de démarrage : terminé quand `etape_assistant` l'atteint. */
export const ETAPES_ASSISTANT = 4;

@Injectable({ providedIn: 'root' })
export class ProfilService {
  private api = inject(Api);

  lire() { return this.api.get<ProfilPro>('profil/'); }
  enregistrer(p: Partial<ProfilPro>) { return this.api.put<ProfilPro>('profil/', p); }
  prestationsProposees() {
    return this.api.get<{ modeles: ModelePrestation[] }>('profil/prestations-proposees/').pipe(map(r => r.modeles));
  }

  listerPartages() { return this.api.get<Page<PartageComptable>>('partages-comptable/'); }
  /** Partages où je suis la comptable invitée (appel en mon nom propre). */
  mesInvitations() { return this.api.get<Page<PartageComptable>>('partages-comptable/', {}, true); }
  creerPartage(email_comptable: string) {
    return this.api.post<PartageComptable>('partages-comptable/', { email_comptable });
  }
  modifierPartage(id: number, p: Partial<PartageComptable>) {
    return this.api.patch<PartageComptable>(`partages-comptable/${id}/`, p);
  }
  supprimerPartage(id: number) { return this.api.delete(`partages-comptable/${id}/`); }

  /** Catalogue des connecteurs (lecture ; les connexions arrivent avec leurs lots). */
  listerConnecteurs() { return this.api.get<TypeConnecteur[]>('connecteurs/'); }
}
