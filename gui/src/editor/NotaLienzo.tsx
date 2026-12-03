import type { Node, NodeProps } from '@xyflow/react';
import type { Nota } from '../api/tipos';
import { tr } from '../i18n';

export type NotaFlujo = Node<{ nota: Nota }, 'nota'>;

// Nota de texto sobre el lienzo (como las notas de Packet Tracer). Se edita en el panel derecho.
export function NotaLienzo({ data, selected }: NodeProps<NotaFlujo>) {
  return (
    <div className={`nota${selected ? ' seleccionada' : ''}`} title={tr("Nota: elegila para editar el texto")}>
      {data.nota.texto ? data.nota.texto : <span className="tenue">{tr("(nota vacía)")}</span>}
    </div>
  );
}
