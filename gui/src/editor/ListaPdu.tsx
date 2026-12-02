import { useState } from 'react';
import { useLab } from '../estado/labStore';
import { usePanel } from '../estado/panelStore';
import { dispararPdu, dispararTodos } from './acciones';
import { tipoPdu } from '../estado/escenario';

const ESTADO = {
  exito: { texto: 'Éxito', clase: 'ok' }, fallido: { texto: 'Fallido', clase: 'mal' },
  en_curso: { texto: 'En curso', clase: 'curso' }, error: { texto: 'Error', clase: 'mal' },
} as const;

// Lista de PDU del escenario, como la ventana de abajo a la derecha de Packet Tracer:
// estado de la última vez, origen, destino, tipo, hora, y disparar o borrar cada uno.
export function ListaPdu() {
  const { pdus, nodos, estadoRed, borrarPdu } = useLab();
  const { resultados } = usePanel();
  const [abierta, setAbierta] = useState(true);
  if (!pdus.length) return null;
  const activa = estadoRed === 'activa';
  const nombre = (id: string) => nodos.find((n) => n.id === id)?.nombre ?? id;
  return (
    <div className="lista-pdu" role="region" aria-label="Escenario de PDU">
      <div className="lista-pdu-cabecera">
        <button className="cerrar" onClick={() => setAbierta(!abierta)} aria-expanded={abierta}>{abierta ? '▾' : '▸'}</button>
        <b>Escenario</b> <span className="tenue">({pdus.length} PDU)</span>
        <button className="chico" disabled={!activa} onClick={dispararTodos} title={activa ? '' : 'Iniciá la red'}>Disparar todos</button>
      </div>
      {abierta && (
        <table>
          <thead><tr><th>Disparar</th><th>Último estado</th><th>Origen</th><th>Destino</th><th>Tipo</th><th>Hora</th><th /></tr></thead>
          <tbody>
            {pdus.map((p) => {
              const r = resultados[p.id];
              return (
                <tr key={p.id} title={[r?.detalle, r?.salida].filter(Boolean).join('\n\n') || undefined}>
                  <td><button className="chico" disabled={!activa || r?.estado === 'en_curso'} aria-label={`Disparar ${p.id}`}
                    onClick={() => dispararPdu(p)}>▶</button></td>
                  <td>{r ? <span className={`estado-pdu ${ESTADO[r.estado].clase}`}>{ESTADO[r.estado].texto}</span> : <span className="tenue">—</span>}
                    {r?.detalle && r.estado !== 'exito' ? <div className="detalle-pdu">{r.detalle}</div> : null}</td>
                  <td>{nombre(p.origen)}</td>
                  <td>{nombre(p.destino)}{r?.ip ? <span className="tenue"> ({r.ip})</span> : null}</td>
                  <td className="tipo-pdu">{tipoPdu(p)}</td>
                  <td className="num">{r?.hora ?? ''}</td>
                  <td><button className="cerrar" aria-label={`Borrar ${p.id}`} onClick={() => borrarPdu(p.id)}>✕</button></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </div>
  );
}
