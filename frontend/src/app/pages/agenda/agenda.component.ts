import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { forkJoin } from 'rxjs';
import { RendezVousService } from '../../core/rendez-vous.service';
import { ClientsService } from '../../core/clients.service';
import { PrestationsService } from '../../core/prestations.service';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import {
  Avertissement, BADGE_STATUT, Client, LIBELLES_STATUT, Prestation, RendezVous, VariantePrestation,
} from '../../core/modeles';
import { HeurePipe, JourPipe, depuisSaisie, isoJour, versSaisie } from '../../shared/format';

const HEURE_DEBUT = 7;
const HEURE_FIN = 21;
const PX_HEURE = 56;

@Component({
  selector: 'app-agenda',
  standalone: true,
  imports: [FormsModule, RouterLink, HeurePipe, JourPipe],
  templateUrl: './agenda.component.html',
  styleUrl: './agenda.component.scss',
})
export class AgendaComponent implements OnInit {
  private rdvApi = inject(RendezVousService);
  private clientsApi = inject(ClientsService);
  private prestationsApi = inject(PrestationsService);
  private router = inject(Router);
  protected ctx = inject(ContexteService);

  protected lundi = signal(debutSemaine(new Date()));
  protected jourMobile = signal(new Date());
  protected rdvs = signal<RendezVous[]>([]);
  protected erreur = signal('');
  protected chargement = signal(false);
  protected libelle = LIBELLES_STATUT;
  protected badge = BADGE_STATUT;
  protected heures = Array.from({ length: HEURE_FIN - HEURE_DEBUT }, (_, i) => HEURE_DEBUT + i);
  protected hauteur = (HEURE_FIN - HEURE_DEBUT) * PX_HEURE;

  protected jours = computed(() => Array.from({ length: 7 }, (_, i) => ajouterJours(this.lundi(), i)));
  protected rdvsDuJourMobile = computed(() => this.rdvs().filter(r => memeJour(new Date(r.debut), this.jourMobile())));

  // Création
  protected formulaireOuvert = signal(false);
  protected clients = signal<Client[]>([]);
  protected prestations = signal<Prestation[]>([]);
  protected variantes = signal<VariantePrestation[]>([]);
  protected avertissements = signal<Avertissement[]>([]);
  protected erreurCreation = signal('');
  protected envoi = signal(false);
  protected nouveau = { client: null as number | null, prestation: null as number | null, variante: null as number | null,
    debut: '', fin: '', commentaire: '', qualifier: true };

  ngOnInit(): void {
    this.charger();
  }

  charger(): void {
    const du = this.jours()[0];
    const au = this.jours()[6];
    this.chargement.set(true);
    this.rdvApi.lister({ du: isoJour(du), au: isoJour(au), taille: 200 }).subscribe({
      next: p => { this.rdvs.set(p.results); this.chargement.set(false); this.erreur.set(''); },
      error: e => { this.erreur.set(messageErreur(e)); this.chargement.set(false); },
    });
  }

  semaine(delta: number): void {
    this.lundi.set(ajouterJours(this.lundi(), 7 * delta));
    this.jourMobile.set(this.lundi());
    this.charger();
  }

  aujourdhui(): void {
    this.lundi.set(debutSemaine(new Date()));
    this.jourMobile.set(new Date());
    this.charger();
  }

  jourSuivant(delta: number): void {
    const j = ajouterJours(this.jourMobile(), delta);
    this.jourMobile.set(j);
    const lundi = debutSemaine(j);
    if (lundi.getTime() !== this.lundi().getTime()) { this.lundi.set(lundi); this.charger(); }
  }

  rdvsDu(jour: Date): RendezVous[] {
    return this.rdvs().filter(r => memeJour(new Date(r.debut), jour));
  }

  haut(r: RendezVous): number {
    const d = new Date(r.debut);
    const minutes = (d.getHours() - HEURE_DEBUT) * 60 + d.getMinutes();
    return Math.max(0, (minutes / 60) * PX_HEURE);
  }

  taille(r: RendezVous): number {
    const duree = (new Date(r.fin).getTime() - new Date(r.debut).getTime()) / 60000;
    return Math.max(44, (duree / 60) * PX_HEURE);
  }

  estAujourdhui(j: Date): boolean { return memeJour(j, new Date()); }

  ouvrirFormulaire(jour?: Date, heure?: number): void {
    const d = jour ? new Date(jour) : new Date();
    d.setHours(heure ?? 9, 0, 0, 0);
    this.nouveau = { client: null, prestation: null, variante: null, debut: versSaisie(d), fin: '', commentaire: '',
      qualifier: true };
    this.avertissements.set([]);
    this.erreurCreation.set('');
    this.formulaireOuvert.set(true);
    if (!this.clients().length || !this.prestations().length) {
      forkJoin({ c: this.clientsApi.lister({ archive: false }), p: this.prestationsApi.lister({ active: true, archivee: false }) })
        .subscribe({
          next: ({ c, p }) => { this.clients.set(c.results); this.prestations.set(p.results); },
          error: e => this.erreurCreation.set(messageErreur(e)),
        });
    }
  }

  choisirPrestation(): void {
    this.nouveau.variante = null;
    this.variantes.set([]);
    if (this.nouveau.prestation) {
      this.prestationsApi.variantes(this.nouveau.prestation).subscribe(v =>
        this.variantes.set(v.filter(x => x.active && !x.archivee)));
    }
  }

  creer(): void {
    if (!this.nouveau.client || !this.nouveau.debut) {
      this.erreurCreation.set('Choisissez un client et une date de début.');
      return;
    }
    if (!this.nouveau.prestation && !this.nouveau.fin) {
      this.erreurCreation.set('Indiquez une prestation (la durée en découle) ou une heure de fin.');
      return;
    }
    this.envoi.set(true);
    const corps: Record<string, unknown> = {
      client: this.nouveau.client, debut: depuisSaisie(this.nouveau.debut), commentaire: this.nouveau.commentaire,
      qualifier: this.nouveau.qualifier,
    };
    if (this.nouveau.fin) corps['fin'] = depuisSaisie(this.nouveau.fin);
    if (this.nouveau.prestation) {
      corps['prestations'] = [{ prestation: this.nouveau.prestation, variante: this.nouveau.variante }];
    }
    this.rdvApi.creer(corps).subscribe({
      next: r => {
        this.envoi.set(false);
        if (r.avertissements?.length) {
          this.avertissements.set(r.avertissements);
          this.charger();
          return;
        }
        this.router.navigate(['/rdv', r.id]);
      },
      error: e => { this.envoi.set(false); this.erreurCreation.set(messageErreur(e)); },
    });
  }
}

function debutSemaine(d: Date): Date {
  const x = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const decalage = (x.getDay() + 6) % 7;
  return ajouterJours(x, -decalage);
}

function ajouterJours(d: Date, n: number): Date {
  const x = new Date(d);
  x.setDate(x.getDate() + n);
  return x;
}

function memeJour(a: Date, b: Date): boolean {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
}
