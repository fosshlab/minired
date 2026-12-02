import { create } from 'zustand';
import type { LuzExtremo, ResultadoPdu } from '../api/tipos';
import type { Herramienta } from './escenario';

// Pestañas del panel inferior: la lista de eventos y una terminal por nodo abierto.
interface EstadoPanel {
  terminales: string[];
  pestana: string;        // 'eventos' o id de nodo
  abrirTerminal: (nodo: string) => void;
  cerrarTerminal: (nodo: string) => void;
  cerrarTodas: () => void;
  setPestana: (p: string) => void;

  // Herramientas del lienzo (como la barra derecha de Packet Tracer).
  herramienta: Herramienta;
  pduOrigen: string | null;                    // PDU simple: primer clic ya hecho
  pduComplejo: { origen: string; destino: string } | null;   // diálogo abierto
  lupa: string | null;                         // nodo inspeccionado
  escritorio: { nodo: string; app: 'ip' | 'web' } | null;
  resultados: Record<string, ResultadoPdu>;    // resultado de cada PDU en esta corrida
  luces: Record<string, LuzExtremo>;           // intf -> estado real
  setHerramienta: (h: Herramienta) => void;
  setPduOrigen: (n: string | null) => void;
  setPduComplejo: (p: EstadoPanel['pduComplejo']) => void;
  setLupa: (n: string | null) => void;
  setEscritorio: (e: EstadoPanel['escritorio']) => void;
  setResultado: (id: string, r: ResultadoPdu) => void;
  limpiarCorrida: () => void;
  setLuces: (l: Record<string, LuzExtremo>) => void;
}

export const usePanel = create<EstadoPanel>((set) => ({
  terminales: [],
  pestana: 'eventos',
  herramienta: 'seleccionar',
  pduOrigen: null,
  pduComplejo: null,
  lupa: null,
  escritorio: null,
  resultados: {},
  luces: {},
  setHerramienta: (herramienta) => set({ herramienta, pduOrigen: null, pduComplejo: null }),
  setPduOrigen: (pduOrigen) => set({ pduOrigen }),
  setPduComplejo: (pduComplejo) => set({ pduComplejo }),
  setLupa: (lupa) => set({ lupa }),
  setEscritorio: (escritorio) => set({ escritorio }),
  setResultado: (id, r) => set((s) => ({ resultados: { ...s.resultados, [id]: r } })),
  limpiarCorrida: () => set({ resultados: {}, luces: {}, lupa: null, escritorio: null }),
  setLuces: (luces) => set({ luces }),
  abrirTerminal: (nodo) => set((s) => ({
    terminales: s.terminales.includes(nodo) ? s.terminales : [...s.terminales, nodo], pestana: nodo,
  })),
  cerrarTerminal: (nodo) => set((s) => ({
    terminales: s.terminales.filter((t) => t !== nodo), pestana: s.pestana === nodo ? 'eventos' : s.pestana,
  })),
  cerrarTodas: () => set({ terminales: [], pestana: 'eventos' }),
  setPestana: (pestana) => set({ pestana }),
}));
