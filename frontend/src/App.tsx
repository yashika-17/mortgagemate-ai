import { Home, Inbox, LayoutDashboard, LogOut, MessageSquareText, Send, Users, UsersRound } from "lucide-react";
import { Navigate, NavLink, Route, Routes } from "react-router-dom";
import BorrowerDetail from "./pages/BorrowerDetail";
import Borrowers from "./pages/Borrowers";
import DashboardPage from "./pages/Dashboard";
import Drafts from "./pages/Drafts";
import Login from "./pages/Login";
import OutboxPage from "./pages/Outbox";
import Policy from "./pages/Policy";
import Team from "./pages/Team";
import { useSession } from "./session";
import { Avatar } from "./ui";

export default function App() {
  const { user, counts, logout, authEnabled, isMember } = useSession();
  if (!user) return <Login />;

  const failed = (counts?.outbox.failed ?? 0) + (counts?.outbox.uncertain ?? 0);
  const link = (to: string, icon: React.ReactNode, label: string, pill?: number) => (
    <NavLink to={to} end={to === "/"}>{icon}{label}{pill ? <span className="pill">{pill}</span> : null}</NavLink>
  );

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="logo"><Home size={19} color="#fff" /></span>
          <div>MortgageMate<small>Loan file assistant</small></div>
        </div>
        <nav className="nav">
          <div className="nav-label">Work</div>
          {link("/", <LayoutDashboard size={18} />, "Dashboard")}
          {link("/review", <Inbox size={18} />, "Message review", counts?.drafts_pending)}
          {link("/borrowers", <Users size={18} />, "Borrowers")}
          {link("/outbox", <Send size={18} />, isMember ? "Message previews" : "Sent messages", failed)}
          <div className="nav-label">Help</div>
          {link("/policy", <MessageSquareText size={18} />, "Ask the policies")}
          {link("/team", <UsersRound size={18} />, user.role === "admin" ? "Team & settings" : "My account")}
        </nav>
        <div className="sidebar-foot">
          <Avatar name={user.name} size={36} />
          <div className="who"><strong>{user.name}</strong><span>{authEnabled ? user.role : "no login (local)"}</span></div>
          {authEnabled && <button className="icon-btn" title="Log out" aria-label="Log out" onClick={logout}><LogOut size={18} /></button>}
        </div>
      </aside>
      <main className="main">
        <Routes>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/review" element={<Drafts />} />
          <Route path="/review/:draftId" element={<Drafts />} />
          <Route path="/borrowers" element={<Borrowers />} />
          <Route path="/borrowers/:borrowerId" element={<BorrowerDetail />} />
          <Route path="/outbox" element={<OutboxPage />} />
          <Route path="/policy" element={<Policy />} />
          <Route path="/team" element={<Team />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
}
