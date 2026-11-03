import { Routes } from '@angular/router';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'monitor' },
  { path: 'monitor', title: 'Monitor diario', loadComponent: () => import('./features/monitor/monitor.component').then(m => m.MonitorComponent) },
  { path: 'captura', title: 'Registrar turno', loadComponent: () => import('./features/captura/captura.component').then(m => m.CapturaComponent) },
  { path: '**', redirectTo: 'monitor' },
];
