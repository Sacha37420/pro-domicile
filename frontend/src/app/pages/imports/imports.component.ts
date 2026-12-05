import { Component, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { ImportsService, telecharger } from '../../core/imports.service';
import { ImportFichier, LIBELLES_OBJET, LIBELLES_SOURCE, LIBELLES_STATUT_IMPORT, ObjetImport } from '../../core/modeles';
import { DateHeurePipe } from '../../shared/format';

/** Historique des imports ; annuler un import appliqué ; exporter au format de l'import. */
@Component({
  selector: 'app-imports',
  standalone: true,
  imports: [RouterLink, DateHeurePipe],
  template: `
<div class="page">
  <div class="page-header">
    <div><h1>Imports et exports</h1><p class="subtitle">{{ total() }} import(s)</p></div>
    @if (!ctx.lectureSeule()) { <a class="btn btn-primary" routerLink="/imports/nouveau">Nouvel import</a> }
  </div>
  @if (message()) { <p class="success-msg" role="status">{{ message() }}</p> }
  @if (erreur()) {
    <div class="error-msg" role="alert">{{ erreur() }}
      @if (utilises().length) { <ul>@for (u of utilises(); track u) { <li>{{ u }}</li> }</ul> }
    </div>
  }

  <section class="card bloc" aria-labelledby="t-export">
    <h2 id="t-export" class="titre-carte">Exporter</h2>
    <p class="mute">Même format que l'import : modifiable dans un tableur et réimportable sans retouche. La fiche santé n'est jamais exportée.</p>
    <div class="actions">
      <button class="btn btn-ghost" type="button" (click)="exporter('prestations')">Exporter les prestations</button>
      <button class="btn btn-ghost" type="button" (click)="exporter('clients')">Exporter les clients</button>
    </div>
  </section>

  <section class="card">
    @if (!imports().length && !erreur()) { <p class="empty-msg">Aucun import pour l'instant.</p> }
    @if (imports().length) {
      <div class="defile"><table>
        <thead><tr><th>Déposé le</th><th>Objet</th><th>Source</th><th>Statut</th><th>Appliqué le</th><th>Annulé le</th><th>Résultat</th><th></th></tr></thead>
        <tbody>
          @for (i of imports(); track i.id) {
            <tr>
              <td>{{ i.cree_le | dateHeure }}</td>
              <td>{{ libObjet[i.objet] }}</td>
              <td>{{ libSource[i.source] || i.source }}</td>
              <td><span class="badge" [class]="badge(i.statut)">{{ libStatut[i.statut] }}</span></td>
              <td>{{ i.applique_le ? (i.applique_le | dateHeure) : '' }}</td>
              <td>{{ i.annule_le ? (i.annule_le | dateHeure) : '' }}</td>
              <td class="mute">
                @if (i.statut === 'applique' && i.rapport && 'resume' in i.rapport) {
                  {{ i.rapport.resume.crees }} créé(s), {{ i.rapport.resume.mis_a_jour }} mis à jour, {{ i.rapport.resume.erreurs }} en erreur
                } @else if (i.erreur) { {{ i.erreur }} }
              </td>
              <td class="actions">
                @if (!ctx.lectureSeule()) {
                  @if (i.statut === 'a_valider' || i.statut === 'depose') { <a class="btn btn-ghost" [routerLink]="['/imports/nouveau']" [queryParams]="{ reprendre: i.id }">Reprendre</a> }
                  @if (i.statut !== 'annule') { <button class="btn btn-ghost" type="button" (click)="annuler(i)">Annuler</button> }
                }
              </td>
            </tr>
          }
        </tbody>
      </table></div>
    }
    @if (suivante()) { <button class="btn btn-ghost plus" type="button" (click)="charger(page + 1)">Afficher plus</button> }
  </section>
</div>`,
  styles: [`
.bloc { margin-bottom: var(--space-4); }
.titre-carte { font-size: var(--text-lg); margin-bottom: var(--space-2); }
.mute { color: var(--text-mute); font-size: var(--text-sm); }
.actions { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.defile { overflow-x: auto; }
.plus { margin-top: var(--space-3); }
.btn, td a { min-height: 44px; display: inline-flex; align-items: center; }
`],
})
export class ImportsComponent implements OnInit {
  private api = inject(ImportsService);
  protected ctx = inject(ContexteService);
  protected libObjet = LIBELLES_OBJET;
  protected libSource = LIBELLES_SOURCE;
  protected libStatut = LIBELLES_STATUT_IMPORT;
  protected imports = signal<ImportFichier[]>([]);
  protected total = signal(0);
  protected suivante = signal(false);
  protected erreur = signal('');
  protected utilises = signal<string[]>([]);
  protected message = signal('');
  protected page = 1;

  ngOnInit(): void { this.charger(); }

  protected badge(statut: string): string {
    return ({ applique: 'badge-green', a_valider: 'badge-yellow', analyse: 'badge-blue', annule: 'badge-gray' } as Record<string, string>)[statut] ?? 'badge-gray';
  }

  charger(page = 1): void {
    this.page = page;
    this.api.lister({ page }).subscribe({
      next: p => {
        this.imports.set(page === 1 ? p.results : [...this.imports(), ...p.results]);
        this.total.set(p.count);
        this.suivante.set(!!p.next);
      },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }

  annuler(i: ImportFichier): void {
    const texte = i.statut === 'applique'
      ? 'Annuler cet import ? Les éléments créés seront retirés et les éléments mis à jour retrouveront leur valeur d’avant.'
      : 'Annuler cet import ? Rien n’a encore été écrit.';
    if (!window.confirm(texte)) return;
    this.api.annuler(i.id).subscribe({
      next: () => { this.erreur.set(''); this.utilises.set([]); this.message.set('Import annulé.'); this.charger(); },
      error: e => {
        this.message.set('');
        this.erreur.set(messageErreur(e).split(' — ')[0]);
        const liste = (e?.error?.elements_utilises ?? []) as string[];
        this.utilises.set(liste);
      },
    });
  }

  exporter(objet: ObjetImport): void {
    this.api.exporter(objet).subscribe({
      next: b => telecharger(b, `${objet}.csv`),
      error: e => this.erreur.set(messageErreur(e)),
    });
  }
}
