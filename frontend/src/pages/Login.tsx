import { CheckCircle2, Home, LogIn, UserPlus } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useSession } from "../session";
import { Button, Field, errorText } from "../ui";

export default function Login() {
  const { login, signup } = useSession();
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError("");
    try { if (mode === "signup") await signup(name, email, password); else await login(email, password); } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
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
          <div><h1>{mode === "login" ? "Welcome back" : "Create your account"}</h1><p className="muted">{mode === "login" ? "Sign in to review loan files." : "Free. Try it with your own practice files."}</p></div>
          {error && <div className="callout callout-red" role="alert">{error}</div>}
          {mode === "signup" && <Field label="Your name"><input autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} required maxLength={100} autoFocus /></Field>}
          <Field label="Email"><input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus={mode === "login"} /></Field>
          <Field label="Password"><input type="password" autoComplete={mode === "login" ? "current-password" : "new-password"} value={password} onChange={(e) => setPassword(e.target.value)} required minLength={mode === "signup" ? 10 : undefined} /></Field>
          {mode === "signup" && <p className="muted small">At least 10 characters. Your account only ever sees the files <b>you</b> create. Messages you approve are shown as previews and are never e-mailed.</p>}
          <Button variant="primary" type="submit" busy={busy} icon={mode === "login" ? <LogIn size={16} /> : <UserPlus size={16} />}>{mode === "login" ? "Sign in" : "Create account"}</Button>
          <p className="muted small">{mode === "login" ? "New here? " : "Already have an account? "}
            <button type="button" className="link" onClick={() => { setMode(mode === "login" ? "signup" : "login"); setError(""); }}>{mode === "login" ? "Create an account" : "Sign in"}</button></p>
        </form>
      </section>
    </div>
  );
}
