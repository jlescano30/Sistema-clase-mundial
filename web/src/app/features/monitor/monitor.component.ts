import { DecimalPipe, PercentPipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { catchError, of } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { DiaMonitor, Monitor } from '../../core/models';

const MESES: Record<string, string> = { '2026-11': 'Noviembre 2026', '2026-12': 'Diciembre 2026', '2027-01': 'Enero 2027 (1–5)' };
const DOW = ['dom', 'lun', 'mar', 'mié', 'jue', 'vie', 'sáb'];

@Component({
  selector: 'app-monitor',
  standalone: true,
  imports: [DecimalPipe, PercentPipe],
  templateUrl: './monitor.component.html',
})
export class MonitorComponent {
  private readonly api = inject(ApiService);
  readonly error = signal(false);
  readonly data = toSignal<Monitor | null>(this.api.monitor().pipe(catchError(() => { this.error.set(true); return of(null); })), { initialValue: null });

  readonly filtro = signal('');
  readonly canal = signal('');
  readonly soloMexico = signal(false);
  readonly hoy = new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 10);

  readonly personal = computed(() => this.data()?.personal ?? []);
  readonly fechaHoy = computed(() => String(this.personal().at(0)?.fecha_hoy ?? '').slice(0, 10));
  readonly totales = computed(() => {
    const p = this.personal();
    const suma = (k: 'asignados_hoy' | 'presentes_hoy' | 'requeridos') => p.reduce((s, x) => s + (Number(x[k]) || 0), 0);
    return { asignados: suma('asignados_hoy'), presentes: suma('presentes_hoy'), requeridos: suma('requeridos'),
             faltan: p.reduce((s, x) => s + Math.max(0, Number(x.faltan) || 0), 0) };
  });

  /** Días agrupados por mes para la matriz. */
  readonly meses = computed(() => {
    const grupos: { mes: string; nombre: string; dias: (DiaMonitor & { dow: string })[] }[] = [];
    for (const d of this.data()?.dias ?? []) {
      const fecha = String(d.fecha).slice(0, 10);
      const mes = fecha.slice(0, 7);
      let g = grupos.find(x => x.mes === mes);
      if (!g) grupos.push(g = { mes, nombre: MESES[mes] ?? mes, dias: [] });
      g.dias.push({ ...d, fecha, dow: DOW[new Date(fecha + 'T00:00').getDay()] });
    }
    return grupos;
  });

  readonly metaHoy = computed(() => (this.data()?.dias ?? []).find(d => String(d.fecha) >= this.hoy && d.laborable));
  readonly ultimoReal = computed(() => [...(this.data()?.dias ?? [])].reverse().find(d => d.produccion_real != null));

  readonly canales = computed(() => [...new Set((this.data()?.pedidos ?? []).map(p => p.canal).filter(Boolean))].sort());
  readonly pedidos = computed(() => {
    const q = this.filtro().toLowerCase();
    return (this.data()?.pedidos ?? []).filter(p =>
      (!q || (p.pedido + p.cliente).toLowerCase().includes(q)) && (!this.canal() || p.canal === this.canal()) && (!this.soloMexico() || p.licitacion_mexico));
  });
  readonly pendientePedidos = computed(() => this.pedidos().reduce((s, p) => s + (p.cant_pendiente || 0), 0));

  nivel(v: number | null | undefined): 'ok' | 'warn' | 'bad' | 'na' {
    if (v == null) return 'na';
    return v >= 1 ? 'ok' : v >= 0.85 ? 'warn' : 'bad';
  }

  valor(e: Event): string {
    return (e.target as HTMLInputElement).value;
  }
}
