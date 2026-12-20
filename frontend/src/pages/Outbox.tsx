import { RefreshCw, Send } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useSession } from "../session";
import type { OutboxItem, OutboxRun } from "../types";
import { Button, Callout, Card, Empty, ErrorBox, Field, Modal, PageHeader, Spinner, StatusBadge, errorText, useLoad, useToast } from "../ui";
import { when } from "../util";

const FILTERS: [string, string][] = [["all", "All"], ["queued", "Waiting"], ["sent", "Sent"], ["failed", "Failed"], ["uncertain", "Check needed"], ["preview", "Previews"]];

const EXPLAIN: Record<string, string> = {
  queued: "Waiting to be sent. Temporary problems are retried automatically.",
  sending: "Being sent right now.",
  sent: "Delivered to the mail server.",
  preview: "A demo message. It shows what would be sent. Nothing was e-mailed.",
  failed: "Could not be sent. Read the reason, fix it, then retry.",
  uncertain: "The program stopped while sending, so nobody knows if it left. Look in the sending mailbox first, then retry only if it is not there.",
};

export default function OutboxPage() {
  const toast = useToast();
  const { refreshCounts, isMember } = useSession();
  const [filter, setFilter] = useState("all");
  const [sending, setSending] = useState(false);
  const [retrying, setRetrying] = useState<OutboxItem | null>(null);
  const items = useLoad(() => api.get<OutboxItem[]>("/outbox"), []);

  async function sendNow() {
    setSending(true);
    try {
      const run = await api.post<OutboxRun>("/outbox/process");
      toast(run.sent ? "success" : "info", run.sent ? `${run.sent} message(s) sent.` : "Nothing was due to be sent.");
      items.reload(); refreshCounts();
    } catch (e) { toast("error", errorText(e)); } finally { setSending(false); }
  }

  const rows = [...(items.data ?? [])].reverse().filter((i) => filter === "all" || i.status === filter);
  const stuck = (items.data ?? []).filter((i) => i.status === "failed" || i.status === "uncertain").length;

  return (
    <>
      <PageHeader title={isMember ? "Message previews" : "Sent messages"} subtitle={isMember ? "What your approved messages would look like. Free accounts never send real e-mail." : "Every approved message, and what happened to it."}
        actions={isMember ? undefined : <Button icon={<Send size={16} />} onClick={sendNow} busy={sending}>Send what is due now</Button>} />
      {stuck > 0 && <div style={{ marginBottom: 16 }}><Callout tone="red" title={`${stuck} message(s) need attention`}>Open the failed or "check needed" rows below.</Callout></div>}
      <div className="chips" style={{ marginBottom: 16 }}>{FILTERS.map(([id, label]) => <button key={id} className={`chip ${filter === id ? "active" : ""}`} onClick={() => setFilter(id)}>{label}</button>)}</div>
      <Card className="flush">
        {items.error ? <ErrorBox error={items.error} retry={items.reload} /> : !items.data ? <Spinner /> : rows.length === 0 ? (
          <Empty icon={<Send size={32} />} title="Nothing here">Approved messages appear here.</Empty>
        ) : (
          <table>
            <thead><tr><th>Message</th><th>To</th><th>Status</th><th>When</th><th></th></tr></thead>
            <tbody>{rows.map((i) => (
              <tr key={i.outbox_id}>
                <td><strong>{i.subject}</strong>{i.status === "preview" && <details style={{ marginTop: 6 }}><summary className="small" style={{ cursor: "pointer" }}>Show the message</summary><pre className="text" style={{ marginTop: 6, maxWidth: 520 }}>{i.body}</pre></details>}<div className="muted small"><Link to={`/borrowers/${i.borrower_id}`}>{i.borrower_id}</Link>{i.attempts > 1 ? ` · ${i.attempts} attempts` : ""}</div></td>
                <td>{i.to_address || <span className="muted">no address</span>}</td>
                <td><StatusBadge status={i.status} />{(i.last_error && i.status !== "sent") && <div className="small muted" style={{ marginTop: 6, maxWidth: 320 }}>{i.last_error}</div>}</td>
                <td className="small muted">{when(i.sent_at || i.created_at)}</td>
                <td className="num">{(i.status === "failed" || i.status === "uncertain") && <Button icon={<RefreshCw size={15} />} onClick={() => setRetrying(i)}>Retry</Button>}</td>
              </tr>))}</tbody>
          </table>
        )}
      </Card>
      {retrying && <Retry item={retrying} onClose={() => setRetrying(null)} onDone={() => { setRetrying(null); items.reload(); refreshCounts(); }} />}
    </>
  );
}

function Retry({ item, onClose, onDone }: { item: OutboxItem; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [address, setAddress] = useState(item.to_address);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function go() {
    setBusy(true); setError("");
    try { await api.post(`/outbox/${item.outbox_id}/retry`, { to_address: address.trim() || null }); toast("success", "Put back in the queue."); onDone(); }
    catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  }
  return (
    <Modal title="Retry this message" onClose={onClose} footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" onClick={go} busy={busy}>Put back in the queue</Button></>}>
      <Callout tone={item.status === "uncertain" ? "amber" : "blue"} title={item.status === "uncertain" ? "Check first" : "What went wrong"}>{item.status === "uncertain" ? EXPLAIN.uncertain : item.last_error || EXPLAIN.failed}</Callout>
      {error && <div className="callout callout-red" role="alert">{error}</div>}
      <Field label="Send to" hint="Correct the address here if it was wrong."><input type="email" value={address} onChange={(e) => setAddress(e.target.value)} /></Field>
    </Modal>
  );
}
