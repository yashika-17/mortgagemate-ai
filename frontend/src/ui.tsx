import { AlertTriangle, CheckCircle2, Info, Loader2, X, XCircle } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError } from "./api";
import { STATUS_TONE } from "./util";

// ---- loading data -------------------------------------------------------------
export interface Loaded<T> { data: T | null; error: string | null; loading: boolean; reload: () => void; set: (data: T) => void }

/** Run an async loader when the page opens (and again when `deps` change). */
export function useLoad<T>(loader: () => Promise<T>, deps: unknown[]): Loaded<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let current = true;
    setLoading(true);
    loader()
      .then((value) => { if (current) { setData(value); setError(null); } })
      .catch((e: unknown) => { if (current) setError(e instanceof Error ? e.message : "Something went wrong"); })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { data, error, loading, reload: () => setTick((n) => n + 1), set: setData };
}

export function errorText(error: unknown): string {
  return error instanceof ApiError || error instanceof Error ? error.message : "Something went wrong";
}

// ---- toasts ---------------------------------------------------------------------
type ToastKind = "success" | "error" | "info";
interface ToastItem { id: number; kind: ToastKind; text: string }
const ToastContext = createContext<(kind: ToastKind, text: string) => void>(() => {});
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const next = useRef(1);
  const push = useCallback((kind: ToastKind, text: string) => {
    const id = next.current++;
    setItems((list) => [...list, { id, kind, text }]);
    setTimeout(() => setItems((list) => list.filter((t) => t.id !== id)), kind === "error" ? 7000 : 4000);
  }, []);
  const Icon = { success: CheckCircle2, error: XCircle, info: Info };
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map((t) => {
          const I = Icon[t.kind];
          return (
            <div key={t.id} className={`toast toast-${t.kind}`}>
              <I size={18} /> <span>{t.text}</span>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

// ---- small building blocks ---------------------------------------------------------
export function Spinner({ label = "Loading" }: { label?: string }) {
  return <div className="spinner" role="status"><Loader2 className="spin" size={20} /> {label}…</div>;
}

export function Badge({ tone, children, dot = true }: { tone: "green" | "amber" | "red" | "blue" | "gray" | "indigo"; children: ReactNode; dot?: boolean }) {
  return <span className={`badge badge-${tone}`}>{dot && <i />}{children}</span>;
}

const STATUS_TEXT: Record<string, string> = {
  preview: "Demo preview", OK: "Readable", NEEDS_REVIEW: "Needs a look", UNREADABLE: "Unreadable", not_run: "Not read by AI", needs_review: "Check values", ok: "Read",
};
export function StatusBadge({ status }: { status: string }) {
  return <Badge tone={STATUS_TONE[status] ?? "gray"}>{STATUS_TEXT[status] ?? status.charAt(0).toUpperCase() + status.slice(1)}</Badge>;
}

export function Button({ variant = "secondary", busy, icon, children, ...rest }: {
  variant?: "primary" | "secondary" | "danger" | "ghost"; busy?: boolean; icon?: ReactNode;
} & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button {...rest} disabled={rest.disabled || busy} className={`btn btn-${variant} ${rest.className ?? ""}`}>
      {busy ? <Loader2 className="spin" size={16} /> : icon}
      {children}
    </button>
  );
}

export function Card({ title, action, children, className = "" }: { title?: ReactNode; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className}`}>
      {(title || action) && <header className="card-head"><h3>{title}</h3>{action}</header>}
      {children}
    </section>
  );
}

export function Empty({ icon, title, children }: { icon?: ReactNode; title: string; children?: ReactNode }) {
  return <div className="empty">{icon}<strong>{title}</strong>{children && <p>{children}</p>}</div>;
}

export function ErrorBox({ error, retry }: { error: string; retry?: () => void }) {
  return (
    <div className="callout callout-red" role="alert">
      <AlertTriangle size={18} /> <div><strong>{error}</strong>{retry && <> <button className="link" onClick={retry}>Try again</button></>}</div>
    </div>
  );
}

export function Callout({ tone, title, children, icon }: { tone: "amber" | "blue" | "red" | "green"; title?: string; children: ReactNode; icon?: ReactNode }) {
  return <div className={`callout callout-${tone}`}>{icon ?? <Info size={18} />}<div>{title && <strong>{title}</strong>}<div>{children}</div></div></div>;
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <div><h1>{title}</h1>{subtitle && <p className="muted">{subtitle}</p>}</div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  );
}

export function Modal({ title, onClose, children, footer, wide }: { title: string; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="overlay" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className={`modal ${wide ? "modal-wide" : ""}`} role="dialog" aria-modal="true" aria-label={title}>
        <header><h3>{title}</h3><button className="icon-btn" onClick={onClose} aria-label="Close"><X size={18} /></button></header>
        <div className="modal-body">{children}</div>
        {footer && <footer>{footer}</footer>}
      </div>
    </div>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return <label className="field"><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>;
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { id: T; label: string; count?: number }[]; value: T; onChange: (id: T) => void }) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={value === t.id} className={value === t.id ? "active" : ""} onClick={() => onChange(t.id)}>
          {t.label}{t.count !== undefined && <span className="count">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function Avatar({ name, size = 36 }: { name: string; size?: number }) {
  const letters = name.split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]?.toUpperCase()).join("") || "?";
  let hue = 0;
  for (const c of name) hue = (hue * 31 + c.charCodeAt(0)) % 360;
  return <span className="avatar" style={{ width: size, height: size, background: `hsl(${hue} 70% 94%)`, color: `hsl(${hue} 55% 32%)`, fontSize: size * 0.38 }}>{letters}</span>;
}

/** A yes/no question in a dialog, instead of the ugly built-in one. */
export function Confirm({ title, children, confirmText, danger, onConfirm, onCancel, busy }: {
  title: string; children: ReactNode; confirmText: string; danger?: boolean; onConfirm: () => void; onCancel: () => void; busy?: boolean;
}) {
  return (
    <Modal title={title} onClose={onCancel} footer={<>
      <Button variant="ghost" onClick={onCancel}>Cancel</Button>
      <Button variant={danger ? "danger" : "primary"} onClick={onConfirm} busy={busy}>{confirmText}</Button>
    </>}>{children}</Modal>
  );
}
