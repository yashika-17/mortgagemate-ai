import { BookOpen, Search } from "lucide-react";
import { useState, type FormEvent } from "react";
import { api } from "../api";
import type { PolicyAnswer } from "../types";
import { Badge, Button, Callout, Card, Empty, PageHeader, errorText } from "../ui";

const EXAMPLES = ["What is the maximum debt-to-income ratio?", "How old can a pay stub be?", "What counts as an acceptable photo ID?", "How many months of bank statements are needed?"];

export default function Policy() {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<PolicyAnswer | null>(null);
  const [asked, setAsked] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function ask(text: string) {
    if (!text.trim()) return;
    setBusy(true); setError(""); setQuestion(text); setAsked(text);
    try { setAnswer(await api.post<PolicyAnswer>("/policy/ask", { question: text })); } catch (e) { setError(errorText(e)); setAnswer(null); } finally { setBusy(false); }
  }
  const submit = (e: FormEvent) => { e.preventDefault(); ask(question); };

  return (
    <>
      <PageHeader title="Ask the policies" subtitle="Answers come only from our written policies. Every sentence points to the section it came from." />
      <Card>
        <form onSubmit={submit} className="row">
          <div className="search grow"><Search size={17} /><input value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Ask a policy question" maxLength={500} aria-label="Policy question" /></div>
          <Button variant="primary" type="submit" busy={busy}>Ask</Button>
        </form>
        <div className="chips" style={{ marginTop: 14 }}>{EXAMPLES.map((e) => <button key={e} className="chip" onClick={() => ask(e)}>{e}</button>)}</div>
      </Card>

      <div className="stack" style={{ marginTop: 20 }}>
        {error && <Callout tone="red" title="Could not answer">{error}</Callout>}
        {answer && (
          <>
            <Card title={<span>{asked}</span>} action={<Badge tone={answer.status === "answered" ? "green" : answer.status === "refused" ? "red" : "amber"}>{{ answered: "Answered", passages_only: "Policy sections only", not_found: "Not found", refused: "Not something we answer", needs_review: "Needs a person" }[answer.status] ?? answer.status}</Badge>}>
              {answer.statements.length > 0 ? (
                <div className="stack">{answer.statements.map((s, i) => (
                  <div key={i}><p>{s.text}</p><div className="quote" style={{ marginTop: 8 }}>"{s.quote}"<div className="muted small" style={{ marginTop: 4 }}>Policy section {s.section_id}</div></div></div>
                ))}</div>
              ) : <p className="muted">{answer.reasons[0] ?? "No written answer. The matching policy sections are below."}</p>}
              {answer.statements.length > 0 && answer.reasons.length > 0 && <div style={{ marginTop: 14 }}>{answer.reasons.map((r) => <p key={r} className="muted small">{r}</p>)}</div>}
            </Card>
            {answer.passages.length > 0 && (
              <Card title="Policy sections found" className="flush">
                {answer.passages.map((p) => (
                  <details key={p.chunk_id} className="item" style={{ display: "block", cursor: "default" }}>
                    <summary style={{ cursor: "pointer", fontWeight: 600 }}>{p.section_id} · {p.heading} <span className="muted small">({p.policy_title}, version {p.version})</span></summary>
                    <p className="muted" style={{ marginTop: 8, whiteSpace: "pre-wrap" }}>{p.text}</p>
                  </details>
                ))}
              </Card>
            )}
            <p className="muted small">{answer.note}</p>
          </>
        )}
        {!answer && !error && !busy && <Card><Empty icon={<BookOpen size={32} />} title="Ask anything about lending policy">For example: "What is the maximum debt-to-income ratio?" The assistant never decides a loan.</Empty></Card>}
      </div>
    </>
  );
}
