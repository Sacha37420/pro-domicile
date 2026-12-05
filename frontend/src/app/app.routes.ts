import { Routes } from '@angular/router';
import { adminSeulement, demarrageTermine } from './core/gardes';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'aujourdhui' },
  { path: 'demarrage', loadComponent: () => import('./pages/demarrage/demarrage.component').then(m => m.DemarrageComponent) },
  {
    path: '',
    canActivateChild: [demarrageTermine],
    children: [
      { path: 'aujourdhui', loadComponent: () => import('./pages/aujourdhui/aujourdhui.component').then(m => m.AujourdhuiComponent) },
      { path: 'agenda', loadComponent: () => import('./pages/agenda/agenda.component').then(m => m.AgendaComponent) },
      { path: 'rdv/:id', loadComponent: () => import('./pages/rdv/rdv.component').then(m => m.RdvComponent) },
      { path: 'rdv/:id/cloture', loadComponent: () => import('./pages/cloture/cloture.component').then(m => m.ClotureComponent) },
      { path: 'clients', loadComponent: () => import('./pages/clients/clients.component').then(m => m.ClientsComponent) },
      { path: 'clients/:id', loadComponent: () => import('./pages/client/client.component').then(m => m.ClientComponent) },
      { path: 'prestations', loadComponent: () => import('./pages/prestations/prestations.component').then(m => m.PrestationsComponent) },
      { path: 'prestations/:id', loadComponent: () => import('./pages/prestation/prestation.component').then(m => m.PrestationComponent) },
      { path: 'reglages', loadComponent: () => import('./pages/reglages/reglages.component').then(m => m.ReglagesComponent) },
      {
        path: 'admin/listes', canActivate: [adminSeulement],
        loadComponent: () => import('./pages/admin-listes/admin-listes.component').then(m => m.AdminListesComponent),
      },
    ],
  },
  { path: '**', redirectTo: 'aujourdhui' },
];
