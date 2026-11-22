"use client";

import { useEffect, useId, useRef } from "react";

interface ModalDialogProps {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
}

export function ModalDialog({
  open,
  onClose,
  title,
  subtitle,
  children,
  footer,
}: ModalDialogProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dlg = ref.current;
    if (!dlg) return;
    if (open && !dlg.open) {
      dlg.showModal();
    } else if (!open && dlg.open) {
      dlg.close();
    }
  }, [open]);

  // Progressive fallback for browsers without native closedby="any"
  useEffect(() => {
    const dlg = ref.current;
    if (!dlg) return;
    if ("closedBy" in HTMLDialogElement.prototype) return;

    let pressedOutside = false;
    const isOutside = (e: PointerEvent) => {
      const r = dlg.getBoundingClientRect();
      return (
        e.clientX < r.left ||
        e.clientX > r.right ||
        e.clientY < r.top ||
        e.clientY > r.bottom
      );
    };
    const onDown = (e: PointerEvent) => {
      pressedOutside = isOutside(e);
    };
    const onUp = (e: PointerEvent) => {
      if (pressedOutside && isOutside(e)) {
        dlg.close("backdrop");
      }
      pressedOutside = false;
    };
    dlg.addEventListener("pointerdown", onDown);
    dlg.addEventListener("pointerup", onUp);
    return () => {
      dlg.removeEventListener("pointerdown", onDown);
      dlg.removeEventListener("pointerup", onUp);
    };
  }, []);

  const handleClose = () => {
    if (ref.current) {
      ref.current.returnValue = "";
    }
    onClose();
  };

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      className="tp-dialog"
      onClose={handleClose}
      {...({ closedby: "any" } as Record<string, string>)}
    >
      <div className="flex items-start justify-between gap-4 border-b border-[#E6E4DD] px-5 py-4">
        <div>
          <h2 id={titleId} className="text-base font-semibold text-[#111827]">
            {title}
          </h2>
          {subtitle ? (
            <p className="mt-0.5 text-xs text-[#6B7280]">{subtitle}</p>
          ) : null}
        </div>
        <button
          type="button"
          onClick={() => ref.current?.close("close-btn")}
          aria-label="Close modal"
          className="rounded-md border border-[#E6E4DD] px-2.5 py-1 text-xs font-medium text-[#4B5563] hover:bg-[#F2F0EA]"
        >
          Close
        </button>
      </div>
      <div className="flex-1 overflow-y-auto px-5 py-4">{children}</div>
      {footer ? (
        <div className="flex items-center justify-end gap-2 border-t border-[#E6E4DD] bg-[#F8F7F4] px-5 py-3">
          {footer}
        </div>
      ) : null}
    </dialog>
  );
}
