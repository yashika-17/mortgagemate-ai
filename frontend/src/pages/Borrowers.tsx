import { ChevronLeft, ChevronRight, Plus, Search, UploadCloud, Users } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useSession } from "../session";
import { api, query } from "../api";
import type { BorrowerPage } from "../types";
import UploadPicker from "../UploadPicker";
import { Avatar, Badge, Button, Card, Empty, ErrorBox, Field, Modal, PageHeader, Spinner, useLoad, useToast, errorText } from "../ui";
import { REQUIRED, money } from "../util";

const PAGE = 15;

export default function Borrowers() {
  const [params, setParams] = useSearchParams();
  const filter = params.get("filter") ?? "all"; // all | review | clean
  const [text, setText] = useState(params.get("q") ?? "");
  const [search, setSearch] = useState(text);
  const [offset, setOffset] = useState(0);
  const [adding, setAdding] = useState(false);
  const [uploading, setUploading] = useState(false);
  const navigate = useNavigate();

  // Wait for a pause in typing before asking the server.
  useEffect(() => { const t = setTimeout(() => { setSearch(text.trim()); setOffset(0); }, 250); return () => clearTimeout(t); }, [text]);

  const needs = filter === "review" ? true : filter === "clean" ? false : undefined;
  const page = useLoad(() => api.get<BorrowerPage>(`/borrowers${query({ limit: PAGE, offset, q: search, needs_review: needs })}`), [search, offset, filter]);
  // Which borrowers carry a flag: asked once, so each row can show a badge without a request per row.
  const flaggedIds = useLoad(() => api.get<BorrowerPage>(`/borrowers${query({ needs_review: true, limit: 200 })}`).then((p) => new Set(p.items.map((b) => b.borrower_id))), []);

  const setFilter = (value: string) => { setOffset(0); setParams(value === "all" ? {} : { filter: value }); };
  const data = page.data;

  return (
    <>
      <PageHeader title="Borrowers" subtitle="Every loan file, with its documents and messages." actions={<><Button icon={<UploadCloud size={16} />} onClick={() => setUploading(true)}>Upload documents</Button><Button variant="primary" icon={<Plus size={16} />} onClick={() => setAdding(true)}>Add borrower</Button></>} />
      <div className="row wrap" style={{ marginBottom: 16 }}>
        <div className="search grow" style={{ maxWidth: 380 }}>
          <Search size={17} />
          <input placeholder="Search by name, ID or email" value={text} onChange={(e) => setText(e.target.value)} aria-label="Search borrowers" />
        </div>
        <div className="chips">
          {[["all", "All"], ["review", "Needs review"], ["clean", "Looks complete"]].map(([id, label]) => (
            <button key={id} className={`chip ${filter === id ? "active" : ""}`} onClick={() => setFilter(id)}>{label}</button>
          ))}
        </div>
      </div>

      <Card className="flush">
        {page.error ? <ErrorBox error={page.error} retry={page.reload} /> : !data ? <Spinner /> : data.items.length === 0 ? (
          <Empty icon={<Users size={32} />} title="No borrowers found">Try a different search, or add a borrower. After that you can upload their documents.</Empty>
        ) : (
          <>
            <table>
              <thead><tr><th>Borrower</th><th>Status</th><th>Documents</th><th className="num">Income / month</th><th className="num">Debt / month</th></tr></thead>
              <tbody>
                {data.items.map((b) => (
                  <tr key={b.borrower_id} className="click" onClick={() => navigate(`/borrowers/${b.borrower_id}`)}>
                    <td><div className="person"><Avatar name={b.name} /><div><strong>{b.name}</strong><span>{b.borrower_id}{b.email ? ` · ${b.email}` : " · no email"}</span></div></div></td>
                    <td>{flaggedIds.data?.has(b.borrower_id) ? <Badge tone="amber">Needs review</Badge> : <Badge tone="green">Looks complete</Badge>}</td>
                    <td><div className="row" title={`${b.uploaded_documents.length} of 4 document types`}><span className="docdots">{REQUIRED.map((t) => <i key={t} className={b.uploaded_documents.includes(t) ? "on" : ""} />)}</span><span className="muted small">{b.uploaded_documents.length}/4</span></div></td>
                    <td className="num">{money(b.documented_monthly_income)}</td>
                    <td className="num">{money(b.monthly_debt_payments)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="pager">
              <span>Showing {data.offset + 1} to {Math.min(data.offset + PAGE, data.total)} of {data.total}</span>
              <div className="row">
                <Button variant="secondary" icon={<ChevronLeft size={16} />} disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</Button>
                <Button variant="secondary" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>Next <ChevronRight size={16} /></Button>
              </div>
            </div>
          </>
        )}
      </Card>
      {adding && <AddBorrower onClose={() => setAdding(false)} onDone={(id) => navigate(`/borrowers/${id}?tab=documents`)} />}
      {uploading && <UploadPicker onClose={() => setUploading(false)} onAddBorrower={() => { setUploading(false); setAdding(true); }} />}
    </>
  );
}

function AddBorrower({ onClose, onDone }: { onClose: () => void; onDone: (id: string) => void }) {
  const toast = useToast();
  const { isMember } = useSession();
  const [f, setF] = useState({ borrower_id: "", name: "", email: "", stated: "", documented: "", debt: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const set = (key: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [key]: e.target.value });

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      const saved = await api.post<{ borrower_id: string }>("/borrowers", {
        borrower_id: isMember ? "auto" : f.borrower_id.trim(), name: f.name.trim(), email: f.email.trim(),
        stated_monthly_income: Number(f.stated), documented_monthly_income: Number(f.documented || f.stated), monthly_debt_payments: Number(f.debt || 0),
      });
      toast("success", `${f.name} was added.`);
      onDone(saved.borrower_id);
    } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  }

  return (
    <Modal title="Add a borrower" onClose={onClose}>
      <form onSubmit={submit} className="stack" id="add-borrower">
        {error && <div className="callout callout-red" role="alert">{error}</div>}
        <div className="grid cols-2">
          {!isMember && <Field label="File ID" hint="For example B-500"><input value={f.borrower_id} onChange={set("borrower_id")} required maxLength={40} autoFocus /></Field>}
          <Field label="Full name"><input value={f.name} onChange={set("name")} required maxLength={100} /></Field>
        </div>
        <Field label="Email" hint={isMember ? "Optional. Free accounts never send real e-mail." : "Where approved messages are sent. You can add it later."}><input type="email" value={f.email} onChange={set("email")} /></Field>
        <div className="grid cols-3">
          <Field label="Stated income / month"><input type="number" min="0" step="any" value={f.stated} onChange={set("stated")} required /></Field>
          <Field label="Documented income" hint="From pay stubs"><input type="number" min="0" step="any" value={f.documented} onChange={set("documented")} /></Field>
          <Field label="Debt payments / month"><input type="number" min="0" step="any" value={f.debt} onChange={set("debt")} /></Field>
        </div>
        <div className="row" style={{ justifyContent: "flex-end" }}>
          <Button variant="ghost" type="button" onClick={onClose}>Cancel</Button>
          <Button variant="primary" type="submit" busy={busy}>Add borrower</Button>
        </div>
      </form>
    </Modal>
  );
}
