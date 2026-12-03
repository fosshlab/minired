import { useEffect, useState } from 'react';
import { api, ErrorApi } from '../api/cliente';
import type { Nodo } from '../api/tipos';
import { useLab } from '../estado/labStore';
import { usePanel } from '../estado/panelStore';
import { tr } from '../i18n';

// Escritorio de una PC o servidor, como la pestaña "Desktop" de Packet Tracer.
// Configuración IP y Navegador web trabajan DENTRO del equipo (su namespace): lo que se ve es real.

interface IpConfig { intf: string; ip: string | null; gateway: string | null; dns: string | null; mac: string | null; dhcp_en_diseno: boolean }
interface Pagina { codigo: number; http: number; tipo: string; cuerpo: string; truncado: boolean; error: string | null }

export function BotonesEscritorio({ nodo }: { nodo: Nodo }) {
  const setEscritorio = usePanel((s) => s.setEscritorio);
  const abrirTerminal = usePanel((s) => s.abrirTerminal);
  return (
    <div className="escritorio-apps" aria-label={tr("Escritorio")}>
      <button onClick={() => setEscritorio({ nodo: nodo.id, app: 'ip' })}><span aria-hidden="true">🖧</span>{tr("Configuración IP")}</button>
      <button onClick={() => abrirTerminal(nodo.id)}><span aria-hidden="true">⌨</span>{tr("Símbolo del sistema")}</button>
      <button onClick={() => setEscritorio({ nodo: nodo.id, app: 'web' })}><span aria-hidden="true">🌐</span>{tr("Navegador web")}</button>
    </div>
  );
}

export function VentanaEscritorio() {
  const { escritorio, setEscritorio } = usePanel();
  const nodo = useLab((s) => s.nodos.find((n) => n.id === escritorio?.nodo));
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => { if (e.key === 'Escape') setEscritorio(null); };
    window.addEventListener('keydown', tecla);
    return () => window.removeEventListener('keydown', tecla);
  }, [setEscritorio]);
  if (!escritorio || !nodo) return null;
  return (
    <div className="fondo-modal" onClick={() => setEscritorio(null)}>
      <div className="ventana-escritorio" role="dialog" aria-label={tr("Escritorio de {0}", nodo.nombre)} onClick={(e) => e.stopPropagation()}>
        <div className="ventana-cabecera">
          <b>{nodo.nombre}</b>
          <span className="pestanas-mini">
            <button className={escritorio.app === 'ip' ? 'activa' : ''} onClick={() => setEscritorio({ nodo: nodo.id, app: 'ip' })}>{tr("Configuración IP")}</button>
            <button className={escritorio.app === 'web' ? 'activa' : ''} onClick={() => setEscritorio({ nodo: nodo.id, app: 'web' })}>{tr("Navegador web")}</button>
          </span>
          <button className="cerrar" onClick={() => setEscritorio(null)} aria-label={tr("Cerrar escritorio")}>✕</button>
        </div>
        {escritorio.app === 'ip' ? <ConfiguracionIp nodo={nodo} /> : <Navegador nodo={nodo} />}
      </div>
    </div>
  );
}

function ConfiguracionIp({ nodo }: { nodo: Nodo }) {
  const { actualizarNodo, avisar } = useLab();
  const [actual, setActual] = useState<IpConfig | null>(null);
  const [modo, setModo] = useState<'estatica' | 'dhcp'>(nodo.dhcp ? 'dhcp' : 'estatica');
  const [ip, setIp] = useState('');
  const [gateway, setGateway] = useState('');
  const [dns, setDns] = useState('');
  const [guardar, setGuardar] = useState(true);
  const [salida, setSalida] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  const leer = () => api.get<IpConfig>(`/api/nodos/${nodo.id}/ipconfig`).then((c) => {
    setActual(c);
    setIp(c.ip ?? '');
    setGateway(c.gateway ?? '');
    setDns(c.dns ?? '');
  }).catch((e) => avisar(e instanceof ErrorApi ? e.message : String(e)));
  useEffect(() => { leer(); }, [nodo.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const aplicar = async () => {
    setOcupado(true);
    setSalida(null);
    try {
      const cuerpo = modo === 'dhcp' ? { modo } : { modo, ip: ip.trim(), gateway: gateway.trim() || null, dns: dns.trim() || null };
      const r = await api.post<{ codigo: number; salida: string }>(`/api/nodos/${nodo.id}/ipconfig`, cuerpo);
      setSalida(r.salida);
      if (guardar) {
        // También en el diseño, para que la próxima vez arranque así (como guardar el .pkt).
        actualizarNodo(nodo.id, modo === 'dhcp'
          ? { dhcp: true, gateway: null, dns: null, interfaces: nodo.interfaces.map((i) => ({ ...i, ip: null })) }
          : { dhcp: false, gateway: gateway.trim() || null, dns: dns.trim() || null,
            interfaces: [{ ...(nodo.interfaces.find((i) => i.puerto === 0) ?? { puerto: 0 }), ip: ip.trim() }] });
      }
      await leer();
    } catch (e) {
      if (e instanceof ErrorApi) avisar(e.message, 'error', e.errores);
      else avisar(String(e));
    } finally {
      setOcupado(false);
    }
  };

  return (
    <div className="app-escritorio">
      <h4>{tr("Configuración IP")} {actual && <span className="tenue">· {actual.intf} {tr("· MAC")} {actual.mac}</span>}</h4>
      <div className="fila" role="radiogroup" aria-label={tr("Modo")}>
        <label className="casilla"><input type="radio" checked={modo === 'dhcp'} onChange={() => setModo('dhcp')} /> {tr("DHCP")}</label>
        <label className="casilla"><input type="radio" checked={modo === 'estatica'} onChange={() => setModo('estatica')} /> {tr("Estática")}</label>
      </div>
      <label>{tr("Dirección IP / prefijo")}
        <input aria-label={tr("Dirección IP")} value={ip} disabled={modo === 'dhcp'} placeholder="10.0.0.10/24" spellCheck={false} onChange={(e) => setIp(e.target.value)} />
      </label>
      <label>{tr("Gateway predeterminado")}
        <input aria-label={tr("Gateway")} value={gateway} disabled={modo === 'dhcp'} placeholder="10.0.0.254" spellCheck={false} onChange={(e) => setGateway(e.target.value)} />
      </label>
      <label>{tr("Servidor DNS")}
        <input aria-label={tr("Servidor DNS")} value={dns} disabled={modo === 'dhcp'} placeholder="10.0.0.53" spellCheck={false} onChange={(e) => setDns(e.target.value)} />
      </label>
      <label className="casilla"><input type="checkbox" checked={guardar} onChange={(e) => setGuardar(e.target.checked)} /> {tr("Guardar también en el diseño")}</label>
      <div className="fila">
        <button className="primario" disabled={ocupado} onClick={aplicar}>{modo === 'dhcp' ? tr("Pedir IP por DHCP") : 'Aplicar'}</button>
        <button disabled={ocupado} onClick={leer}>{tr("Volver a leer")}</button>
      </div>
      {salida && <pre className="salida">{salida}</pre>}
    </div>
  );
}

function Navegador({ nodo }: { nodo: Nodo }) {
  const avisar = useLab((s) => s.avisar);
  const [url, setUrl] = useState('http://');
  const [pagina, setPagina] = useState<Pagina | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const ir = async () => {
    const destino = /^https?:\/\//.test(url.trim()) ? url.trim() : `http://${url.trim()}`;
    setUrl(destino);
    setOcupado(true);
    setPagina(null);
    try {
      setPagina(await api.post<Pagina>(`/api/nodos/${nodo.id}/navegar`, { url: destino }));
    } catch (e) {
      avisar(e instanceof ErrorApi ? (e.estado === 422 ? tr("Dirección no válida: usá http://nombre-o-ip/ruta (solo HTTP).") : e.message) : String(e));
    } finally {
      setOcupado(false);
    }
  };
  const html = pagina && pagina.http && pagina.tipo.includes('html');
  return (
    <div className="app-escritorio navegador">
      <form className="fila" onSubmit={(e) => { e.preventDefault(); ir(); }}>
        <input aria-label={tr("Dirección")} value={url} onChange={(e) => setUrl(e.target.value)} spellCheck={false} />
        <button className="primario" disabled={ocupado}>{tr("Ir")}</button>
      </form>
      {ocupado && <p className="tenue">{tr("Pidiendo la página desde")} {nodo.nombre}…</p>}
      {pagina && (
        <>
          <p className="tenue estado-http">
            {pagina.http ? tr("HTTP {0} · {1}", pagina.http, pagina.tipo || tr("sin tipo")) : tr("Sin respuesta")}
            {pagina.truncado ? tr(" · recortada") : ''}
          </p>
          {pagina.error && <p className="aviso">{tr("No se pudo abrir:")} {pagina.error}</p>}
          {html ? (
            // Sin scripts ni formularios: se muestra el HTML recibido, como lo vería el navegador de la PC.
            <iframe title={tr("Página")} className="pagina" sandbox="" srcDoc={pagina.cuerpo} />
          ) : pagina.http ? <pre className="salida">{pagina.cuerpo}</pre> : null}
        </>
      )}
    </div>
  );
}
