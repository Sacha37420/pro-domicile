import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { RendezVousService, CorpsCloture } from '../../core/rendez-vous.service';
import { PrestationsService } from '../../core/prestations.service';
import { AccueilService } from '../../core/accueil.service';
import { ContexteService } from '../../core/contexte.service';
import { champsEnErreur, messageErreur } from '../../core/erreurs';
import { Article, EcranCloture, LIBELLES_STATUT, MOYENS_MANUELS, Prestation, SortieStock } from '../../core/modeles';
import { StockService } from '../../core/stock.service';
import { ProfilService } from '../../core/profil.service';
import { EurosPipe } from '../../shared/format';

interface CandidatPaiement {
  id: number; date_encaissement: string; montant_brut: string; reste_a_affecter: string; moyen: string; nature: string;
  payeur_nom: string; libelle: string;
}
interface BonUtilisable { id: number; code: string; beneficiaire_nom: string; acheteur_nom: string; solde: string; valable_jusqu_au: string; }
interface LigneSaisie { id?: number; prestation: number; nom: string; quantite: number; remise: string; prix: string; }

const ETAPES = ['Prestations faites', 'Produits consommés', 'Paiement', 'Récapitulatif'];
/** Étape à laquelle revenir selon le champ en erreur renvoyé par l'API. */
const ETAPE_DU_CHAMP: Record<string, number> = { lignes: 0, prestation: 0, variante: 0, remise: 0, quantite: 0,
  sorties_stock: 1, paiement: 2, bons: 2 };

/** Pipeline « clôturer » : Valider à l'étape 4 → POST /api/rdv/{id}/cloturer/ → RDV clôturé,
 *  reste à payer, compteur À traiter → retour à Aujourd'hui ; erreur : message lisible et
 *  l'assistant reste (ou revient) à l'étape fautive. */
@Component({
  selector: 'app-cloture',
  standalone: true,
  imports: [FormsModule, RouterLink, EurosPipe],
  templateUrl: './cloture.component.html',
  styleUrl: './cloture.component.scss',
})
export class ClotureComponent implements OnInit {
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private api = inject(RendezVousService);
  private prestationsApi = inject(PrestationsService);
  private accueil = inject(AccueilService);
  protected ctx = inject(ContexteService);
  private profil = inject(ProfilService);
  private stockApi = inject(StockService);
  protected Math = Math;
  protected moyens = MOYENS_MANUELS;
  protected modePaiement: 'aucun' | 'saisir' | 'rattacher' = 'aucun';
  protected paiement: { moyen: string; montant: string; candidat: number | null } = { moyen: 'especes', montant: '', candidat: null };
  protected facturer = false;
  protected facturesActif = signal(false);
  protected candidats = computed(() => (this.ecran()?.paiements_candidats ?? []) as CandidatPaiement[]);

  protected etapes = ETAPES;
  protected etape = signal(0);
  protected ecran = signal<EcranCloture | null>(null);
  protected codeCopie = signal('');

  /** Le client met ce code dans le libellé de son virement ou de son paiement : il s'affecte seul. */
  copierCode(code: string): void {
    navigator.clipboard?.writeText(code).then(() => this.codeCopie.set('Code copié.'),
                                              () => this.codeCopie.set(`Code : ${code}`));
  }
  protected lignes = signal<LigneSaisie[]>([]);
  protected prestations = signal<Prestation[]>([]);
  protected ajout: number | null = null;
  protected erreur = signal('');
  protected envoi = signal(false);
  protected libelleStatut = LIBELLES_STATUT;
  protected total = computed(() => this.lignes().reduce(
    (s, l) => s + Math.max(0, Number(l.prix) * (l.quantite || 0) - Number(l.remise || 0)), 0));
  /** Déjà réglé pour ce RDV avant la clôture : avance ET paiements déjà affectés hors avance, déduits
   *  des chiffres du serveur (montant attendu − reste à payer), jamais moins que l'avance payée. */
  protected dejaPaye = computed(() => {
    const e = this.ecran();
    if (!e) return 0;
    return Math.max(Number(e.avance_payee ?? 0), Number(e.montant_attendu_ttc ?? 0) - Number(e.reste_a_payer ?? 0));
  });
  protected bonsDispo = computed(() => (this.ecran()?.bons ?? []) as BonUtilisable[]);
  protected bon = signal<{ id: number | null; montant: string }>({ id: null, montant: '' });
  /** Bon cadeau utilisé : moyen de paiement du RDV (pas un encaissement), jamais plus que son solde. */
  protected montantBon = computed(() => {
    const b = this.bon();
    const choisi = this.bonsDispo().find(x => x.id === b.id);
    if (!choisi) return 0;
    const avantBon = Math.max(0, this.total() - this.dejaPaye());
    return b.montant ? Number(b.montant.replace(',', '.')) || 0 : Math.min(Number(choisi.solde), avantBon);
  });
  /** Sorties de stock : proposées par le serveur ; envoyées seulement si l'utilisateur les a corrigées
   *  (sinon le serveur les recalcule sur les prestations définitives). */
  protected sorties = signal<SortieStock[]>([]);
  protected sortiesModifiees = false;
  protected stockActif = signal(true);
  protected articles = signal<Article[]>([]);
  protected ajoutProduit: number | null = null;
  protected reste = computed(() => Math.max(0, this.total() - this.dejaPaye() - this.montantBon()));

  protected get id(): number { return Number(this.route.snapshot.paramMap.get('id')); }

  ngOnInit(): void {
    this.api.ecranCloture(this.id).subscribe({
      next: e => {
        this.ecran.set(e);
        this.sorties.set((e.sorties_stock ?? []) as SortieStock[]);
        this.lignes.set(e.lignes.map(l => ({
          id: l.id, prestation: l.prestation, quantite: l.quantite, remise: l.remise, prix: l.prix_unitaire_ttc,
          nom: l.prestation_nom + (l.variante_libelle ? ` — ${l.variante_libelle}` : ''),
        })));
      },
      error: e => this.erreur.set(messageErreur(e)),
    });
    this.prestationsApi.lister({ active: true, archivee: false }).subscribe(p => this.prestations.set(p.results));
    this.profil.lire().subscribe({
      next: p => { this.facturesActif.set(!!p.module_factures_actif); this.stockActif.set(p.modules_actives?.['stock'] !== false); },
      error: () => {},
    });
    this.stockApi.articles({ actif: true }).subscribe({ next: p => this.articles.set(p.results), error: () => {} });
  }

  majSortie(i: number, v: string): void {
    this.sortiesModifiees = true;
    this.sorties.update(ss => ss.map((s, j) => j === i ? { ...s, quantite: v } : s));
  }
  retirerSortie(i: number): void {
    this.sortiesModifiees = true;
    this.sorties.update(ss => ss.filter((_, j) => j !== i));
  }
  ajouterSortie(): void {
    const a = this.articles().find(x => x.id === this.ajoutProduit);
    if (!a) return;
    this.sortiesModifiees = true;
    if (!this.sorties().some(s => s.article === a.id)) {
      this.sorties.update(ss => [...ss, { article: a.id, article_nom: a.nom, unite_usage: a.unite_usage, quantite: '1' }]);
    }
    this.ajoutProduit = null;
  }

  /** Montant payé dans le geste de clôture (pour le récapitulatif). */
  protected payeMaintenant(): number {
    if (this.modePaiement === 'saisir') return Number((this.paiement.montant || this.reste().toFixed(2)).replace(',', '.')) || 0;
    if (this.modePaiement === 'rattacher') {
      const c = this.candidats().find(x => x.id === this.paiement.candidat);
      return c ? Math.min(Number(c.reste_a_affecter), this.reste()) : 0;
    }
    return 0;
  }

  private corpsPaiement(): unknown {
    if (this.modePaiement === 'saisir') {
      return { moyen: this.paiement.moyen, montant_brut: (this.paiement.montant || this.reste().toFixed(2)).replace(',', '.') };
    }
    if (this.modePaiement === 'rattacher' && this.paiement.candidat) return { id: this.paiement.candidat };
    return null;
  }

  choisirBon(id: number | null): void { this.bon.set({ id, montant: '' }); }
  montantDuBon(v: string): void { this.bon.update(b => ({ ...b, montant: v })); }

  ajouterLigne(): void {
    const p = this.prestations().find(x => x.id === this.ajout);
    if (!p) return;
    this.lignes.update(ls => [...ls, { prestation: p.id, nom: p.nom, quantite: 1, remise: '0', prix: p.prix_ttc }]);
    this.ajout = null;
  }

  retirer(i: number): void {
    this.lignes.update(ls => ls.filter((_, j) => j !== i));
  }

  maj(i: number, champ: 'quantite' | 'remise', valeur: string): void {
    this.lignes.update(ls => ls.map((l, j) => j === i ? { ...l, [champ]: champ === 'quantite' ? Number(valeur) : valeur } : l));
  }

  aller(n: number): void {
    if (n === 1 && !this.lignes().length) {
      this.erreur.set('Indiquez au moins une prestation faite.');
      return;
    }
    if (n === 3 && this.bon().id) {
      const b = this.bonsDispo().find(x => x.id === this.bon().id);
      if (b && this.montantBon() > Number(b.solde)) {
        this.erreur.set(`Le bon ${b.code} n’a plus que ${b.solde} € : réduisez le montant utilisé.`);
        return;
      }
    }
    if (n === 3 && this.modePaiement === 'rattacher' && !this.paiement.candidat) {
      this.erreur.set('Choisissez le paiement à rattacher, ou « Pas de paiement maintenant ».');
      return;
    }
    if (n === 3 && this.modePaiement === 'saisir' && !(this.payeMaintenant() > 0)) {
      this.erreur.set('Indiquez le montant reçu (par exemple 45,00).');
      return;
    }
    this.erreur.set('');
    this.etape.set(n);
  }

  valider(): void {
    const corps: CorpsCloture = {
      lignes: this.lignes().map(l => l.id
        ? { id: l.id, quantite: l.quantite, remise: l.remise || '0' }
        : { prestation: l.prestation, quantite: l.quantite, remise: l.remise || '0' }),
      sorties_stock: this.sortiesModifiees
        ? this.sorties().map(x => ({ article: x.article, quantite: String(x.quantite).replace(',', '.').trim() || '0' }))
        : null,
      bons: this.bon().id ? [{ bon: this.bon().id, montant: this.montantBon().toFixed(2) }] : [],
      paiement: this.corpsPaiement(),
      facturer: this.facturesActif() && this.facturer,
    };
    this.envoi.set(true);
    this.erreur.set('');
    this.api.cloturer(this.id, corps).subscribe({
      next: () => {
        this.envoi.set(false);
        this.accueil.rafraichirCompteur();
        this.router.navigate(['/aujourdhui']);
      },
      error: e => {
        this.envoi.set(false);
        this.erreur.set(messageErreur(e));
        const etapes = champsEnErreur(e).map(c => ETAPE_DU_CHAMP[c]).filter(n => n !== undefined);
        if (etapes.length) this.etape.set(Math.min(...etapes));
      },
    });
  }
}
