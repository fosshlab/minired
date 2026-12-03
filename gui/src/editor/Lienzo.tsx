import { useCallback, useEffect, useMemo, type DragEvent, type MouseEvent } from 'react';
import {
  Background, ConnectionMode, Controls, ReactFlow, SelectionMode, useNodesInitialized, useReactFlow,
  type Connection, type EdgeChange, type Node, type NodeChange,
} from '@xyflow/react';
import type { TipoNodo } from '../api/tipos';
import { useLab } from '../estado/labStore';
import { motivoNoExtremo } from '../estado/escenario';
import { usePanel } from '../estado/panelStore';
import { dispararPdu } from './acciones';
import { NotaLienzo, type NotaFlujo } from './NotaLienzo';
import { aplicarCambios, soltarEnlacesDe, type CambioSeleccion } from '../estado/seleccion';
import { useSimulacion } from '../estado/simulacionStore';
import { AristaEnlace, type AristaFlujo } from './AristaEnlace';
import { NodoRed, type NodoFlujo } from './NodoRed';
import { ListaPdu } from './ListaPdu';
import { DialogoPduComplejo } from './PduComplejo';
import { Lupa } from './Lupa';
import { confirmarYBorrar } from './PanelPropiedades';
import { tr } from '../i18n';

const tiposNodo = { red: NodoRed, nota: NotaLienzo };
const tiposArista = { enlace: AristaEnlace };

export function Lienzo() {
  const { nodos, enlaces, notas, marcados, enlacesCaidos, apagados, estadoRed, moverNodo, moverNota, seleccionar, marcar, conectar, agregarNodo,
    agregarNota, agregarPdu, avisar } = useLab();
  const { herramienta, pduOrigen, setPduOrigen, setHerramienta, setLupa, setPduComplejo } = usePanel();
  const seleccionando = herramienta === 'seleccionar';
  const paso = useSimulacion((s) => (s.activo && s.cursor >= 0 ? s.pasos[s.cursor] : null));
  const t = useSimulacion((s) => s.t);
  const { screenToFlowPosition, fitView } = useReactFlow();
  const cargas = useLab((s) => s.cargas);
  const medidos = useNodesInitialized();
  const diseno = estadoRed === 'diseño' || estadoRed === 'error';

  const receptores = useMemo(
    () => new Set(paso && t >= 1 ? paso.obs.map((o) => o.nodo) : []), [paso, t >= 1]); // eslint-disable-line

  const nodes: (NodoFlujo | NotaFlujo)[] = useMemo(() => [
    ...nodos.map((n): NodoFlujo => ({
      id: n.id, type: 'red', position: { x: n.x, y: n.y },
      selected: marcados.nodos.includes(n.id),
      data: { nodo: n, conectable: diseno && seleccionando, recibe: receptores.has(n.id), origenPdu: pduOrigen === n.id, apagado: apagados.includes(n.id) },
    })),
    ...notas.map((n): NotaFlujo => ({
      id: n.id, type: 'nota', position: { x: n.x, y: n.y }, selected: marcados.nodos.includes(n.id), data: { nota: n },
    })),
  ], [nodos, notas, marcados, diseno, receptores, pduOrigen, seleccionando, apagados]);

  const edges: AristaFlujo[] = useMemo(() => enlaces.map((e) => ({
    id: e.id, type: 'enlace', source: e.a.nodo, target: e.b.nodo, sourceHandle: 's', targetHandle: 't',
    selected: marcados.enlaces.includes(e.id),
    // Con la red en marcha manda el estado real (lo informa el servidor); en diseño, el cable suelto.
    data: { enlace: e, caido: diseno ? !!e.desconectado : enlacesCaidos.includes(e.id) },
  })), [enlaces, marcados, enlacesCaidos, diseno]);

  // Selección controlada: React Flow emite cambios "select" al hacer clic, Shift/Ctrl+clic o al
  // arrastrar el rectángulo; se aplican sobre los marcados del store.
  const alCambiarNodos = useCallback((cambios: NodeChange<NodoFlujo | NotaFlujo>[]) => {
    const sel: CambioSeleccion[] = [];
    const esNota = new Set(useLab.getState().notas.map((n) => n.id));
    for (const c of cambios) {
      if (c.type === 'position' && c.position) {
        (esNota.has(c.id) ? moverNota : moverNodo)(c.id, Math.round(c.position.x), Math.round(c.position.y));
      }
      if (c.type === 'select') sel.push(c);
    }
    if (sel.length) {
      // Elegir un equipo muestra sus datos, no el detalle del último paquete elegido.
      if (sel.some((c) => c.selected)) useSimulacion.getState().elegir(null);
      const { marcados: m, enlaces: todos } = useLab.getState();
      const quitados = sel.filter((c) => !c.selected).map((c) => c.id);
      marcar(soltarEnlacesDe(aplicarCambios(m, 'nodos', sel), quitados, todos));
    }
  }, [moverNodo, moverNota, marcar]);

  const alCambiarAristas = useCallback((cambios: EdgeChange<AristaFlujo>[]) => {
    const sel = cambios.filter((c): c is CambioSeleccion & EdgeChange<AristaFlujo> => c.type === 'select');
    if (sel.length) {
      if (sel.some((c) => c.selected)) useSimulacion.getState().elegir(null);
      marcar(aplicarCambios(useLab.getState().marcados, 'enlaces', sel));
    }
  }, [marcar]);

  const alConectar = useCallback((c: Connection) => {
    if (c.source && c.target) conectar(c.source, c.target);
  }, [conectar]);

  // Al cargar un ejemplo o un archivo, encuadrar cuando React Flow ya midió los nodos nuevos
  // (antes, la vista quedaba como estaba y la red podía quedar fuera de pantalla).
  useEffect(() => {
    if (cargas && medidos) fitView({ padding: 0.3, maxZoom: 1.2 });
  }, [cargas, medidos, fitView]);

  // Supr / Delete borra la selección (con confirmación), salvo mientras se escribe en un campo.
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if (e.key !== 'Delete') return;
      const t = e.target as HTMLElement | null;
      if (t && (t.closest('input, textarea, select, .xterm') || t.isContentEditable)) return;
      confirmarYBorrar();
    };
    window.addEventListener('keydown', tecla);
    return () => window.removeEventListener('keydown', tecla);
  }, []);

  // Herramientas: PDU simple (clic en origen y en destino), lupa (clic en un equipo) y nota (clic en el fondo).
  const alClicNodo = (_: MouseEvent, n: Node) => {
    if (n.type !== 'red') return;
    const lab = useLab.getState();
    const nodo = lab.nodos.find((x) => x.id === n.id);
    if (herramienta === 'pdu' || herramienta === 'pdu-complejo') {
      const motivo = motivoNoExtremo(nodo);
      if (motivo) { avisar(motivo); return; }
      if (!pduOrigen) { setPduOrigen(n.id); return; }
      if (pduOrigen === n.id) { setPduOrigen(null); return; }
      if (herramienta === 'pdu-complejo') {
        // Como el "Complex PDU" de PT: con origen y destino elegidos, se completan los campos.
        setPduComplejo({ origen: pduOrigen, destino: n.id });
        setPduOrigen(null);
        return;
      }
      const pdu = agregarPdu(pduOrigen, n.id);
      setPduOrigen(null);
      if (lab.estadoRed === 'activa') dispararPdu(pdu);
      else avisar(tr("PDU agregado al escenario. Se dispara con la red iniciada."), 'info');
    } else if (herramienta === 'lupa') {
      if (lab.estadoRed !== 'activa') { avisar(tr("Iniciá la red para inspeccionar las tablas de los equipos.")); return; }
      setLupa(n.id);
    }
  };

  const alClicFondo = (e: MouseEvent) => {
    if (herramienta === 'nota') {
      const p = screenToFlowPosition({ x: e.clientX, y: e.clientY });
      agregarNota(Math.round(p.x), Math.round(p.y));
      setHerramienta('seleccionar');
      return;
    }
    if (herramienta === 'pdu' || herramienta === 'pdu-complejo') setPduOrigen(null);
    seleccionar(null);
  };

  // Esc vuelve a la herramienta de selección (como en Packet Tracer).
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => { if (e.key === 'Escape') setHerramienta('seleccionar'); };
    window.addEventListener('keydown', tecla);
    return () => window.removeEventListener('keydown', tecla);
  }, [setHerramienta]);

  const alSoltar = (e: DragEvent) => {
    e.preventDefault();
    const tipo = e.dataTransfer.getData('application/minired-nodo') as TipoNodo;
    if (!tipo || !diseno) return;
    const p = screenToFlowPosition({ x: e.clientX, y: e.clientY });
    agregarNodo(tipo, Math.round(p.x - 32), Math.round(p.y - 30));
  };

  return (
    <div className={`lienzo herramienta-${herramienta}`} onDragOver={(e) => { e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; }} onDrop={alSoltar}>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={tiposNodo}
        edgeTypes={tiposArista}
        onNodesChange={alCambiarNodos}
        onEdgesChange={alCambiarAristas}
        onConnect={alConectar}
        onPaneClick={alClicFondo}
        onNodeClick={alClicNodo}
        elementsSelectable={seleccionando}
        nodesDraggable={seleccionando}
        onPaneContextMenu={(e) => e.preventDefault()}
        // Como en Packet Tracer: arrastrar en el fondo dibuja un rectángulo de selección.
        // La vista se mueve con el botón del medio o el derecho, o con la barra espaciadora.
        selectionOnDrag={seleccionando}
        selectionMode={SelectionMode.Partial}
        panOnDrag={[1, 2]}
        panActivationKeyCode="Space"
        multiSelectionKeyCode={['Shift', 'Control', 'Meta']}
        selectionKeyCode={null}
        connectionMode={ConnectionMode.Loose}
        connectionRadius={40}
        nodesConnectable={diseno}
        deleteKeyCode={null}
        fitView
        fitViewOptions={{ padding: 0.3, maxZoom: 1.2 }}
        minZoom={0.3}
        maxZoom={2.5}
        proOptions={{ hideAttribution: false }}
      >
        <Background gap={24} />
        <Controls showInteractive={false} />
      </ReactFlow>
      {herramienta === 'pdu' && (
        <div className="aviso-herramienta">
          {pduOrigen ? tr("PDU simple: ahora hacé clic en el equipo de DESTINO.") : tr("PDU simple: hacé clic en el equipo de ORIGEN.")} {tr("Esc para salir.")}
        </div>
      )}
      {herramienta === 'pdu-complejo' && (
        <div className="aviso-herramienta">
          {pduOrigen ? tr("PDU complejo: ahora hacé clic en el equipo de DESTINO.") : tr("PDU complejo: hacé clic en el equipo de ORIGEN.")} {tr("Esc para salir.")}
        </div>
      )}
      {herramienta === 'lupa' && <div className="aviso-herramienta">{tr("Lupa: hacé clic en un equipo para ver sus tablas. Esc para salir.")}</div>}
      {herramienta === 'nota' && <div className="aviso-herramienta">{tr("Nota: hacé clic en el lugar del lienzo donde va la nota.")}</div>}
      <ListaPdu />
      <Lupa />
      <DialogoPduComplejo />
    </div>
  );
}
