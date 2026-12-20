import { KeyRound, Mail, UserPlus } from "lucide-react";
import { useState, type FormEvent } from "react";
import { api } from "../api";
import { useSession } from "../session";
import type { MailStatus, User } from "../types";
import { Avatar, Badge, Button, Callout, Card, ErrorBox, Field, Modal, PageHeader, Spinner, errorText, useLoad, useToast } from "../ui";

export default function Team() {
  const { user, authEnabled, logout } = useSession();
  const admin = user?.role === "admin";
  return (
    <>
      <PageHeader title={admin ? "Team and settings" : "My account"} subtitle={admin ? "Who can sign in, and how messages are sent." : `Signed in as ${user?.email ?? ""}`} />
      <div className="stack">
        {admin && <MailCard />}
        {admin && <People meId={user!.user_id} />}
        {authEnabled && <Password onChanged={logout} />}
      </div>
    </>
  );
}

function MailCard() {
  const status = useLoad(() => api.get<MailStatus>("/mail/status"), []);
  const s = status.data;
  const real = s?.sending.startsWith("real");
  return (
    <Card title={<span className="row" style={{ gap: 8 }}><Mail size={18} /> Email sending</span>}>
      {status.error ? <ErrorBox error={status.error} /> : !s ? <Spinner /> : (
        <div className="stack">
          <div className="row wrap"><Badge tone={real ? "green" : s.sending === "off" ? "red" : "amber"}>{real ? "Real email is on" : s.sending === "off" ? "Sending is off" : "Test mode"}</Badge>
            <span className="muted">{s.sending}</span></div>
          <dl className="kv">
            <dt>Sent from</dt><dd>{s.from ?? "n/a"}</dd>
            {s.smtp_host && <><dt>Mail server</dt><dd>{s.smtp_host}</dd></>}
            <dt>Who can receive</dt><dd>{s.any_recipient_allowed ? "Any valid email address" : (s.allowed_domains ?? []).join(", ")}</dd>
            <dt>Automatic sending</dt><dd>{s.background_sender ? "On (every few seconds)" : "Off: use “Send what is due now”"}</dd>
          </dl>
          {!real && <Callout tone="amber">To send real email, follow "Real e-mail" in the README. It takes a few minutes.</Callout>}
        </div>
      )}
    </Card>
  );
}

function People({ meId }: { meId: string }) {
  const toast = useToast();
  const users = useLoad(() => api.get<User[]>("/users"), []);
  const [adding, setAdding] = useState(false);

  async function changeRole(u: User, role: string) {
    try { await api.patch(`/users/${u.user_id}`, { role }); toast("success", `${u.name} is now ${role === "member" ? "a member" : role === "admin" ? "an administrator" : "a reviewer"}.`); users.reload(); }
    catch (e) { toast("error", errorText(e)); }
  }

  async function toggle(u: User) {
    try { await api.patch(`/users/${u.user_id}`, { active: !u.active }); toast("success", u.active ? `${u.name} can no longer sign in.` : `${u.name} can sign in again.`); users.reload(); }
    catch (e) { toast("error", errorText(e)); }
  }
  return (
    <Card title="People who can sign in" action={<Button icon={<UserPlus size={16} />} onClick={() => setAdding(true)}>Add person</Button>} className="flush">
      {users.error ? <ErrorBox error={users.error} /> : !users.data ? <Spinner /> : (
        <table>
          <thead><tr><th>Person</th><th>Role</th><th>Status</th><th></th></tr></thead>
          <tbody>{users.data.map((u) => (
            <tr key={u.user_id}>
              <td><div className="person"><Avatar name={u.name} /><div><strong>{u.name}{u.user_id === meId ? " (you)" : ""}</strong><span>{u.email}</span></div></div></td>
              <td>{u.user_id === meId ? <Badge tone="indigo" dot={false}>Administrator</Badge> : <select aria-label={`Role of ${u.name}`} value={u.role} onChange={(e) => changeRole(u, e.target.value)} style={{ width: "auto" }}><option value="member">Member (own files only)</option><option value="reviewer">Reviewer</option><option value="admin">Administrator</option></select>}</td>
              <td>{u.active ? <Badge tone="green">Active</Badge> : <Badge tone="gray">Deactivated</Badge>}</td>
              <td className="num">{u.user_id !== meId && <Button onClick={() => toggle(u)}>{u.active ? "Deactivate" : "Reactivate"}</Button>}</td>
            </tr>))}</tbody>
        </table>
      )}
      {adding && <AddPerson onClose={() => setAdding(false)} onDone={() => { setAdding(false); users.reload(); }} />}
    </Card>
  );
}

function AddPerson({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [f, setF] = useState({ name: "", email: "", role: "reviewer", password: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try { await api.post("/users", f); toast("success", `${f.name} can now sign in.`); onDone(); } catch (err) { setError(errorText(err)); } finally { setBusy(false); }
  }
  return (
    <Modal title="Add a person" onClose={onClose}>
      <form onSubmit={submit} className="stack">
        {error && <div className="callout callout-red" role="alert">{error}</div>}
        <Field label="Name"><input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required autoFocus /></Field>
        <Field label="Email (used to sign in)"><input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} required /></Field>
        <Field label="Role" hint="Reviewers see all files and send real e-mail. Administrators also manage people. Members see only their own files."><select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}><option value="reviewer">Reviewer</option><option value="admin">Administrator</option><option value="member">Member (own files only)</option></select></Field>
        <Field label="First password" hint="At least 10 characters. Tell them to change it after signing in."><input type="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required minLength={10} /></Field>
        <div className="row" style={{ justifyContent: "flex-end" }}><Button variant="ghost" type="button" onClick={onClose}>Cancel</Button><Button variant="primary" type="submit" busy={busy}>Add person</Button></div>
      </form>
    </Modal>
  );
}

function Password({ onChanged }: { onChanged: () => void }) {
  const toast = useToast();
  const [old, setOld] = useState("");
  const [next, setNext] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try { await api.post("/auth/password", { old_password: old, new_password: next }); toast("success", "Password changed. Please sign in again."); onChanged(); }
    catch (err) { setError(errorText(err)); } finally { setBusy(false); }
  }
  return (
    <Card title={<span className="row" style={{ gap: 8 }}><KeyRound size={18} /> Change my password</span>}>
      <form onSubmit={submit} className="stack" style={{ maxWidth: 420 }}>
        {error && <div className="callout callout-red" role="alert">{error}</div>}
        <Field label="Current password"><input type="password" autoComplete="current-password" value={old} onChange={(e) => setOld(e.target.value)} required /></Field>
        <Field label="New password" hint="At least 10 characters. You will be signed out everywhere."><input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required minLength={10} /></Field>
        <Button variant="primary" type="submit" busy={busy} style={{ alignSelf: "flex-start" }}>Change password</Button>
      </form>
    </Card>
  );
}
