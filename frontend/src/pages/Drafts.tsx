import { AlertTriangle, CheckCircle2, Inbox, Send, ShieldCheck, ThumbsDown } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, query } from "../api";
import { useSession } from "../session";
import type { Borrower, Draft } from "../types";
import { Badge, Button, Callout, Card, Confirm, Empty, ErrorBox, Field, Modal, PageHeader, Spinner, StatusBadge, Tabs, errorText, useLoad, useToast } from "../ui";
import { ago, when } from "../util";

type Which = "pending" | "done";

export default function Drafts() {
  const { draftId } = useParams();
  const navigate = useNavigate();
  const { refreshCounts } = useSession();
  const [which, setWhich] = useState<Which>("pending");
  const all = useLoad(() => api.get<Draft[]>(`/drafts${query({})}`), []);

  const list = (all.data ?? []).filter((d) => (which === "pending" ? d.status === "pending" : d.status !== "pending" && d.status !== "superseded")).reverse();
  const selected = (all.data ?? []).find((d) => d.draft_id === draftId) ?? null;

  // Opening a link to a decided draft should show it under "Decided", not hide it.
  useEffect(() => { if (selected && (selected.status === "pending") !== (which === "pending") && selected.status !== "superseded") setWhich(selected.status === "pending" ? "pending" : "done"); }, [selected?.draft_id]); // eslint-disable-line
  // With nothing chosen yet, open the first message.
  useEffect(() => { if (!draftId && list.length) navigate(`/review/${list[0].draft_id}`, { replace: true }); }, [draftId, list.length, which]); // eslint-disable-line

  const afterDecision = () => { all.reload(); refreshCounts(); };
  const pendingCount = (all.data ?? []).filter((d) => d.status === "pending").length;

  return (
    <>
      <PageHeader title="Message review" subtitle="Read each message the assistant wrote. Change it if you like, then approve or reject it." />
      {all.error ? <ErrorBox error={all.error} retry={all.reload} /> : !all.data ? <Spinner /> : (
        <div className="split">
          <Card className="flush">
            <div style={{ padding: "12px 14px 0" }}>
              <Tabs value={which} onChange={setWhich} tabs={[{ id: "pending", label: "To review", count: pendingCount }, { id: "done", label: "Decided" }]} />
            </div>
            {list.length === 0 ? (
              <Empty icon={<Inbox size={30} />} title={which === "pending" ? "All caught up" : "Nothing decided yet"}>{which === "pending" ? "New messages show up after a file is checked." : "Approved and rejected messages are kept here."}</Empty>
            ) : (
              <div className="list">{list.map((d) => (
                <Link key={d.draft_id} to={`/review/${d.draft_id}`} className={`item ${d.draft_id === draftId ? "selected" : ""}`}>
                  <div className="grow"><div className="title">{d.subject}</div><div className="sub">{d.borrower_id} · {ago(d.created_at)}</div></div>
                  {which === "done" && <StatusBadge status={d.status} />}
                </Link>))}
              </div>
            )}
          </Card>
          {selected ? <DraftPanel key={selected.draft_id} draft={selected} onDecided={afterDecision} />
            : <Card><Empty icon={<Inbox size={32} />} title="Pick a message">Choose one from the list to read it.</Empty></Card>}
        </div>
      )}
    </>
  );
}

function DraftPanel({ draft, onDecided }: { draft: Draft; onDecided: () => void }) {
  const toast = useToast();
  const { isMember } = useSession();
  const borrower = useLoad(() => api.get<Borrower>(`/borrowers/${draft.borrower_id}`), [draft.borrower_id]);
  const [body, setBody] = useState(draft.body);
  const [confirming, setConfirming] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const pending = draft.status === "pending";
  const edited = body.trim() !== draft.original_body.trim();
  const email = borrower.data?.email ?? "";

  async function approve() {
    setBusy(true); setProblem("");
    try {
      await api.post(`/drafts/${draft.draft_id}/approve`, edited ? { edited_body: body } : {});
      toast("success", isMember ? "Approved. See it under Message previews (free accounts never send real e-mail)." : email ? `Approved. The message is on its way to ${email}.` : "Approved, but there is no email address on file, so it cannot be sent yet.");
      setConfirming(false); onDecided();
    } catch (e) { setProblem(errorText(e)); setConfirming(false); } finally { setBusy(false); }
  }
  async function reject() {
    setBusy(true);
    try { await api.post(`/drafts/${draft.draft_id}/reject`, { reason }); toast("info", "Rejected. Nothing will be sent."); setRejecting(false); onDecided(); }
    catch (e) { toast("error", errorText(e)); } finally { setBusy(false); }
  }

  return (
    <div className="stack">
      <Card>
        <div className="row spread wrap" style={{ marginBottom: 14 }}>
          <div className="row"><h3>{draft.subject}</h3><StatusBadge status={draft.status} /></div>
          <Link to={`/borrowers/${draft.borrower_id}`} className="small">Open {draft.borrower_id}</Link>
        </div>

        {problem && <div style={{ marginBottom: 14 }}><Callout tone="red" icon={<AlertTriangle size={18} />} title="This message could not be approved">{problem}</Callout></div>}
        {pending && !isMember && borrower.data && !email && <div style={{ marginBottom: 14 }}><Callout tone="amber" title="No email address on file">You can approve it, but it will wait in "Sent messages" until you add an address to {borrower.data.name}.</Callout></div>}

        <div className="email">
          <div className="meta"><b>To</b><span>{borrower.data ? `${borrower.data.name} ${email ? `<${email}>` : "(no email)"}` : "…"}</span><b>Subject</b><span>{draft.subject}</span></div>
          {pending ? <textarea value={body} onChange={(e) => setBody(e.target.value)} aria-label="Message text" /> : <div className="body">{draft.body}</div>}
        </div>
        <div className="row spread wrap" style={{ marginTop: 10 }}>
          <span className="muted small">Written by {draft.written_by === "template" ? "our fixed wording" : draft.written_by}{edited && pending ? " · you changed the text" : draft.body !== draft.original_body ? " · edited by a person" : ""}</span>
          {pending && edited && <button className="link" onClick={() => setBody(draft.original_body)}>Undo my changes</button>}
        </div>

        {pending ? (
          <div className="row" style={{ marginTop: 18, justifyContent: "flex-end" }}>
            <Button icon={<ThumbsDown size={16} />} onClick={() => setRejecting(true)}>Reject</Button>
            <Button variant="primary" icon={<Send size={16} />} onClick={() => setConfirming(true)} disabled={!body.trim()}>{isMember ? "Approve" : "Approve and send"}</Button>
          </div>
        ) : (
          <p className="muted small" style={{ marginTop: 14 }}>{draft.status === "approved" ? "Approved" : "Rejected"} by {draft.decided_by} on {when(draft.decided_at)}{draft.decision_reason ? `: "${draft.decision_reason}"` : ""}</p>
        )}
      </Card>

      <div className="grid cols-2">
        <Card title="What it asks for">
          <div className="stack" style={{ gap: 10 }}>
            {draft.gaps.map((g) => (
              <div key={g.code}><div>{g.ask}</div><div className="row" style={{ gap: 6, marginTop: 4 }}><ShieldCheck size={14} color="var(--green)" /><span className="muted small">Policy section {g.section_id}</span></div></div>
            ))}
            {draft.gaps.length === 0 && <span className="muted">No specific requests.</span>}
          </div>
        </Card>
        <Card title={<span className="row" style={{ gap: 8 }}>For staff only <Badge tone="gray" dot={false}>never sent</Badge></span>}>
          {draft.staff_notes.length === 0 ? <span className="muted">No internal notes for this file.</span> : <ul style={{ margin: 0, paddingLeft: 18 }}>{draft.staff_notes.map((n) => <li key={n}>{n}</li>)}</ul>}
        </Card>
      </div>

      {confirming && (
        <Confirm title={isMember ? "Approve this message?" : "Send this message?"} confirmText={isMember ? "Approve" : "Approve and send"} onCancel={() => setConfirming(false)} onConfirm={approve} busy={busy}>
          <p>This approves the message{edited ? " with your changes" : ""} for <b>{borrower.data?.name}</b>{!isMember && email ? <> and emails it to <b>{email}</b></> : null}.</p>
          <p className="muted small">{isMember ? "This is a free account, so nothing is e-mailed. You will see the message under Message previews." : "An approved message cannot be taken back. A real email may be sent."}</p>
        </Confirm>
      )}
      {rejecting && (
        <Modal title="Reject this message" onClose={() => setRejecting(false)} footer={<><Button variant="ghost" onClick={() => setRejecting(false)}>Cancel</Button><Button variant="danger" onClick={reject} busy={busy} disabled={!reason.trim()}>Reject message</Button></>}>
          <Field label="Why? (required)" hint="Kept with the message so the team can see the reason."><textarea rows={3} value={reason} onChange={(e) => setReason(e.target.value)} autoFocus /></Field>
          <p className="muted small row" style={{ gap: 6 }}><CheckCircle2 size={14} /> Nothing is sent to the borrower.</p>
        </Modal>
      )}
    </div>
  );
}
