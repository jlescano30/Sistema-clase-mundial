import { DecimalPipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';

import { ApiService } from '../../core/api.service';
import { RegistroTurno } from '../../core/models';

@Component({
  selector: 'app-captura',
  standalone: true,
  imports: [ReactiveFormsModule, DecimalPipe],
  templateUrl: './captura.component.html',
})
export class CapturaComponent {
  private readonly api = inject(ApiService);
  private readonly fb = inject(NonNullableFormBuilder);
  readonly hoy = new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
  readonly catalogos = toSignal(this.api.catalogos());
  readonly registros = signal<RegistroTurno[]>([]);
  readonly mensaje = signal<{ ok: boolean; texto: string } | null>(null);
  readonly enviando = signal(false);

  readonly form = this.fb.group({
    fecha: [this.hoy, Validators.required],
    turno: ['T1', Validators.required],
    proceso: ['ENGASTE', Validators.required],
    unidades_buenas: [0, [Validators.required, Validators.min(0)]],
    unidades_merma: [0, Validators.min(0)],
    causa_merma: [''],
    personas: [0, Validators.min(0)],
    maquina: [''],
    minutos_paro: [0, Validators.min(0)],
    causa_paro: [''],
    orden_fabricacion: [''],
    comentario: ['', Validators.maxLength(400)],
  });

  constructor() {
    this.cargar();
  }

  cargar(): void {
    this.api.registros(this.form.controls.fecha.value).subscribe(r => this.registros.set(r));
  }

  guardar(): void {
    if (this.form.invalid || this.enviando()) return;
    const v = this.form.getRawValue();
    const vacio = (s: string) => (s.trim() ? s : null);
    this.enviando.set(true);
    this.api.registrar({ ...v, causa_merma: vacio(v.causa_merma), causa_paro: vacio(v.causa_paro), maquina: vacio(v.maquina),
                         orden_fabricacion: vacio(v.orden_fabricacion), comentario: vacio(v.comentario) }).subscribe({
      next: () => {
        this.mensaje.set({ ok: true, texto: 'Guardado ✓' });
        this.form.patchValue({ unidades_buenas: 0, unidades_merma: 0, minutos_paro: 0, causa_merma: '', causa_paro: '', comentario: '', orden_fabricacion: '', maquina: '' });
        this.enviando.set(false);
        this.cargar();
      },
      error: e => {
        this.mensaje.set({ ok: false, texto: 'No se guardó: ' + (e?.error?.detail ? JSON.stringify(e.error.detail) : e.status) });
        this.enviando.set(false);
      },
    });
  }
}
