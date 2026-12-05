import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { HttpErrorResponse } from '@angular/common/http';
import { ClientsService } from '../../core/clients.service';
import { RendezVousService } from '../../core/rendez-vous.service';
import { ProfilService } from '../../core/profil.service';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { AdresseClient, BADGE_STATUT, Client, FicheSante, LIBELLES_STATUT, RendezVous, SyntheseClient } from '../../core/modeles';
import { DateHeurePipe, EurosPipe } from '../../shared/format';

@Component({
  selector: 'app-client',
  standalone: true,
  imports: [FormsModule, RouterLink, DateHeurePipe, EurosPipe],
  templateUrl: './client.component.html',
  styleUrl: './client.component.scss',
})
export class ClientComponent implements OnInit {
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private api = inject(ClientsService);
  private rdvApi = inject(RendezVousService);
  private profilApi = inject(ProfilService);
  protected ctx = inject(ContexteService);

  protected client = signal<Client | null>(null);
  protected adresses = signal<AdresseClient[]>([]);
  protected rdvs = signal<RendezVous[]>([]);
  protected synthese = signal<SyntheseClient | null>(null);
  protected santePossible = signal(false);
  protected fiche: FicheSante = { contre_indications: '', allergies: '', consentement_explicite: false };
  protected erreur = signal('');
  protected info = signal('');
  protected form: Partial<Client> = {};
  protected nouvelleAdresse = { libelle: '', adresse: '', code_postal: '', ville: '', instructions_acces: '', par_defaut: false };
  protected libelle = LIBELLES_STATUT;
  protected badge = BADGE_STATUT;

  private get id(): number { return Number(this.route.snapshot.paramMap.get('id')); }

  ngOnInit(): void {
    this.api.lire(this.id).subscribe({
      next: c => { this.client.set(c); this.form = { ...c }; },
      error: e => this.erreur.set(messageErreur(e)),
    });
    this.chargerAdresses();
    this.api.synthese(this.id).subscribe({ next: s => this.synthese.set(s), error: () => {} });
    this.rdvApi.lister({ client: this.id, taille: 100 }).subscribe({ next: p => this.rdvs.set(p.results), error: () => {} });
    if (!this.ctx.lectureSeule()) {
      // La fiche santé n'existe que si un métier du profil la prévoit ; le comptable n'y a jamais accès.
      this.profilApi.lire().subscribe({
        next: p => {
          this.santePossible.set(!!p.donnees_sante_possibles);
          if (p.donnees_sante_possibles) {
            this.api.ficheSante(this.id).subscribe({
              next: f => (this.fiche = f),
              error: (e: unknown) => { if (!(e instanceof HttpErrorResponse && e.status === 404)) this.erreur.set(messageErreur(e)); },
            });
          }
        },
        error: () => {},
      });
    }
  }

  private chargerAdresses(): void {
    this.api.adresses(this.id).subscribe({ next: a => this.adresses.set(a), error: e => this.erreur.set(messageErreur(e)) });
  }

  private ok(message: string): void { this.info.set(message); this.erreur.set(''); }
  private ko(e: unknown): void { this.erreur.set(messageErreur(e)); this.info.set(''); }

  enregistrer(): void {
    const { nom, prenom, telephone, email, notes, source, archive } = this.form;
    this.api.modifier(this.id, { nom, prenom, telephone, email, notes, source, archive }).subscribe({
      next: c => { this.client.set(c); this.ok('Client enregistré.'); },
      error: e => this.ko(e),
    });
  }

  consentir(): void {
    this.api.modifier(this.id, { consentement_rgpd: new Date().toISOString() }).subscribe({
      next: c => { this.client.set(c); this.form = { ...c }; this.ok('Consentement enregistré.'); },
      error: e => this.ko(e),
    });
  }

  supprimer(): void {
    if (!window.confirm('Supprimer ce client ? (impossible s\'il a des rendez-vous : archivez-le plutôt)')) return;
    this.api.supprimer(this.id).subscribe({ next: () => this.router.navigate(['/clients']), error: e => this.ko(e) });
  }

  ajouterAdresse(): void {
    this.api.ajouterAdresse(this.id, this.nouvelleAdresse).subscribe({
      next: () => {
        this.nouvelleAdresse = { libelle: '', adresse: '', code_postal: '', ville: '', instructions_acces: '', par_defaut: false };
        this.chargerAdresses();
        this.ok('Adresse ajoutée.');
      },
      error: e => this.ko(e),
    });
  }

  parDefaut(a: AdresseClient): void {
    this.api.modifierAdresse(a.id, { par_defaut: true }).subscribe({ next: () => this.chargerAdresses(), error: e => this.ko(e) });
  }

  supprimerAdresse(a: AdresseClient): void {
    if (!window.confirm('Supprimer cette adresse ?')) return;
    this.api.supprimerAdresse(a.id).subscribe({ next: () => this.chargerAdresses(), error: e => this.ko(e) });
  }

  enregistrerFiche(): void {
    const { contre_indications, allergies, consentement_explicite } = this.fiche;
    this.api.enregistrerFicheSante(this.id, { contre_indications, allergies, consentement_explicite }).subscribe({
      next: f => { this.fiche = f; this.ok('Fiche santé enregistrée.'); },
      error: e => this.ko(e),
    });
  }
}
