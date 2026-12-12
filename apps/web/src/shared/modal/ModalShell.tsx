import { useEffect, useRef, type CSSProperties, type ReactNode } from "react";

import { closeModal } from "../../core/more";
import { Ic } from "../../core/icons";
import { S, type Modal } from "../../data/store";

export const modalCss = (o: Record<string, string | number>) => o as CSSProperties;
export const topModal = () => S.ui.modals[S.ui.modals.length - 1]!;

export function ModalHeader({ title, sub, id }: { title: ReactNode; sub?: ReactNode; id: string }) {
  return (
    <div className="modal-h">
      <div>
        <h2 id={`mt-${id}`}>{title}</h2>
        {sub && (
          <div className="muted" style={{ fontSize: 12.5, marginTop: 2 }}>
            {sub}
          </div>
        )}
      </div>
      <button className="ibtn ibtn-sm" onClick={closeModal} aria-label="Close">
        <Ic n="x" s={16} />
      </button>
    </div>
  );
}

export function ModalWrap({ cls = "", m, children }: { cls?: string; m: Modal; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    (el?.querySelector<HTMLElement>("[autofocus]") ?? el?.querySelector<HTMLElement>("input,textarea,button"))?.focus();
  }, []);
  return (
    <div ref={ref} className={`modal enter ${cls}`} role="dialog" aria-modal="true" aria-labelledby={`mt-${m.type}`}>
      {children}
    </div>
  );
}
