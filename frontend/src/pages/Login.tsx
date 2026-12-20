import { CheckCircle2, Home, LogIn } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useSession } from "../session";
import { Button, Field, errorText } from "../ui";

export default function Login() {
  const { login } = useSession();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError("");
    try { await login(email, password); } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  }

  return (
    <div className="login">
      <section className="login-art">
        <div className="brand" style={{ padding: 0 }}><span className="logo"><Home size={19} color="#fff" /></span> MortgageMate</div>
        <div>
          <h2>Loan files, checked in minutes. Decisions stay human.</h2>
          <p>Documents are read, gaps are found, and a friendly message is drafted. A person always approves it before anything is sent.</p>
          <ul>
            <li><CheckCircle2 size={20} /> Every value is checked against the document it came from</li>
            <li><CheckCircle2 size={20} /> Unreadable or odd files are flagged, never guessed</li>
            <li><CheckCircle2 size={20} /> The AI never decides a loan</li>
          </ul>
        </div>
        <small style={{ color: "#aab0e8" }}>Practice data only. Do not enter real borrower information unless you have set up this system for real use.</small>
      </section>
      <section className="login-form">
        <form onSubmit={submit}>
          <div><h1>Welcome back</h1><p className="muted">Sign in to review loan files.</p></div>
          {error && <div className="callout callout-red" role="alert">{error}</div>}
          <Field label="Email"><input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus /></Field>
          <Field label="Password"><input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>
          <Button variant="primary" type="submit" busy={busy} icon={<LogIn size={16} />}>Sign in</Button>
          <p className="muted small">No account yet? An administrator creates accounts. The first one is made with <span className="mono">python -m app.create_user</span>.</p>
        </form>
      </section>
    </div>
  );
}
