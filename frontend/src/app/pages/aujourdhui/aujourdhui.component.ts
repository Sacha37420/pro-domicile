import { Component, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { AccueilService } from '../../core/accueil.service';
import { AgendaService } from '../../core/agenda.service';
import { DeplacementsService } from '../../core/deplacements.service';
import { Accueil, BADGE_STATUT, LIBELLES_STATUT } from '../../core/modeles';
import { messageErreur } from '../../core/erreurs';
import { ContexteService } from '../../core/contexte.service';
import { EurosPipe, HeurePipe, JourPipe } from '../../shared/format';

/** Accueil : tournée du jour (coût des déplacements et du risque), encaissé / attendu, compteur
 *  « À traiter », déclaration de soirée en un geste. */
@Component({
  selector: 'app-aujourdhui',
  standalone: true,
  imports: [RouterLink, EurosPipe, HeurePipe, JourPipe],
  template: `
<div class="page">
  <div class="page-header">
    <div>
      <h1>Aujourd'hui</h1>
      <p class="subtitle">{{ jour | jour }}</p>
    </div>
    @if (!ctx.lectureSeule()) {
      <div class="actions-entete">
        <button class="btn btn-ghost" type="button" [disabled]="soiree()" (click)="declarerSoiree()"
                title="Les trajets de demain matin seront comptés « lendemain de soirée »">
          {{ soiree() ? 'Enregistrement…' : 'Soirée' }}</button>
        <button class="btn btn-secondary" type="button" [disabled]="synchro()" (click)="synchroniser()">
          {{ synchro() ? 'Synchronisation…' : 'Synchroniser l’agenda' }}</button>
        <a class="btn btn-primary" routerLink="/agenda">Nouveau rendez-vous</a>
      </div>
    }
  </div>

  @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
  @if (info()) { <p class="info-msg" role="status">{{ info() }}
    @if (lienReglages()) { <a routerLink="/reglages/connexions">Voir les connexions</a> }</p> }
  @if (!donnees() && !erreur()) { <p class="loading-msg">Chargement…</p> }

  @if (donnees(); as d) {
    <div class="grille-tableau">
      <section class="card carte-tournee" aria-labelledby="t-tournee">
        <h2 id="t-tournee" class="titre-carte">Tournée du jour</h2>
        <p class="sous-titre">{{ d.tournee.length }} rendez-vous · {{ d.km }} km · {{ d.minutes_route }} min de route
          @if (d.cout_deplacements && +d.cout_deplacements) { · déplacements {{ d.cout_deplacements | euros }} }
          @if (d.cout_risque && +d.cout_risque) { · risque {{ d.cout_risque | euros }} }</p>
        @if (d.tournee.length === 0) {
          <p class="empty-msg">Aucun rendez-vous aujourd'hui.</p>
        }
        <ol class="tournee">
          @for (t of d.tournee; track t.rdv) {
            <li>
              <a class="etape" [routerLink]="['/rdv', t.rdv]">
                <span class="heure mono">{{ t.debut | heure }}–{{ t.fin | heure }}</span>
                <span class="qui">
                  <strong>{{ t.client.nom }}</strong>
                  <span class="mute">{{ t.prestations.join(', ') || 'Prestation à préciser' }}</span>
                  @if (t.adresse) { <span class="mute">{{ t.adresse }}</span> }
                </span>
                <span class="droite">
                  <span class="badge" [class]="'badge ' + badge[t.statut]">{{ libelle[t.statut] }}</span>
                  <span class="mono">{{ t.montant_attendu_ttc | euros }}</span>
                  <span class="mute mono">{{ t.code_reference }}</span>
                </span>
              </a>
            </li>
          }
        </ol>
      </section>

      <section class="card" aria-labelledby="t-argent">
        <h2 id="t-argent" class="titre-carte">Encaissé / attendu</h2>
        <p class="chiffre"><span class="mono">{{ d.encaisse | euros }}</span> <span class="mute">/ {{ d.attendu | euros }}</span></p>
        <div class="jauge" role="progressbar" [attr.aria-valuenow]="pourcentage(d)" aria-valuemin="0" aria-valuemax="100">
          <span [style.width.%]="pourcentage(d)"></span>
        </div>
      </section>

      <section class="card" aria-labelledby="t-traiter">
        <h2 id="t-traiter" class="titre-carte">À traiter</h2>
        <p class="chiffre mono">{{ d.a_traiter }}</p>
        <p class="mute">{{ d.a_traiter ? 'élément(s) demandent votre attention : RDV à qualifier, RDV passés à clôturer…' : 'Rien en attente.' }}</p>
        <a class="btn btn-ghost" routerLink="/a-traiter">Voir les éléments à traiter</a>
      </section>
    </div>
  }
</div>`,
  styleUrl: './aujourdhui.component.scss',
})
export class AujourdhuiComponent implements OnInit {
  private accueil = inject(AccueilService);
  protected ctx = inject(ContexteService);
  protected donnees = signal<Accueil | null>(null);
  protected erreur = signal('');
  protected jour = new Date();
  protected libelle = LIBELLES_STATUT;
  protected badge = BADGE_STATUT;
  private agenda = inject(AgendaService);
  private deplacements = inject(DeplacementsService);
  protected soiree = signal(false);
  protected synchro = signal(false);
  protected info = signal('');
  protected lienReglages = signal(false);

  ngOnInit(): void { this.charger(); }

  /** Google se lit au nom de l'utilisateur, dans sa requête : la synchronisation se lance d'ici. */
  synchroniser(): void {
    this.synchro.set(true);
    this.agenda.synchroniser().subscribe({
      next: r => {
        this.synchro.set(false);
        const ko = r.resultats.filter(x => x.etat === 'erreur' || x.etat === 'a_reconnecter');
        this.lienReglages.set(ko.length > 0);
        this.info.set(ko.length ? ko.map(x => x.message).join(' ') : r.resultats.map(x => x.message).join(' '));
        this.charger();
      },
      error: e => { this.synchro.set(false); this.lienReglages.set(true); this.info.set(messageErreur(e)); },
    });
  }

  /** Pipeline « soirée » : POST /api/soirees/ (fin : maintenant) → GET /api/aujourdhui/ → coûts de
   *  risque de la tournée à jour ; en cas d'erreur, message lisible. */
  declarerSoiree(): void {
    this.soiree.set(true);
    this.deplacements.declarerSoiree().subscribe({
      next: () => {
        this.soiree.set(false); this.lienReglages.set(false);
        this.info.set('Soirée enregistrée : les trajets de demain matin sont comptés « lendemain de soirée ».');
        this.charger();
      },
      error: e => { this.soiree.set(false); this.lienReglages.set(false); this.info.set(''); this.erreur.set(messageErreur(e)); },
    });
  }

  charger(): void {
    this.accueil.aujourdhui().subscribe({
      next: d => { this.donnees.set(d); this.accueil.aTraiter.set(d.a_traiter); },
      error: e => this.erreur.set(messageErreur(e)),
    });
  }

  pourcentage(d: Accueil): number {
    const a = Number(d.attendu);
    return a > 0 ? Math.min(100, Math.round((Number(d.encaisse) / a) * 100)) : 0;
  }
}
