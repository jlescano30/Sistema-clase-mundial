import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { environment } from '../../environments/environment';
import { Catalogos, Monitor, RegistroTurno } from './models';

@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);
  private readonly base = environment.apiUrl;

  monitor(): Observable<Monitor> {
    return this.http.get<Monitor>(`${this.base}/api/monitor`);
  }

  catalogos(): Observable<Catalogos> {
    return this.http.get<Catalogos>(`${this.base}/api/catalogos`);
  }

  registros(fecha: string): Observable<RegistroTurno[]> {
    return this.http.get<RegistroTurno[]>(`${this.base}/api/captura/produccion`, { params: { fecha } });
  }

  registrar(r: RegistroTurno): Observable<{ id: number }> {
    return this.http.post<{ id: number }>(`${this.base}/api/captura/produccion`, r);
  }
}
