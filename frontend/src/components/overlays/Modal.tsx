import { createContext, useContext, useEffect, useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Icon } from "@/theme/icons";

// The single shared centered-dialog primitive — see docs/UI_UX.md. Before this, "modal"
// meant three different hand-rolled things across the app (a real centered overlay in
// GenerateLinkModal/AddTaskModal, an un-centered inline form card on GeoFencingPage and
// friends, or a whole separate route for Lead/Employee create) — this is the fix for all
// three, starting with new/migrated forms.
const ModalDepth = createContext(0);
const openDialogs: {id:string;depth:number;node:HTMLDivElement | null}[] = [];
const topDialog = () => openDialogs.reduce<(typeof openDialogs)[number] | undefined>((top,item)=>!top || item.depth >= top.depth ? item : top,undefined);
let savedBodyOverflow = "";

export type ModalSize = "sm" | "md" | "lg";

const SIZE_CLASSES: Record<ModalSize, string> = {
  sm: "sm:max-w-sm",
  md: "sm:max-w-md",
  lg: "sm:max-w-2xl",
};

const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

export function Modal({
  open,
  onClose,
  title,
  description,
  size = "md",
  children,
  footer,
  solid = false,
  centered = false,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  size?: ModalSize;
  children: ReactNode;
  footer?: ReactNode;
  solid?: boolean;
  centered?: boolean;
}) {
  const titleId = useId();
  const depth=useContext(ModalDepth);
  const dialogRef = useRef<HTMLDivElement>(null);

  // Focus is stolen into the dialog exactly once, when it transitions to open — deps on
  // `[open]` only. Callers routinely pass an inline `onClose` (a fresh function identity
  // every render), and a parent that re-renders for unrelated reasons (e.g. a polling
  // list) must never re-steal focus out of whatever field the user is actively typing in.
  useEffect(() => {
    if (!open) return;
    if(openDialogs.length === 0) savedBodyOverflow = document.body.style.overflow;
    openDialogs.push({id:titleId,depth,node:dialogRef.current});
    document.body.style.overflow = "hidden";
    let active=true;
    queueMicrotask(()=>{if(active && topDialog()?.id===titleId)dialogRef.current?.focus();});
    return () => {
      active=false;
      const index=openDialogs.findIndex(item=>item.id===titleId);if(index>=0)openDialogs.splice(index,1);
      if(openDialogs.length === 0)document.body.style.overflow = savedBodyOverflow;
      else topDialog()?.node?.focus();
    };
  }, [open,titleId,depth]);

  // Escape/Tab-trap listener — kept in its own effect since it legitimately needs to
  // re-subscribe when `onClose` changes identity (so Escape always calls the latest
  // callback), without that re-subscription touching focus.
  useEffect(() => {
    if (!open) return;

    const onKeyDown = (e: KeyboardEvent) => {
      if(topDialog()?.id!==titleId)return;
      if (e.key === "Escape") {
        onClose();
        return;
      }
      if (e.key !== "Tab" || !dialogRef.current) return;
      const focusable = dialogRef.current.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR);
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);

    return () => {
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [open, onClose,titleId]);

  if (!open) return null;

  return createPortal(
    <ModalDepth.Provider value={depth+1}><div
      style={{zIndex:50+depth*10}}
      className={`fixed inset-0 z-50 flex justify-center ${centered ? "items-center px-4" : "items-end sm:items-center sm:px-4"} ${solid ? "bg-black/60" : "bg-black/40 animate-fade-in"}`}
      onClick={onClose}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? `${titleId}-description` : undefined}
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
        className={`flex max-h-[92vh] w-full flex-col overflow-hidden ${centered ? "rounded-2xl" : "rounded-t-2xl"} border border-border shadow-dropdown outline-none sm:max-h-[85vh] sm:rounded-2xl ${solid ? "bg-white" : "bg-card animate-slide-up sm:animate-scale-in"} ${SIZE_CLASSES[size]}`}
      >
        <div className="flex shrink-0 items-start justify-between gap-4 border-b border-border px-6 py-4">
          <div className="min-w-0">
            <h2 id={titleId} className="truncate text-lg font-bold text-text">
              {title}
            </h2>
            {description && (
              <p id={`${titleId}-description`} className="mt-0.5 text-2xs text-textSecondary">
                {description}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="shrink-0 rounded-lg p-1.5 text-text/50 transition-colors hover:bg-background hover:text-text"
          >
            <Icon name="close" className="h-5 w-5" />
          </button>
        </div>
        <div className="overflow-y-auto px-6 py-5">{children}</div>
        {footer && (
          <div className="flex shrink-0 items-center justify-end gap-2.5 border-t border-border px-6 py-4">
            {footer}
          </div>
        )}
      </div>
    </div></ModalDepth.Provider>,
    document.body,
  );
}
