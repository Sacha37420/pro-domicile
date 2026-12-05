import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { ContexteService } from '../../core/contexte.service';
import { messageErreur } from '../../core/erreurs';
import { telecharger } from '../../core/imports.service';
import { Achat, Article, Fournisseur, LigneAchat, TAUX_TVA, TauxTva } from '../../core/modeles';
import { StockService } from '../../core/stock.service';
import { EurosPipe } from '../../shared/format';
import { STYLES_PAGES } from '../../shared/styles-pages';

/** Un achat : en-tête, pièce (storage), lignes, validation (entrées de stock, achat figé). */
@Component({
  selector: 'app-achat',
  standalone: true,
  imports: [FormsModule, RouterLink, EurosPipe],
  template: `
<div class="page">
  <p><a routerLink="/stock/achats">← Achats</a></p>
  @if (achat(); as a) {
    <h1>Achat du {{ a.date.split('-').reverse().join('/') }}</h1>
    @if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
    @if (info()) { <p class="success-msg" role="status">{{ info() }}</p> }
    @if (fige()) { <p class="mute">Achat validé : il ne se modifie plus. Une erreur se corrige par une perte, un retour ou un inventaire.</p> }

    <section class="card bloc" aria-labelledby="t-achat">
      <h2 id="t-achat" class="titre-carte">Achat</h2>
      <form class="grille-form" (ngSubmit)="enregistrer()">
        <div class="form-group"><label for="h-date">Date</label>
          <input id="h-date" name="date" type="date" [(ngModel)]="form.date" [disabled]="fige()" /></div>
        <div class="form-group"><label for="h-num">N° de facture fournisseur</label>
          <input id="h-num" name="num" [(ngModel)]="form.numero_facture_fournisseur" [disabled]="fige()" /></div>
        <div class="form-group"><label for="h-fourn">Fournisseur</label>
          <select id="h-fourn" name="fourn" [(ngModel)]="form.fournisseur" [disabled]="fige()">
            <option [ngValue]="null">—</option>
            @for (f of fournisseurs(); track f.id) { <option [ngValue]="f.id">{{ f.nom }} ({{ f.pays }})</option> }
          </select></div>
        <div class="form-group"><label for="h-paye">Payé le</label>
          <input id="h-paye" name="paye" type="date" [(ngModel)]="form.paye_le" [disabled]="fige()" /></div>
        <div class="form-group"><label for="h-piece">Pièce (PDF ou photo, 10 Mo au plus)</label>
          <input id="h-piece" name="piece" type="file" accept="application/pdf,image/jpeg,image/png,image/heic"
                 [disabled]="fige()" (change)="piece = $any($event.target).files?.[0] ?? null" />
          @if (a.a_une_piece) { <button class="btn btn-ghost" type="button" (click)="voirPiece()">Voir la pièce jointe</button> }
        </div>
        @if (!fige() && !ctx.lectureSeule()) { <div class="pleine"><button class="btn btn-secondary" type="submit">Enregistrer</button></div> }
      </form>
    </section>

    <section class="card bloc" aria-labelledby="t-lignes">
      <h2 id="t-lignes" class="titre-carte">Lignes</h2>
      @if (!a.lignes.length) { <p class="empty-msg">Aucune ligne.</p> }
      @else {
        <table>
          <thead><tr><th>Article</th><th>Quantité (unité d'achat)</th><th>Prix unitaire HT</th><th>TVA</th><th>TVA récupérable</th><th>Montant HT</th><th></th></tr></thead>
          <tbody>
            @for (l of a.lignes; track l.id) {
              <tr>
                <td>{{ l.article_nom }}<br /><span class="mute">{{ l.unite_achat }}</span></td>
                @if (fige() || ctx.lectureSeule()) {
                  <td class="mono">{{ nombre(l.quantite_achat) }}</td><td class="mono">{{ l.prix_unitaire_ht | euros }}</td>
                  <td>{{ l.taux_tva }} %</td><td>{{ nombre(l.tva_recuperable_pct) }} %</td>
                } @else {
                  <td><input [attr.aria-label]="'Quantité ' + l.article_nom" inputmode="decimal" [value]="nombre(l.quantite_achat)" (change)="majLigne(l, 'quantite_achat', $any($event.target).value)" /></td>
                  <td><input [attr.aria-label]="'Prix HT ' + l.article_nom" inputmode="decimal" [value]="nombre(l.prix_unitaire_ht)" (change)="majLigne(l, 'prix_unitaire_ht', $any($event.target).value)" /></td>
                  <td><select [attr.aria-label]="'TVA ' + l.article_nom" [value]="l.taux_tva" (change)="majLigne(l, 'taux_tva', $any($event.target).value)">
                    @for (t of taux; track t) { <option [value]="t">{{ t }} %</option> }</select></td>
                  <td><input [attr.aria-label]="'TVA récupérable ' + l.article_nom" inputmode="decimal" [value]="nombre(l.tva_recuperable_pct)" (change)="majLigne(l, 'tva_recuperable_pct', $any($event.target).value)" /></td>
                }
                <td class="mono">{{ l.montant_ht | euros }}</td>
                <td>@if (!fige() && !ctx.lectureSeule()) { <button class="btn btn-ghost" type="button" (click)="retirer(l)">Retirer</button> }</td>
              </tr>
            }
          </tbody>
          <tfoot><tr><th colspan="5">Total HT · TVA · TTC</th><td class="mono" colspan="2">{{ a.total_ht | euros }} · {{ a.total_tva | euros }} · {{ a.total_ttc | euros }}</td></tr></tfoot>
        </table>
      }
      @if (!fige() && !ctx.lectureSeule()) {
        <form class="grille-form ajout" (ngSubmit)="ajouter()">
          <div class="form-group"><label for="l-art">Article</label>
            <select id="l-art" name="art" [(ngModel)]="ligne.article">
              <option [ngValue]="null">— choisir —</option>
              @for (x of articles(); track x.id) { <option [ngValue]="x.id">{{ x.nom }} ({{ x.unite_achat }})</option> }
            </select></div>
          <div class="form-group"><label for="l-q">Quantité (unité d'achat)</label><input id="l-q" name="q" inputmode="decimal" [(ngModel)]="ligne.quantite_achat" /></div>
          <div class="form-group"><label for="l-p">Prix unitaire HT (€)</label><input id="l-p" name="p" inputmode="decimal" [(ngModel)]="ligne.prix_unitaire_ht" /></div>
          <div class="pleine"><button class="btn btn-secondary" type="submit" [disabled]="!ligne.article">Ajouter la ligne</button>
            @if (!articles().length) { <span class="mute"> Créez d'abord vos <a routerLink="/stock/articles">articles</a>.</span> }</div>
        </form>
        <button class="btn btn-primary" type="button" (click)="valider()" [disabled]="!a.lignes.length || envoi()">Valider l'achat (entrée en stock)</button>
        <button class="btn btn-ghost" type="button" (click)="supprimer()">Supprimer le brouillon</button>
      }
    </section>
  } @else if (erreur()) { <p class="error-msg" role="alert">{{ erreur() }}</p> }
</div>`,
  styles: [STYLES_PAGES + `.ajout { margin-top: var(--space-4); }`],
})
export class AchatComponent implements OnInit {
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private api = inject(StockService);
  protected ctx = inject(ContexteService);
  protected achat = signal<Achat | null>(null);
  protected articles = signal<Article[]>([]);
  protected fournisseurs = signal<Fournisseur[]>([]);
  protected erreur = signal('');
  protected info = signal('');
  protected envoi = signal(false);
  protected fige = computed(() => this.achat()?.statut === 'valide');
  protected taux = TAUX_TVA;
  protected form: { date: string; numero_facture_fournisseur: string; fournisseur: number | null; paye_le: string | null } =
    { date: '', numero_facture_fournisseur: '', fournisseur: null, paye_le: null };
  protected piece: File | null = null;
  protected ligne = { article: null as number | null, quantite_achat: '1', prix_unitaire_ht: '' };

  private get id(): number { return Number(this.route.snapshot.paramMap.get('id')); }

  ngOnInit(): void {
    this.charger();
    this.api.articles({ actif: true }).subscribe({ next: p => this.articles.set(p.results), error: () => {} });
    this.api.fournisseurs().subscribe({ next: p => this.fournisseurs.set(p.results), error: () => {} });
  }

  charger(): void {
    this.api.achat(this.id).subscribe({
      next: a => {
        this.achat.set(a);
        this.form = { date: a.date, numero_facture_fournisseur: a.numero_facture_fournisseur, fournisseur: a.fournisseur, paye_le: a.paye_le };
      },
      error: e => this.ko(e),
    });
  }

  private ok(m: string): void { this.info.set(m); this.erreur.set(''); }
  private ko(e: unknown): void { this.erreur.set(messageErreur(e)); this.info.set(''); }
  nombre(v: string): string { return String(Number(v)).replace('.', ','); }
  private dec(v: string): string { return v.replace(',', '.').trim(); }

  enregistrer(): void {
    const corps = { ...this.form, paye_le: this.form.paye_le || null };
    this.api.modifierAchat(this.id, corps, this.piece).subscribe({
      next: a => { this.achat.set(a); this.piece = null; this.ok('Achat enregistré.'); }, error: e => this.ko(e),
    });
  }

  voirPiece(): void {
    this.api.pieceAchat(this.id).subscribe({ next: b => telecharger(b, `achat-${this.id}`), error: e => this.ko(e) });
  }

  ajouter(): void {
    if (!this.ligne.article) return;
    this.api.creerLigneAchat({ achat: this.id, article: this.ligne.article, quantite_achat: this.dec(this.ligne.quantite_achat),
                               prix_unitaire_ht: this.dec(this.ligne.prix_unitaire_ht) }).subscribe({
      next: () => { this.ligne = { article: null, quantite_achat: '1', prix_unitaire_ht: '' }; this.ok('Ligne ajoutée.'); this.charger(); },
      error: e => this.ko(e),
    });
  }

  majLigne(l: LigneAchat, champ: 'quantite_achat' | 'prix_unitaire_ht' | 'taux_tva' | 'tva_recuperable_pct', v: string): void {
    const valeur = champ === 'taux_tva' ? v as TauxTva : this.dec(v);
    this.api.modifierLigneAchat(l.id, { [champ]: valeur }).subscribe({ next: () => this.charger(), error: e => { this.ko(e); this.charger(); } });
  }

  retirer(l: LigneAchat): void {
    this.api.supprimerLigneAchat(l.id).subscribe({ next: () => this.charger(), error: e => this.ko(e) });
  }

  valider(): void {
    if (!window.confirm('Valider cet achat ? Les produits entrent en stock et l’achat ne se modifie plus.')) return;
    this.envoi.set(true);
    this.api.validerAchat(this.id).subscribe({
      next: r => { this.envoi.set(false); this.ok(`Achat validé : ${r.mouvements.length} entrée(s) en stock.`); this.charger(); },
      error: e => { this.envoi.set(false); this.ko(e); },
    });
  }

  supprimer(): void {
    if (!window.confirm('Supprimer ce brouillon d’achat ?')) return;
    this.api.supprimerAchat(this.id).subscribe({ next: () => this.router.navigate(['/stock/achats']), error: e => this.ko(e) });
  }
}
