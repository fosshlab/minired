import type { TipoNodo } from '../api/tipos';
import { useLab } from '../estado/labStore';
import { Icono, NOMBRE_TIPO } from './iconos';
import { usePanel } from '../estado/panelStore';
import type { Herramienta } from '../estado/escenario';
import { tr } from '../i18n';

const HERRAMIENTAS: { id: Herramienta; icono: string; nombre: string; ayuda: string }[] = [
  { id: 'seleccionar', icono: '↖', nombre: tr("Seleccionar"), ayuda: tr("Elegir, mover y conectar (Esc)") },
  { id: 'pdu', icono: '✉', nombre: tr("PDU simple"), ayuda: tr("Clic en el origen y en el destino: envía un ping y lo agrega al escenario") },
  { id: 'pdu-complejo', icono: '✉⚙', nombre: tr("PDU complejo"), ayuda: tr("Clic en el origen y en el destino: elegís protocolo (ICMP, TCP, UDP), puerto y TTL") },
  { id: 'lupa', icono: '🔍', nombre: tr("Lupa"), ayuda: tr("Clic en un equipo: tablas ARP, MAC y de rutas (con la red iniciada)") },
  { id: 'nota', icono: '📝', nombre: tr("Nota"), ayuda: tr("Clic en el lienzo: agrega una nota de texto") },
];

const TIPOS: TipoNodo[] = ['pc', 'switch', 'router', 'servidor'];

export function Paleta() {
  const estado = useLab((s) => s.estadoRed);
  const agregarNodo = useLab((s) => s.agregarNodo);
  const nodos = useLab((s) => s.nodos);
  const { herramienta, setHerramienta } = usePanel();
  const diseno = estado === 'diseño' || estado === 'error';
  return (
    <aside className="paleta" aria-label={tr("Equipos")}>
      <div className="paleta-titulo">{tr("Herramientas")}</div>
      <div className="herramientas" role="radiogroup" aria-label={tr("Herramientas")}>
        {HERRAMIENTAS.map((h) => (
          <button key={h.id} role="radio" aria-checked={herramienta === h.id} aria-label={h.nombre} title={`${h.nombre}: ${h.ayuda}`}
            className={`herramienta${herramienta === h.id ? ' activa' : ''}`} onClick={() => setHerramienta(h.id)}>
            <span aria-hidden="true">{h.icono}</span>
          </button>
        ))}
      </div>
      <div className="paleta-titulo">{tr("Equipos")}</div>
      {TIPOS.map((tipo) => (
        <button key={tipo} className="paleta-item" draggable={diseno} disabled={!diseno}
          title={diseno ? tr("Arrastrá al lienzo o hacé clic") : tr("Detené la red para editar")}
          onDragStart={(e) => { e.dataTransfer.setData('application/minired-nodo', tipo); e.dataTransfer.effectAllowed = 'copy'; }}
          onClick={() => agregarNodo(tipo, 120 + (nodos.length % 5) * 90, 80 + Math.floor(nodos.length / 5) * 110)}>
          <Icono tipo={tipo} tam={34} />
          <span>{NOMBRE_TIPO[tipo]}</span>
        </button>
      ))}
      <p className="paleta-ayuda">
        {diseno ? tr("Para conectar, arrastrá desde el punto verde de un equipo hasta otro.") : tr("Red en marcha: el diseño está bloqueado.")}
      </p>
      <p className="paleta-ayuda">
        {tr("Fondo + arrastrar: elegir varios (Shift/Ctrl+clic suma o quita). Mover la vista: botón derecho o espacio + arrastrar.")}
      </p>
    </aside>
  );
}
