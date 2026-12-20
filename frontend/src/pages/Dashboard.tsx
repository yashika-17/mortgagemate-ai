import { AlertTriangle, BellRing, FileWarning, Inbox, MailCheck, MailX, UploadCloud, Users } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import UploadPicker from "../UploadPicker";
import { api, query } from "../api";
import { useSession } from "../session";
import type { BorrowerPage, Draft } from "../types";
import { Badge, Button, Callout, Card, Empty, ErrorBox, PageHeader, Spinner, useLoad, useToast, errorText } from "../ui";
import { ago, money } from "../util";
import { useState } from "react";

function Stat({ to, tone, icon, label, value, hint }: { to: string; tone: string; icon: React.ReactNode; label: string; value: number | string; hint?: string }) {
  return (
    <Link to={to} className="card stat">
      <div className="label"><span className={`ico ico-${tone}`}>{icon}</span>{label}</div>
      <div className="value">{value}</div>
      {hint && <div className="hint">{hint}</div>}
    </Link>
  );
}

export default function DashboardPage() {
  const { user, counts, refreshCounts, isMember } = useSession();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [picking, setPicking] = useState(false);
  const navigate = useNavigate();
  const drafts = useLoad(() => api.get<Draft[]>(`/drafts${query({ status: "pending" })}`), []);
  const flagged = useLoad(() => api.get<BorrowerPage>(`/borrowers${query({ needs_review: true, limit: 6 })}`), []);

  async function draftReminders() {
    setBusy(true);
    try {
      const result = await api.post<{ drafted: string[] }>("/reminders/run");
      toast("success", result.drafted.length ? `${result.drafted.length} reminder(s) drafted. Review them before they are sent.` : "No reminders are due right now.");
      drafts.reload(); refreshCounts();
    } catch (e) { toast("error", errorText(e)); } finally { setBusy(false); }
  }

  if (!counts) return <Spinner />;
  const failed = (counts.outbox.failed ?? 0) + (counts.outbox.uncertain ?? 0);
  const testMode = counts.mail.startsWith("test") && !isMember;
  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";

  return (
    <>
      <PageHeader title={`${greeting}, ${user?.name.split(" ")[0]}`} subtitle="Here is what needs a person today."
        actions={<>{counts.reminders_due > 0 && <Button icon={<BellRing size={16} />} onClick={draftReminders} busy={busy}>Draft {counts.reminders_due} reminder{counts.reminders_due > 1 ? "s" : ""}</Button>}<Button variant="primary" icon={<UploadCloud size={16} />} onClick={() => setPicking(true)}>Upload documents</Button></>} />
      {picking && <UploadPicker onClose={() => setPicking(false)} onAddBorrower={() => navigate("/borrowers")} />}

      {isMember && <div style={{ marginBottom: 18 }}><Callout tone="blue" title="You are using a free account">You only see files you create, and nobody else can see yours. Messages you approve appear as previews in “Message previews”. They are never e-mailed.</Callout></div>}
      {testMode && <div style={{ marginBottom: 18 }}><Callout tone="amber" title="Test mode: nothing is really sent">Approved messages are saved as files instead of being emailed. Turn on real email in the settings file (see the README, "Real e-mail").</Callout></div>}
      {failed > 0 && <div style={{ marginBottom: 18 }}><Callout tone="red" icon={<MailX size={18} />} title={`${failed} message${failed > 1 ? "s" : ""} could not be sent`}>A message failed or may not have left. <Link to="/outbox">Open sent messages</Link> to check and retry.</Callout></div>}

      <div className="grid stats">
        <Stat to="/review" tone="indigo" icon={<Inbox size={18} />} label="Messages to review" value={counts.drafts_pending} hint={counts.drafts_pending ? "Waiting for your approval" : "All caught up"} />
        <Stat to="/borrowers?filter=review" tone="amber" icon={<AlertTriangle size={18} />} label="Files needing a look" value={counts.borrowers_flagged} hint={`of ${counts.borrowers} borrowers`} />
        <Stat to="/borrowers" tone="red" icon={<FileWarning size={18} />} label="Flagged documents" value={counts.documents_needing_review} hint="Blurry, mismatched or unreadable" />
        <Stat to="/outbox" tone="green" icon={<MailCheck size={18} />} label={isMember ? "Message previews" : "Emails sent"} value={isMember ? (counts.outbox.preview ?? 0) : (counts.outbox.sent ?? 0)} hint={failed ? `${failed} need attention` : isMember ? "Never e-mailed" : "No problems"} />
      </div>

      <div className="grid cols-2">
        <Card title="Messages waiting for you" action={<Link to="/review" className="small">See all</Link>} className="flush">
          {drafts.loading ? <Spinner /> : drafts.error ? <ErrorBox error={drafts.error} retry={drafts.reload} /> : !drafts.data?.length ? (
            <Empty icon={<Inbox size={30} />} title="Nothing to approve">New drafts appear here after the assistant checks a file.</Empty>
          ) : (
            <div className="list">
              {drafts.data.slice(0, 6).map((d) => (
                <Link key={d.draft_id} to={`/review/${d.draft_id}`} className="item">
                  <div className="grow"><div className="title">{d.subject}</div><div className="sub">{d.borrower_id} · {d.gaps.length} request{d.gaps.length === 1 ? "" : "s"} · {ago(d.created_at)}</div></div>
                  <Badge tone="amber">Pending</Badge>
                </Link>
              ))}
            </div>
          )}
        </Card>

        <Card title="Files that need a look" action={<Link to="/borrowers?filter=review" className="small">See all</Link>} className="flush">
          {flagged.loading ? <Spinner /> : flagged.error ? <ErrorBox error={flagged.error} retry={flagged.reload} /> : !flagged.data?.items.length ? (
            <Empty icon={<Users size={30} />} title="No flagged files">Files appear here when documents are missing or numbers do not add up.</Empty>
          ) : (
            <div className="list">
              {flagged.data.items.map((b) => (
                <Link key={b.borrower_id} to={`/borrowers/${b.borrower_id}`} className="item">
                  <div className="grow"><div className="title">{b.name}</div><div className="sub">{b.borrower_id} · {money(b.documented_monthly_income)}/mo · {b.uploaded_documents.length}/4 documents</div></div>
                  <Badge tone="amber">Review</Badge>
                </Link>
              ))}
            </div>
          )}
        </Card>
      </div>
    </>
  );
}
