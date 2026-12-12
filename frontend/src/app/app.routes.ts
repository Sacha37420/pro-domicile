import { Routes } from '@angular/router';
import { adminSeulement, demarrageTermine, moduleActif, pasEnLecture } from './core/gardes';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'aujourdhui' },
  { path: 'demarrage', loadComponent: () => import('./pages/demarrage/demarrage.component').then(m => m.DemarrageComponent) },
  {
    path: '',
    canActivateChild: [demarrageTermine],
    children: [
      { path: 'aujourdhui', loadComponent: () => import('./pages/aujourdhui/aujourdhui.component').then(m => m.AujourdhuiComponent) },
      { path: 'aide', loadComponent: () => import('./pages/aide/aide.component').then(m => m.AideComponent) },
      { path: 'aide/:slug', loadComponent: () => import('./pages/aide/article.component').then(m => m.ArticleAideComponent) },
      { path: 'agenda', loadComponent: () => import('./pages/agenda/agenda.component').then(m => m.AgendaComponent) },
      { path: 'rdv/:id', loadComponent: () => import('./pages/rdv/rdv.component').then(m => m.RdvComponent) },
      { path: 'rdv/:id/cloture', loadComponent: () => import('./pages/cloture/cloture.component').then(m => m.ClotureComponent) },
      { path: 'clients', loadComponent: () => import('./pages/clients/clients.component').then(m => m.ClientsComponent) },
      { path: 'clients/:id', loadComponent: () => import('./pages/client/client.component').then(m => m.ClientComponent) },
      { path: 'prestations', loadComponent: () => import('./pages/prestations/prestations.component').then(m => m.PrestationsComponent) },
      { path: 'prestations/:id', loadComponent: () => import('./pages/prestation/prestation.component').then(m => m.PrestationComponent) },
      { path: 'a-traiter', loadComponent: () => import('./pages/a-traiter/a-traiter.component').then(m => m.ATraiterComponent) },
      { path: 'encaissements', loadComponent: () => import('./pages/encaissements/encaissements.component').then(m => m.EncaissementsComponent) },
      { path: 'rapprochement', loadComponent: () => import('./pages/rapprochement/rapprochement.component').then(m => m.RapprochementComponent) },
      { path: 'reservations-payees', loadComponent: () => import('./pages/reservations-payees/reservations-payees.component').then(m => m.ReservationsPayeesComponent) },
      {
        path: 'factures', canActivate: [moduleActif('factures')],
        loadComponent: () => import('./pages/factures/factures.component').then(m => m.FacturesComponent),
      },
      ...[
        { path: 'stock/articles', c: () => import('./pages/stock/articles.component').then(m => m.ArticlesComponent) },
        { path: 'stock/achats', c: () => import('./pages/stock/achats.component').then(m => m.AchatsComponent) },
        { path: 'stock/achats/:id', c: () => import('./pages/stock/achat.component').then(m => m.AchatComponent) },
        { path: 'stock/inventaire', c: () => import('./pages/stock/inventaire.component').then(m => m.InventaireComponent) },
        { path: 'stock/mouvements', c: () => import('./pages/stock/mouvements.component').then(m => m.MouvementsComponent) },
      ].map(r => ({ path: r.path, canActivate: [moduleActif('stock')], loadComponent: r.c })),
      {
        path: 'deplacements/trajets', canActivate: [moduleActif('deplacements')],
        loadComponent: () => import('./pages/deplacements/trajets.component').then(m => m.TrajetsComponent),
      },
      {
        path: 'rentabilite',
        loadComponent: () => import('./pages/rentabilite/rentabilite.component').then(m => m.RentabiliteComponent),
      },
      {
        path: 'tva',
        loadComponent: () => import('./pages/tva/tva.component').then(m => m.TvaComponent),
      },
      {
        path: 'deplacements/risques', canActivate: [moduleActif('risques')],
        loadComponent: () => import('./pages/deplacements/risques.component').then(m => m.RisquesComponent),
      },
      {
        path: 'deplacements/vehicules', canActivate: [moduleActif('deplacements')],
        loadComponent: () => import('./pages/deplacements/vehicules.component').then(m => m.VehiculesComponent),
      },
      { path: 'imports', loadComponent: () => import('./pages/imports/imports.component').then(m => m.ImportsComponent) },
      { path: 'imports/nouveau', loadComponent: () => import('./pages/import-nouveau/import-nouveau.component').then(m => m.ImportNouveauComponent) },
      { path: 'sites', canActivate: [pasEnLecture], loadComponent: () => import('./sites/mes-sites.component').then(m => m.MesSitesComponent) },
      { path: 'sites/connexions', canActivate: [pasEnLecture], loadComponent: () => import('./sites/relier.component').then(m => m.RelierComponent) },
      // Éditeur (GrapesJS) : chargé seulement à l'ouverture d'un site.
      { path: 'sites/:id/editeur', canActivate: [pasEnLecture], loadComponent: () => import('./sites/editeur/editeur.component').then(m => m.EditeurComponent) },
      { path: 'reglages', loadComponent: () => import('./pages/reglages/reglages.component').then(m => m.ReglagesComponent) },
      { path: 'reglages/connexions', loadComponent: () => import('./pages/connexions/connexions.component').then(m => m.ConnexionsComponent) },
      {
        path: 'admin/listes', canActivate: [adminSeulement],
        loadComponent: () => import('./pages/admin-listes/admin-listes.component').then(m => m.AdminListesComponent),
      },
    ],
  },
  { path: '**', redirectTo: 'aujourdhui' },
];
