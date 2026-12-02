import { useState } from 'react';
import type { ProtocoloPdu } from '../api/tipos';
import { errorOpcionesPdu, tipoPdu } from '../estado/escenario';
import { useLab } from '../estado/labStore';
import { usePanel } from '../estado/panelStore';
import { dispararPdu } from './acciones';

// Puertos de los servicios que un laboratorio de minired puede tener (y uno que nunca escucha,
// para ver un RST o un "puerto inalcanzable").
const SUGERIDOS: { puerto: number; nombre: string; protocolo: ProtocoloPdu }[] = [
  { puerto: 80, nombre: 'HTTP', protocolo: 'tcp' },
  { puerto: 22, nombre: 'SSH (cerrado)', protocolo: 'tcp' },
  { puerto: 53, nombre: 'DNS', protocolo: 'udp' },
  { puerto: 9, nombre: 'discard (cerrado)', protocolo: 'udp' },
];

const AYUDA: Record<ProtocoloPdu, string> = {
  icmp: 'Echo request. Con un TTL chico, un router del camino lo descarta y avisa con "Time exceeded".',
  tcp: 'Un pedido de conexión (SYN): SYN-ACK si hay un servicio en ese puerto, RST si no, nada si un filtro lo descarta.',
  udp: 'Un datagrama: respuesta si el servicio contesta, ICMP "puerto inalcanzable" si no hay nadie escuchando.',
};

const numero = (v: string) => (v.trim() === '' ? null : Number(v));

// Diálogo del PDU complejo, como el "Create Complex PDU" de Packet Tracer: con origen y destino
// ya elegidos en el lienzo, se completan protocolo, puerto y campos de IP.
export function DialogoPduComplejo() {
  const pduComplejo = usePanel((s) => s.pduComplejo);
  // Cada PDU arranca con el formulario limpio (un TTL que quedó de antes cambia el resultado).
  return pduComplejo ? <Formulario {...pduComplejo} /> : null;
}

function Formulario(pduComplejo: { origen: string; destino: string }) {
  const setPduComplejo = usePanel((s) => s.setPduComplejo);
  const { nodos, agregarPdu, estadoRed, avisar } = useLab();
  const [protocolo, setProtocolo] = useState<ProtocoloPdu>('tcp');
  const [puerto, setPuerto] = useState('80');
  const [ttl, setTtl] = useState('');
  const [tamano, setTamano] = useState('');
  const [cantidad, setCantidad] = useState('1');
  const nombre = (id: string) => nodos.find((n) => n.id === id)?.nombre ?? id;
  const icmp = protocolo === 'icmp';
  const opciones = {
    protocolo,
    puerto: icmp ? null : numero(puerto),
    ttl: numero(ttl),
    tamano: icmp ? numero(tamano) : null,
    cantidad: icmp ? numero(cantidad) ?? 1 : 1,
  };
  const error = errorOpcionesPdu(opciones);
  const cerrar = () => setPduComplejo(null);
  const crear = () => {
    if (error) return;
    const pdu = agregarPdu(pduComplejo.origen, pduComplejo.destino, opciones);
    cerrar();
    if (estadoRed === 'activa') dispararPdu(pdu);
    else avisar(`PDU ${tipoPdu(pdu)} agregado al escenario. Se dispara con la red iniciada.`, 'info');
  };
  return (
    <div className="fondo-modal" onClick={cerrar}>
      <form className="ventana-escritorio dialogo-pdu" role="dialog" aria-label="PDU complejo"
        onClick={(e) => e.stopPropagation()} onSubmit={(e) => { e.preventDefault(); crear(); }}>
        <div className="ventana-cabecera">
          <b>PDU complejo: {nombre(pduComplejo.origen)} → {nombre(pduComplejo.destino)}</b>
          <button type="button" className="cerrar" onClick={cerrar} aria-label="Cerrar PDU complejo">✕</button>
        </div>
        <div className="app-escritorio">
          <div className="fila" role="radiogroup" aria-label="Protocolo">
            {(['icmp', 'tcp', 'udp'] as const).map((p) => (
              <label key={p} className="casilla">
                <input type="radio" checked={protocolo === p} onChange={() => {
                  setProtocolo(p);
                  if (p !== 'icmp') setPuerto(String(SUGERIDOS.find((s) => s.protocolo === p)!.puerto));
                }} /> {p.toUpperCase()}
              </label>
            ))}
          </div>
          <p className="tenue">{AYUDA[protocolo]}</p>
          {!icmp && (
            <>
              <label>Puerto de destino
                <input aria-label="Puerto de destino" inputMode="numeric" value={puerto} onChange={(e) => setPuerto(e.target.value)} />
              </label>
              <div className="fila sugeridos">
                {SUGERIDOS.filter((s) => s.protocolo === protocolo).map((s) => (
                  <button type="button" key={s.puerto} className="chico" onClick={() => setPuerto(String(s.puerto))}>{s.puerto} {s.nombre}</button>
                ))}
              </div>
            </>
          )}
          <label>TTL <span className="tenue">(vacío = el del sistema, 64)</span>
            <input aria-label="TTL" inputMode="numeric" value={ttl} placeholder="64" onChange={(e) => setTtl(e.target.value)} />
          </label>
          {icmp && (
            <div className="fila">
              <label>Tamaño de datos (bytes)
                <input aria-label="Tamaño" inputMode="numeric" value={tamano} placeholder="56" onChange={(e) => setTamano(e.target.value)} />
              </label>
              <label>Cantidad
                <input aria-label="Cantidad" inputMode="numeric" value={cantidad} onChange={(e) => setCantidad(e.target.value)} />
              </label>
            </div>
          )}
          {error && <p className="aviso">{error}</p>}
          <div className="fila">
            <button className="primario" disabled={!!error}>{estadoRed === 'activa' ? 'Crear y enviar' : 'Agregar al escenario'}</button>
            <button type="button" onClick={cerrar}>Cancelar</button>
          </div>
        </div>
      </form>
    </div>
  );
}
