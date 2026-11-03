/** Contratos de la API (src/scm/api.py). Mantener alineados con las tablas Gold. */

export interface DiaMonitor {
  fecha: string;
  mes: string;
  laborable: boolean;
  meta_dia: number;
  meta_licitacion: number;
  meta_regulares: number;
  eficiencia_plan: number;
  personas_requeridas: number | null;
  personas: number | null;
  asistieron: number | null;
  produccion_real: number | null;
  eficiencia_real: number | null;
  cumplimiento: number | null;
  brecha: number | null;
  brecha_acumulada: number | null;
  meta_acumulada: number;
}

export interface PersonalProceso {
  proceso_scm: string;
  concepto: string;
  fecha_hoy: string;
  asignados_hoy: number;
  presentes_hoy: number | null;
  pct_asistencia: number | null;
  und_persona_dia: number | null;
  meta_dia: number;
  capacidad_hoy: number | null;
  requeridos: number | null;
  faltan: number | null;
  cobertura: number | null;
  nota: string;
}

export interface Pedido {
  pedido: string;
  cliente: string;
  canal: string;
  ordenes: number;
  cant_pedida: number;
  cant_ingresada: number;
  cant_pendiente: number;
  fecha_entrega: string | null;
  condicion: string;
  licitacion_mexico: boolean;
  pct_avance: number | null;
}

export interface Monitor {
  dias: DiaMonitor[];
  personal: PersonalProceso[];
  pedidos: Pedido[];
  generado: string;
}

export interface Catalogos {
  procesos: { id: string; nombre: string }[];
  turnos: { id: string; nombre: string }[];
  causas_merma: string[];
  causas_paro: string[];
  estados_asistencia: string[];
}

export interface RegistroTurno {
  fecha: string;
  turno: string;
  proceso: string;
  unidades_buenas: number;
  unidades_merma: number;
  causa_merma?: string | null;
  personas?: number | null;
  maquina?: string | null;
  minutos_paro: number;
  causa_paro?: string | null;
  orden_fabricacion?: string | null;
  comentario?: string | null;
  usuario?: string;
  ts_registro?: string;
}
