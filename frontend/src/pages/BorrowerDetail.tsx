import { ArrowLeft, Bot, Check, CheckCircle2, Eye, FileText, Mail, Sparkles, Trash2, UploadCloud, Wand2 } from "lucide-react";
import { useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useSession } from "../session";
import type { AgentRun, Borrower, Doc, DocText, DocType, Draft, Extraction, OutboxItem, Review } from "../types";
import {
  Avatar, Badge, Button, Callout, Card, Confirm, Empty, ErrorBox, Field, Modal, Spinner, StatusBadge, Tabs, errorText, useLoad, useToast,
} from "../ui";
import { DOC_LABELS, REQUIRED, ago, bytes, docLabel, money, percent, when } from "../util";

type Tab = "overview" | "documents" | "messages";

export default function BorrowerDetail() {
  const { borrowerId = "" } = useParams();
  const [params] = useSearchParams();
  const wanted = params.get("tab");
  const [tab, setTab] = useState<Tab>(wanted === "documents" || wanted === "messages" ? wanted : "overview");
  const borrower = useLoad(() => api.get<Borrower>(`/borrowers/${borrowerId}`), [borrowerId]);
  const review = useLoad(() => api.get<Review>(`/borrowers/${borrowerId}/review`), [borrowerId]);
  const docs = useLoad(() => api.get<Doc[]>(`/borrowers/${borrowerId}/documents`), [borrowerId]);
  const drafts = useLoad(() => api.get<Draft[]>(`/drafts?borrower_id=${encodeURIComponent(borrowerId)}`), [borrowerId]);
  const outbox = useLoad(() => api.get<OutboxItem[]>(`/outbox?borrower_id=${encodeURIComponent(borrowerId)}`), [borrowerId]);
  const { refreshCounts } = useSession();

  if (borrower.error) return <><Link to="/borrowers" className="row"><ArrowLeft size={16} /> Borrowers</Link><div style={{ marginTop: 16 }}><ErrorBox error={borrower.error} /></div></>;
  if (!borrower.data) return <Spinner />;
  const b = borrower.data;
  const reloadAll = () => { borrower.reload(); review.reload(); docs.reload(); drafts.reload(); outbox.reload(); refreshCounts(); };
  const pending = drafts.data?.filter((d) => d.status === "pending").length ?? 0;

  return (
    <>
      <Link to="/borrowers" className="row small" style={{ marginBottom: 14 }}><ArrowLeft size={15} /> All borrowers</Link>
      <div className="page-head">
        <div className="row" style={{ gap: 16 }}>
          <Avatar name={b.name} size={56} />
          <div>
            <h1>{b.name}</h1>
            <div className="muted row wrap" style={{ gap: 14 }}>
              <span className="mono">{b.borrower_id}</span>
              <span className="row" style={{ gap: 5 }}><Mail size={14} /> {b.email || "no email on file"}</span>
              {review.data && (review.data.needs_human_review ? <Badge tone="amber">Needs review</Badge> : <Badge tone="green">Looks complete</Badge>)}
            </div>
          </div>
        </div>
      </div>

      <Tabs value={tab} onChange={setTab} tabs={[
        { id: "overview", label: "Overview" },
        { id: "documents", label: "Documents", count: docs.data?.length },
        { id: "messages", label: "Messages", count: pending || undefined },
      ]} />

      {tab === "overview" && <Overview b={b} review={review.data} error={review.error} docs={docs.data ?? []} go={setTab} />}
      {tab === "documents" && <Documents b={b} docs={docs} reload={reloadAll} />}
      {tab === "messages" && <Messages b={b} drafts={drafts.data} outbox={outbox.data} reload={reloadAll} />}
    </>
  );
}

// ---------------------------------------------------------------------------------------------------------
function Overview({ b, review, error, docs, go }: { b: Borrower; review: Review | null; error: string | null; docs: Doc[]; go: (t: Tab) => void }) {
  const gap = b.stated_monthly_income > 0 ? Math.abs(b.stated_monthly_income - b.documented_monthly_income) / b.stated_monthly_income : 0;
  const dti = review?.dti ?? null;
  return (
    <div className="grid cols-2">
      <div className="stack">
        <Card title="Money">
          <dl className="kv">
            <dt>Stated income</dt><dd>{money(b.stated_monthly_income)} / month</dd>
            <dt>Documented income</dt><dd>{money(b.documented_monthly_income)} / month {gap > 0.0001 && <span className="muted small">({percent(gap)} different)</span>}</dd>
            <dt>Debt payments</dt><dd>{money(b.monthly_debt_payments)} / month</dd>
            <dt>Debt-to-income</dt>
            <dd>
              {error ? "unavailable" : <>{percent(dti)}
                {dti !== null && <div className={`meter ${dti > 0.43 ? "warn" : ""}`} style={{ marginTop: 8 }} title="The policy limit is 43%"><div style={{ width: `${Math.min(100, (dti / 0.6) * 100)}%` }} /></div>}</>}
            </dd>
          </dl>
        </Card>
        {review && review.flags.length > 0 && (
          <Callout tone="amber" title="For staff: things to check">
            <ul>{review.flags.map((f) => <li key={f}>{f}</li>)}</ul>
            <p className="small" style={{ marginTop: 8 }}>These are flags for a person. They are never sent to the borrower and never decide a loan.</p>
          </Callout>
        )}
      </div>
      <Card title="Required documents" action={<button className="link" onClick={() => go("documents")}>Manage</button>}>
        <div className="checklist">
          {REQUIRED.map((t) => {
            const here = docs.filter((d) => d.doc_type === t);
            const done = b.uploaded_documents.includes(t);
            const bad = here.length > 0 && here.every((d) => d.readability === "UNREADABLE");
            return (
              <div key={t} className={`check ${done && !bad ? "done" : ""}`}>
                <span className="tick">{done && !bad ? <Check size={14} /> : null}</span>
                <span className="grow">{DOC_LABELS[t]}</span>
                {bad ? <Badge tone="red">Unreadable</Badge> : done ? <Badge tone="green">Received</Badge> : <Badge tone="gray">Missing</Badge>}
              </div>
            );
          })}
        </div>
        {review && review.documents_needing_review.length > 0 && (
          <p className="small muted" style={{ marginTop: 14 }}>{review.documents_needing_review.length} uploaded document(s) need a look.</p>
        )}
      </Card>
    </div>
  );
}

// ---------------------------------------------------------------------------------------------------------
function Documents({ b, docs, reload }: { b: Borrower; docs: ReturnType<typeof useLoad<Doc[]>>; reload: () => void }) {
  const toast = useToast();
  const [type, setType] = useState<DocType>("pay_stub");
  const [uploading, setUploading] = useState(false);
  const [over, setOver] = useState(false);
  const [viewing, setViewing] = useState<Doc | null>(null);
  const [deleting, setDeleting] = useState<Doc | null>(null);
  const input = useRef<HTMLInputElement>(null);

  async function upload(files: FileList | File[]) {
    setUploading(true);
    for (const file of Array.from(files)) {
      const form = new FormData();
      form.append("doc_type", type);
      form.append("file", file);
      try {
        const doc = await api.upload<Doc>(`/borrowers/${b.borrower_id}/documents`, form);
        toast(doc.readability === "OK" ? "success" : "info", doc.readability === "OK" ? `${file.name} was read.` : `${file.name} was saved, but needs a look: ${doc.review_reasons[0] ?? "see the document"}`);
      } catch (e) { toast("error", `${file.name}: ${errorText(e)}`); }
    }
    setUploading(false); reload();
    if (input.current) input.current.value = "";
  }

  async function remove(doc: Doc) {
    try { await api.del(`/borrowers/${b.borrower_id}/documents/${doc.document_id}`); toast("success", "Document deleted."); setDeleting(null); reload(); }
    catch (e) { toast("error", errorText(e)); }
  }

  return (
    <div className="stack">
      <Card title="Add documents">
        <div className="row wrap" style={{ marginBottom: 14 }}>
          <Field label="What kind of document is it?">
            <select value={type} onChange={(e) => setType(e.target.value as DocType)} style={{ minWidth: 220 }}>
              {REQUIRED.map((t) => <option key={t} value={t}>{DOC_LABELS[t]}</option>)}
            </select>
          </Field>
        </div>
        <div className={`dropzone ${over ? "over" : ""}`} onClick={() => input.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); if (e.dataTransfer.files.length) upload(e.dataTransfer.files); }}
          role="button" tabIndex={0} onKeyDown={(e) => { if (e.key === "Enter") input.current?.click(); }}>
          {uploading ? <Spinner label="Reading the document" /> : <><UploadCloud size={32} /><strong>Drop a file here, or click to choose</strong><span className="small">PDF, PNG or JPEG, up to 5 MB. Phone photos are fine.</span></>}
        </div>
        <input ref={input} type="file" accept="application/pdf,image/png,image/jpeg" multiple hidden onChange={(e) => e.target.files && upload(e.target.files)} />
      </Card>

      <Card title="Uploaded documents" className="flush">
        {docs.error ? <ErrorBox error={docs.error} retry={docs.reload} /> : !docs.data ? <Spinner /> : docs.data.length === 0 ? (
          <Empty icon={<FileText size={32} />} title="No documents yet">Upload a pay stub, bank statement, W-2 or photo ID above.</Empty>
        ) : docs.data.map((d) => (
          <div className="doc" key={d.document_id}>
            <div className="thumb"><FileText size={22} /></div>
            <div>
              <div className="row wrap" style={{ gap: 8 }}><strong>{docLabel(d.doc_type)}</strong><StatusBadge status={d.readability} />{d.fields_status !== "not_run" && <StatusBadge status={d.fields_status} />}</div>
              <div className="muted small">{d.filename} · {bytes(d.size_bytes)} · {d.page_count} page{d.page_count === 1 ? "" : "s"} · {d.extraction_method === "ocr" ? "scanned (OCR)" : d.extraction_method === "text_layer" ? "text PDF" : d.extraction_method}</div>
              {d.review_reasons.length > 0 && <ul>{d.review_reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
            </div>
            <div className="row">
              <Button icon={<Eye size={16} />} onClick={() => setViewing(d)}>View</Button>
              <button className="icon-btn" title="Delete" aria-label={`Delete ${d.filename}`} onClick={() => setDeleting(d)}><Trash2 size={17} /></button>
            </div>
          </div>
        ))}
      </Card>
      {viewing && <Viewer b={b} doc={viewing} onClose={() => setViewing(null)} onChanged={reload} />}
      {deleting && <Confirm title="Delete this document?" confirmText="Delete" danger onCancel={() => setDeleting(null)} onConfirm={() => remove(deleting)}>
        <p>The file and everything read from it will be removed for good: <b>{deleting.filename}</b>.</p></Confirm>}
    </div>
  );
}

function Viewer({ b, doc, onClose, onChanged }: { b: Borrower; doc: Doc; onClose: () => void; onChanged: () => void }) {
  const toast = useToast();
  const [tab, setTab] = useState<"file" | "text" | "fields">("file");
  const [busy, setBusy] = useState(false);
  const base = `/borrowers/${b.borrower_id}/documents/${doc.document_id}`;
  const text = useLoad(() => api.get<DocText>(`${base}/text`), [doc.document_id]);
  const fields = useLoad(() => api.get<Extraction>(`${base}/fields`), [doc.document_id]);

  async function readWithAi() {
    setBusy(true);
    try {
      const result = await api.post<Extraction>(`${base}/extract`);
      fields.set(result); onChanged(); setTab("fields");
      toast("success", result.status === "ok" ? "The AI read this document and every value checked out." : "Read, but some values need a person to check them.");
    } catch (e) { toast("error", errorText(e)); } finally { setBusy(false); }
  }

  const entries = Object.values(fields.data?.fields ?? {});
  return (
    <Modal title={`${docLabel(doc.doc_type)}: ${doc.filename}`} onClose={onClose} wide footer={<Button variant="primary" icon={<Wand2 size={16} />} onClick={readWithAi} busy={busy}>Read with AI</Button>}>
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "file", label: "Document" }, { id: "text", label: "Text found" }, { id: "fields", label: "Values", count: entries.length || undefined }]} />
      {tab === "file" && (doc.content_type === "application/pdf"
        ? <iframe className="preview" src={`${base}/file`} title="Document preview" />
        : <img className="preview" src={`${base}/file`} alt={`${docLabel(doc.doc_type)} upload`} />)}
      {tab === "text" && (text.loading ? <Spinner /> : text.error ? <ErrorBox error={text.error} /> : <pre className="text">{text.data?.text.trim() || "No readable text was found in this document."}</pre>)}
      {tab === "fields" && (fields.loading ? <Spinner /> : entries.length === 0 ? (
        <Empty icon={<Sparkles size={30} />} title="Not read by the AI yet">Press "Read with AI". Every value must be backed by a quote that really appears in the document.</Empty>
      ) : (
        <div className="stack">
          {fields.data?.reasons.map((r) => <Callout key={r} tone="amber">{r}</Callout>)}
          <table>
            <thead><tr><th>Field</th><th>Value</th><th>Evidence in the document</th><th>Confidence</th></tr></thead>
            <tbody>{entries.map((f) => (
              <tr key={f.name}>
                <td><strong>{f.name.replace(/_/g, " ")}</strong></td>
                <td>{f.value === null ? <Badge tone="red">Not trusted</Badge> : String(f.value)}</td>
                <td className="small muted">{f.evidence ? `"${f.evidence}"` : "none"}</td>
                <td>{Math.round(f.confidence * 100)}%</td>
              </tr>))}</tbody>
          </table>
          <p className="muted small">Read by {fields.data?.model || "an AI model"} and checked by rules. A person confirms every value that matters.</p>
        </div>
      ))}
    </Modal>
  );
}

// ---------------------------------------------------------------------------------------------------------
function Messages({ b, drafts, outbox, reload }: { b: Borrower; drafts: Draft[] | null; outbox: OutboxItem[] | null; reload: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [run, setRun] = useState<AgentRun | null>(null);

  async function check() {
    setBusy(true);
    try {
      const result = await api.post<AgentRun>(`/borrowers/${b.borrower_id}/agent/run`);
      setRun(result); reload();
      toast(result.draft ? "success" : "info", result.draft ? "A message is ready for review." : "Nothing is missing, so no message was written.");
    } catch (e) { toast("error", errorText(e)); } finally { setBusy(false); }
  }

  const sentFor = (draftId: string) => outbox?.find((o) => o.draft_id === draftId);
  return (
    <div className="stack">
      <Card title="Check this file" action={<Button variant="primary" icon={<Bot size={16} />} onClick={check} busy={busy}>Check file and draft a message</Button>}>
        <p className="muted">The assistant looks at the documents, finds what is missing, checks the policy, and writes one friendly message. <b>Nothing is sent until a person approves it.</b></p>
        {run && (
          <div className="stack" style={{ marginTop: 16 }}>
            {run.status === "nothing_to_ask" ? <Callout tone="green" icon={<CheckCircle2 size={18} />} title="Nothing to ask the borrower">This file has everything the policy requires.</Callout> : null}
            {run.staff_notes.length > 0 && <Callout tone="amber" title="For staff only (never in the message)"><ul>{run.staff_notes.map((n) => <li key={n}>{n}</li>)}</ul></Callout>}
            <details><summary className="small muted" style={{ cursor: "pointer" }}>What the assistant did</summary><ol className="steps">{run.steps.map((s, i) => <li key={i}>{s}</li>)}</ol></details>
            {run.draft && <Link to={`/review/${run.draft.draft_id}`} className="btn btn-primary" style={{ alignSelf: "flex-start", textDecoration: "none" }}>Review the message</Link>}
          </div>
        )}
      </Card>

      <Card title="Message history" className="flush">
        {!drafts ? <Spinner /> : drafts.length === 0 ? <Empty icon={<Mail size={32} />} title="No messages yet">Run the check above to draft one.</Empty> : (
          <div className="list">
            {[...drafts].reverse().map((d) => {
              const out = sentFor(d.draft_id);
              return (
                <Link key={d.draft_id} to={`/review/${d.draft_id}`} className="item">
                  <div className="grow">
                    <div className="title">{d.subject}</div>
                    <div className="sub">{ago(d.created_at)} · {d.gaps.length} request{d.gaps.length === 1 ? "" : "s"}{d.decided_by ? ` · ${d.status} by ${d.decided_by}` : ""}{out?.sent_at ? ` · sent ${when(out.sent_at)}` : ""}</div>
                  </div>
                  {out ? <StatusBadge status={out.status} /> : <StatusBadge status={d.status} />}
                </Link>
              );
            })}
          </div>
        )}
      </Card>
    </div>
  );
}
