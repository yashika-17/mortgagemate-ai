import { FilePlus2, Search, UserPlus } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, query } from "./api";
import type { BorrowerPage } from "./types";
import { Avatar, Button, Empty, Modal, Spinner, useLoad } from "./ui";

/** "Which borrower are these documents for?" Pick one and land on their Documents tab, where the upload box is. */
export default function UploadPicker({ onClose, onAddBorrower }: { onClose: () => void; onAddBorrower: () => void }) {
  const navigate = useNavigate();
  const [text, setText] = useState("");
  const [search, setSearch] = useState("");
  useEffect(() => { const t = setTimeout(() => setSearch(text.trim()), 250); return () => clearTimeout(t); }, [text]);
  const page = useLoad(() => api.get<BorrowerPage>(`/borrowers${query({ q: search, limit: 8 })}`), [search]);

  return (
    <Modal title="Upload documents" onClose={onClose} footer={<Button icon={<UserPlus size={16} />} onClick={onAddBorrower}>Add a new borrower instead</Button>}>
      <p className="muted">Documents belong to a borrower's file. Choose the borrower these are for.</p>
      <div className="search"><Search size={17} /><input autoFocus placeholder="Search by name or ID" value={text} onChange={(e) => setText(e.target.value)} aria-label="Search borrowers" /></div>
      {!page.data ? <Spinner /> : page.data.items.length === 0 ? (
        <Empty icon={<FilePlus2 size={30} />} title={search ? "No borrower matches" : "No borrowers yet"}>Add a borrower first, then upload their documents.</Empty>
      ) : (
        <div className="list" style={{ border: "1px solid var(--line)", borderRadius: 12, overflow: "hidden" }}>
          {page.data.items.map((b) => (
            <button key={b.borrower_id} className="item" onClick={() => navigate(`/borrowers/${b.borrower_id}?tab=documents`)}>
              <Avatar name={b.name} size={32} />
              <div className="grow"><div className="title">{b.name}</div><div className="sub">{b.borrower_id} · {b.uploaded_documents.length}/4 document types</div></div>
              <span className="link">Choose</span>
            </button>
          ))}
        </div>
      )}
    </Modal>
  );
}
