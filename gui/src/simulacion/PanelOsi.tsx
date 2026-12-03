import { useEffect, useState } from 'react';
import { api, ErrorApi } from '../api/cliente';
import type { CapaOsi, Decision, Fuente, Observacion, VistaOsi } from '../api/tipos';
import { useLab } from '../estado/labStore';
import { useSimulacion } from '../estado/simulacionStore';
import { etiquetaSimple, nombresDe } from './simple';
import { tr } from '../i18n';

// Ventana del PDU del modo simple, como la de Packet Tracer: pestaña "Modelo OSI" con las capas de
// entrada y de salida del dispositivo y las decisiones explicadas, y pestaña de detalle de la PDU.
// Todo sale del tráfico real capturado; cada decisión dice de dónde se sabe.

const CAPAS = [7, 6, 5, 4, 3, 2, 1];
const NOMBRE_CAPA: Record<number, string> = {
  7: tr("Aplicación"), 6: tr("Presentación"), 5: tr("Sesión"), 4: tr("Transporte"), 3: tr("Red"), 2: tr("Enlace"), 1: tr("Física"),
};
export const FUENTE: Record<Fuente, { texto: string; ayuda: string }> = {
  observado: { texto: tr("observado"), ayuda: tr("Está en la captura: se vio pasar.") },
  configuracion: { texto: tr("configuración"), ayuda: tr("Lo declara el laboratorio (VLAN, ACL, servicios).") },
  estado: { texto: tr("estado"), ayuda: tr("Leído del equipo al iniciar o detener la captura (tabla de rutas, tabla MAC).") },
  inferido: { texto: tr("inferido"), ayuda: tr("Lo implica el funcionamiento estándar; no se puede leer en ese instante.") },
};
const RESULTADO: Record<VistaOsi['resultado'], string> = {
  inundado: tr("Inunda"), reenviado: tr("Reenvía"), traducido: tr("Traduce (NAT) y reenvía"), entregado: tr("Lo recibe"),
  respondido: tr("Lo recibe y responde"), descartado: tr("Descarta"), sin_salida: tr("No se observó salida"),
};

const cache = new Map<string, VistaOsi>();

function TablaCapas({ entrada, salida, tituloEntrada, tituloSalida }: {
  entrada: CapaOsi[] | null; salida: CapaOsi[] | null; tituloEntrada: string; tituloSalida: string;
}) {
  const celda = (capas: CapaOsi[] | null, n: number) => {
    const c = (capas ?? []).filter((x) => x.capa === n);
    return c.length ? c.map((x) => <div key={x.nombre}><b>{x.nombre}</b> {x.texto}</div>) : <span className="tenue">—</span>;
  };
  return (
    <table className="tabla-osi">
      <thead><tr><th>{tr("Capa")}</th><th>{tituloEntrada}</th><th>{tituloSalida}</th></tr></thead>
      <tbody>
        {CAPAS.map((n) => (
          <tr key={n} className={(entrada ?? []).some((x) => x.capa === n) || (salida ?? []).some((x) => x.capa === n) ? '' : 'vacia'}>
            <td className="capa-n">{n} {NOMBRE_CAPA[n]}</td>
            <td>{entrada ? celda(entrada, n) : <span className="tenue">—</span>}</td>
            <td>{salida ? celda(salida, n) : <span className="tenue">—</span>}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Decisiones({ lista }: { lista: Decision[] }) {
  return (
    <ol className="decisiones">
      {lista.map((d) => (
        <li key={d.n}>
          <span className="capa-chip">{tr("Capa")} {d.capa}</span> {d.texto}{' '}
          <span className={`fuente fuente-${d.fuente}`} title={FUENTE[d.fuente].ayuda}>{FUENTE[d.fuente].texto}</span>
        </li>
      ))}
    </ol>
  );
}

function Campos({ o }: { o: Observacion | undefined }) {
  if (!o) return <p className="tenue">—</p>;
  const r = o.resumen;
  const filas: [string, string][] = [];
  if (r.eth) filas.push(['Ethernet', tr("origen {0} · destino {1} · tipo {2}", r.eth.src, r.eth.dst, r.eth.tipo)]);
  if (r.vlan) filas.push(['802.1Q', tr("VLAN {0} · prioridad {1}", r.vlan.id, r.vlan.pcp)]);
  if (r.arp) filas.push(['ARP', tr("{0} · MAC origen {1} · IP origen {2} · MAC buscada {3} · IP buscada {4}", r.arp.op === 1 ? tr("solicitud") : tr("respuesta"), r.arp.sha, r.arp.spa, r.arp.tha, r.arp.tpa)]);
  if (r.ip) filas.push(['IPv4', tr("origen {0} · destino {1} · TTL {2} · protocolo {3} · id {4}", r.ip.src, r.ip.dst, r.ip.ttl, r.ip.proto, r.ip.id)]);
  if (r.icmp) filas.push(['ICMP', tr("tipo {0} · código {1}{2}", r.icmp.tipo, r.icmp.codigo, r.icmp.seq !== undefined ? tr(" · id {0} · secuencia {1}", r.icmp.ident, r.icmp.seq) : '')]);
  if (r.udp) filas.push(['UDP', tr("puerto origen {0} · puerto destino {1}", r.udp.sport, r.udp.dport)]);
  if (r.tcp) filas.push(['TCP', tr("puerto origen {0} · puerto destino {1} · banderas {2}", r.tcp.sport, r.tcp.dport, r.tcp.banderas)]);
  if (r.dhcp) filas.push(['DHCP', tr("tipo {0} · xid {1} · IP {2} · cliente {3}", r.dhcp.tipo, r.dhcp.xid, r.dhcp.yiaddr, r.dhcp.chaddr)]);
  if (r.dns) filas.push(['DNS', `${r.dns.respuesta ? tr("respuesta") : tr("consulta")} ${r.dns.nombre ?? ''}${r.dns.respuestas?.length ? ' → ' + r.dns.respuestas.join(', ') : ''}`]);
  if (r.http) filas.push(['HTTP', r.http.linea]);
  return <dl className="campos-pdu">{filas.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>;
}

export function PanelOsi() {
  const seleccion = useSimulacion((s) => s.seleccion);
  const observaciones = useSimulacion((s) => s.observaciones);
  const { elegir, setVista } = useSimulacion();
  const { nodos, enlaces } = useLab();
  const [vista, setDatos] = useState<VistaOsi | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pestana, setPestana] = useState<'osi' | 'pdu'>('osi');
  const [salida, setSalida] = useState(0);
  const [verOrigen, setVerOrigen] = useState(false);

  useEffect(() => {
    if (!seleccion) return;
    let vigente = true;
    setError(null);
    setSalida(0);
    setVerOrigen(false);
    const guardada = cache.get(seleccion);
    if (guardada) { setDatos(guardada); return; }
    setDatos(null);
    api.get<VistaOsi>(`/api/captura/observaciones/${seleccion}/osi`)
      .then((d) => { if (!vigente) return; if (!useLab.getState().captura?.activa) cache.set(seleccion, d); setDatos(d); })
      .catch((e) => vigente && setError(e instanceof ErrorApi ? e.message : String(e)));
    return () => { vigente = false; };
  }, [seleccion]);

  const obs = observaciones.find((o) => o.id === seleccion);
  if (!seleccion || !obs) return null;
  const nombres = nombresDe({ version: 1, nodos, enlaces }, observaciones);
  const actual = vista?.salidas[salida];
  const hijo = actual ? observaciones.find((o) => o.id === actual.obs) : undefined;
  return (
    <div className="panel-osi">
      <div className="capas-cabecera">
        <h3>{vista ? <>{tr("En")} <b>{vista.nombre}</b> <span className="tenue">{tr("(llega desde")} {vista.desde_nombre})</span></> : tr("Paquete")}</h3>
        <button className="cerrar" onClick={() => elegir(null)} aria-label={tr("Cerrar detalle")}>✕</button>
      </div>
      <p className="etiqueta-pdu">{etiquetaSimple(obs, nombres)} <span className="tenue">{tr("· paquete")} {obs.paquete}</span></p>
      <nav className="pestanas-osi" role="tablist">
        <button role="tab" aria-selected={pestana === 'osi'} className={pestana === 'osi' ? 'activa' : ''} onClick={() => setPestana('osi')}>{tr("Modelo OSI")}</button>
        <button role="tab" aria-selected={pestana === 'pdu'} className={pestana === 'pdu' ? 'activa' : ''} onClick={() => setPestana('pdu')}>{tr("Detalle de la PDU")}</button>
      </nav>
      {error && <p className="aviso">{error}</p>}
      {!vista && !error && <p className="tenue">{tr("Interpretando la captura…")}</p>}
      {vista && pestana === 'osi' && !verOrigen && (
        <>
          {vista.salidas.length > 1 && (
            <div className="fila salidas">
              {tr("Salida por:")}
              {vista.salidas.map((s, i) => (
                <button key={s.obs} className={i === salida ? 'activo' : ''} onClick={() => setSalida(i)}>{s.intf} → {s.hacia_nombre}</button>
              ))}
            </div>
          )}
          <TablaCapas entrada={vista.entrada} salida={actual?.capas ?? null}
            tituloEntrada={tr("Capas de entrada")} tituloSalida={actual ? tr("Capas de salida") : tr("Capas de salida (no sale)")} />
          <p className={`resultado resultado-${vista.resultado}`}>{RESULTADO[vista.resultado]}</p>
          <Decisiones lista={vista.decisiones} />
          <div className="fila navegar">
            {vista.origen && <button onClick={() => setVerOrigen(true)}>{tr("◀ Dónde nace:")} {vista.origen.nombre}</button>}
            {vista.salidas.map((s) => (
              <button key={s.obs} onClick={() => elegir(s.obs)}>{tr("Siguiente salto:")} {s.hacia_nombre} ▶</button>
            ))}
          </div>
        </>
      )}
      {vista && pestana === 'osi' && verOrigen && vista.origen && (
        <>
          <p>{tr("El paquete nace en")} <b>{vista.origen.nombre}</b>:</p>
          <TablaCapas entrada={null} salida={vista.origen.salida} tituloEntrada={tr("Capas de entrada")} tituloSalida={tr("Capas de salida")} />
          <Decisiones lista={vista.origen.decisiones} />
          <button onClick={() => setVerOrigen(false)}>{tr("Volver a")} {vista.nombre}</button>
        </>
      )}
      {vista && pestana === 'pdu' && (
        <div className="pdu">
          <h4>{tr("PDU de entrada (en")} {vista.nombre})</h4>
          <Campos o={obs} />
          <h4>{tr("PDU de salida")}{actual ? tr(" (por {0})", actual.intf) : ''}</h4>
          {actual ? <Campos o={hijo} /> : <p className="tenue">{tr("No se observó una salida para este paquete.")}</p>}
        </div>
      )}
      <p className="nota-osi tenue">
        {tr("Tráfico real capturado. Las decisiones se explican con lo observado, la configuración del laboratorio")}
        {vista?.estado_red.length ? tr(" y el estado leído de los equipos al ") + vista.estado_red.map((m) => (m === 'inicio' ? tr("iniciar") : tr("detener"))).join(tr(" y ")) + tr(" la captura") : ''}.
      </p>
      <button className="chico" onClick={() => { setVista('avanzado'); elegir(obs.id); }}>{tr("Ver capas completas de tshark (Avanzado)")}</button>
    </div>
  );
}
