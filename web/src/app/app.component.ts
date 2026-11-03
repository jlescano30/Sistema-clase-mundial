import { Component } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [RouterOutlet, RouterLink, RouterLinkActive],
  template: `
    <header class="hero">
      <div class="wrap top">
        <div>
          <h1>Sistema de Producción Clase Mundial</h1>
          <small>Torre de Control · Licitación México</small>
        </div>
        <nav>
          <a routerLink="/monitor" routerLinkActive="on">Monitor</a>
          <a routerLink="/captura" routerLinkActive="on">Registrar turno</a>
        </nav>
      </div>
    </header>
    <main class="wrap"><router-outlet /></main>
  `,
})
export class AppComponent {}
