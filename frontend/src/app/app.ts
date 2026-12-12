import { Component, ElementRef, HostListener, OnInit, computed, inject, signal, ViewChild } from '@angular/core';
import { NgTemplateOutlet } from '@angular/common';
import { NavigationEnd, Router, RouterOutlet, RouterLink, RouterLinkActive } from '@angular/router';
import { toSignal } from '@angular/core/rxjs-interop';
import { filter, map } from 'rxjs';
import { AideService } from './core/aide.service';
import { lienAide } from './core/modeles';
import { KeycloakService } from './core/keycloak.service';
import { ThemeService } from './core/theme.service';
import { ContexteService } from './core/contexte.service';
import { ProfilService } from './core/profil.service';
import { AccueilService } from './core/accueil.service';
import { PartageComptable } from './core/modeles';

interface NavItem {
  label: string;
  abbr: string;
  path: string;
  exact?: boolean;
}

const MOBILE_CLOSE_ANIM_MS = 220;

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [RouterOutlet, RouterLink, RouterLinkActive, NgTemplateOutlet],
  templateUrl: './app.html',
  styleUrl: './app.scss',
})
export class AppComponent implements OnInit {
  protected kc = inject(KeycloakService);
  protected theme = inject(ThemeService);
  protected ctx = inject(ContexteService);
  protected accueil = inject(AccueilService);
  private profil = inject(ProfilService);
  private router = inject(Router);
  private aide = inject(AideService);
  /** Table écran → ancre d'aide (servie par GET /api/aide/), pour le bouton « ? ». */
  private ecrans = signal<Record<string, string>>({});
  private url = toSignal(this.router.events.pipe(filter(e => e instanceof NavigationEnd), map(e => (e as NavigationEnd).urlAfterRedirects)),
                         { initialValue: this.router.url });
  /** Règle « Aide en contexte » : l'ancre de l'écran courant (le plus long préfixe de route gagne). */
  protected aideEcran = computed(() => {
    const chemin = (this.url() || '/').split(/[?#]/)[0];
    const cle = Object.keys(this.ecrans()).filter(p => chemin === p || chemin.startsWith(p + '/'))
      .sort((x, y) => y.length - x.length)[0];
    return lienAide(cle ? this.ecrans()[cle] : 'les-ecrans-de-l-app#aide');
  });
  /** Professionnels qui m'ont invitée comme comptable (partages actifs). */
  protected invitations = signal<PartageComptable[]>([]);

  collapsed = signal(false);
  mobileOpen = signal(false);
  mobileClosing = signal(false);

  protected noop = (): void => {};
  protected closeMobileFn = (): void => this.closeMobile();

  /** Module factures activé : sinon l'entrée de navigation est masquée (règle des modules inactifs). */
  protected facturesActif = signal(false);
  /** Module stock (actif par défaut) : sinon ses entrées sont masquées. */
  protected stockActif = signal(true);
  protected deplacementsActif = signal(true);
  protected risquesActif = signal(true);
  /** En franchise (ou module TVA désactivé), l'entrée devient « Seuil de franchise » : seul le suivi reste. */
  protected tvaPeriodes = signal(false);

  readonly navItems = computed<NavItem[]>(() => [
    { path: '/aujourdhui',  label: "Aujourd'hui", abbr: 'Au' },
    { path: '/a-traiter',   label: 'À traiter',   abbr: 'ÀT' },
    { path: '/agenda',      label: 'Agenda',      abbr: 'Ag' },
    { path: '/clients',     label: 'Clients',     abbr: 'Cl' },
    { path: '/encaissements', label: 'Encaissements', abbr: 'En' },
    { path: '/rapprochement', label: 'Rapprochement', abbr: 'Ra' },
    { path: '/reservations-payees', label: 'Réservations payées', abbr: 'Rv' },
    ...(this.facturesActif() ? [{ path: '/factures', label: 'Factures', abbr: 'Fa' }] : []),
    { path: '/prestations', label: 'Prestations', abbr: 'Pr' },
    ...(this.stockActif() ? [
      { path: '/stock/articles', label: 'Articles', abbr: 'Ar' },
      { path: '/stock/achats', label: 'Achats', abbr: 'Ac' },
      { path: '/stock/inventaire', label: 'Inventaire', abbr: 'Iv' },
      { path: '/stock/mouvements', label: 'Mouvements de stock', abbr: 'Ms' },
    ] : []),
    ...(this.deplacementsActif() ? [
      { path: '/deplacements/trajets', label: 'Trajets', abbr: 'Tj' },
      { path: '/deplacements/vehicules', label: 'Véhicules', abbr: 'Vé' },
    ] : []),
    ...(this.risquesActif() && !this.ctx.lectureSeule() ? [{ path: '/deplacements/risques', label: 'Risques', abbr: 'Ri' }] : []),
    { path: '/rentabilite', label: 'Rentabilité', abbr: 'Rt' },
    { path: '/tva', label: this.tvaPeriodes() ? 'TVA' : 'Seuil de franchise', abbr: 'TV' },
    { path: '/imports',     label: 'Imports et exports', abbr: 'Im' },
    ...(!this.ctx.lectureSeule() ? [{ path: '/sites', label: 'Mon site internet', abbr: 'Si' }] : []),
    { path: '/reglages',    label: 'Réglages',    abbr: 'Ré' },
    { path: '/aide',        label: 'Aide',        abbr: '?' },
    { path: '/demarrage',   label: 'Démarrage',   abbr: 'Dé' },
    ...(this.ctx.estAdmin ? [{ path: '/admin/listes', label: 'Listes communes', abbr: 'Li' }] : []),
  ]);

  ngOnInit(): void {
    this.profil.mesInvitations().subscribe({
      next: p => this.invitations.set(p.results.filter(x => x.actif && x.email_comptable === this.kc.email.toLowerCase())),
      error: () => {},
    });
    this.accueil.rafraichirCompteur();
    this.aide.accueilEnCache().subscribe({ next: d => this.ecrans.set(d.ecrans), error: () => {} });
    this.profil.lire().subscribe({
      next: p => { this.facturesActif.set(!!p.module_factures_actif); this.stockActif.set(p.modules_actives?.['stock'] !== false);
               this.deplacementsActif.set(p.modules_actives?.['deplacements'] !== false);
               this.risquesActif.set(p.modules_actives?.['risques'] !== false);
               this.tvaPeriodes.set(p.regime_fiscal !== 'franchise_tva' && p.modules_actives?.['tva'] !== false); },
      error: () => {},
    });
  }

  /** Comptable : choisir le professionnel lu (lecture seule), ou revenir à ses propres données. */
  lire(email: string): void {
    this.ctx.lire(email || null);
    window.location.reload();
  }

  @ViewChild('closeBtn') private closeBtnRef?: ElementRef<HTMLButtonElement>;
  @ViewChild('burgerBtn') private burgerBtnRef?: ElementRef<HTMLButtonElement>;

  toggleCollapsed(): void {
    this.collapsed.update(v => !v);
  }

  openMobile(): void {
    this.mobileOpen.set(true);
    this.mobileClosing.set(false);
    document.body.style.overflow = 'hidden';
    setTimeout(() => this.closeBtnRef?.nativeElement.focus());
  }

  closeMobile(): void {
    if (!this.mobileOpen() || this.mobileClosing()) return;
    this.mobileClosing.set(true);
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    setTimeout(() => {
      this.mobileOpen.set(false);
      this.mobileClosing.set(false);
      document.body.style.overflow = '';
      // setTimeout : .shell est encore inerte à cet instant (voir app.html) — sans lui le focus
      // n'est pas rendu au bouton du menu.
      setTimeout(() => this.burgerBtnRef?.nativeElement.focus());
    }, reduced ? 0 : MOBILE_CLOSE_ANIM_MS);
  }

  @HostListener('document:keydown.escape')
  onEscape(): void {
    if (this.mobileOpen()) this.closeMobile();
  }

  /** Passage à ≥ 900 px panneau ouvert (rotation d'une tablette) : le CSS le masque, mais .shell
   *  resterait inerte et le défilement bloqué — page figée. On le ferme, sans animation. */
  @HostListener('window:resize')
  onResize(): void {
    if (this.mobileOpen() && window.matchMedia('(min-width: 900px)').matches) {
      this.mobileOpen.set(false);
      this.mobileClosing.set(false);
      document.body.style.overflow = '';
    }
  }

  get username(): string {
    return this.kc.username || this.kc.email;
  }

  logout(): void {
    this.kc.logout();
  }
}

// Export pour Angular standalone
export { AppComponent as App };
