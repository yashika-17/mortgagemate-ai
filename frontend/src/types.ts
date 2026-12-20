// The shapes the server sends. They mirror app/schemas.py.

export type Role = "member" | "reviewer" | "admin";
export type DocType = "pay_stub" | "bank_statement" | "w2" | "photo_id";

export interface User { user_id: string; email: string; name: string; role: Role; active: boolean }
export interface Me { auth_enabled: boolean; user: User }

export interface Borrower {
  borrower_id: string; name: string; email: string;
  stated_monthly_income: number; documented_monthly_income: number; monthly_debt_payments: number;
  uploaded_documents: string[];
}
export interface BorrowerPage { total: number; limit: number; offset: number; items: Borrower[] }

export interface Review {
  borrower_id: string; dti: number | null; missing_documents: string[]; flags: string[];
  documents_needing_review: string[]; needs_human_review: boolean;
}

export interface Doc {
  document_id: string; borrower_id: string; doc_type: DocType; filename: string; content_type: string; size_bytes: number;
  extraction_method: string; page_count: number; predicted_type: string; confidence: number;
  needs_review: boolean; review_reasons: string[]; readability: "OK" | "NEEDS_REVIEW" | "UNREADABLE";
  quality: Record<string, unknown>; fields_status: "not_run" | "ok" | "needs_review" | "failed";
}
export interface FieldValue { name: string; value: string | number | null; claimed_value: string | number | null; confidence: number; evidence: string | null; grounded: boolean }
export interface Extraction { document_id: string; status: string; model: string; fields: Record<string, FieldValue>; reasons: string[] }
export interface DocText { document_id: string; extraction_method: string; text: string }

export interface Gap { code: string; section_id: string; ask: string }
export interface Draft {
  draft_id: string; borrower_id: string; status: "pending" | "approved" | "rejected" | "superseded";
  subject: string; body: string; original_body: string; written_by: string; gaps: Gap[]; staff_notes: string[];
  created_at: string; decided_by: string; decided_at: string; decision_reason: string;
}
export interface AgentRun { status: "draft_waiting" | "nothing_to_ask"; steps: string[]; gaps: Gap[]; staff_notes: string[]; draft: Draft | null }

export interface OutboxItem {
  outbox_id: string; draft_id: string; borrower_id: string; to_address: string; subject: string;
  body: string; status: "queued" | "sending" | "sent" | "failed" | "uncertain" | "preview"; attempts: number; next_attempt_at: string;
  last_error: string; created_at: string; sent_at: string;
}
export interface OutboxRun { sent: number; retry_later: number; failed: number; uncertain: number; newly_queued: number }

export interface Dashboard {
  borrowers: number; borrowers_flagged: number; documents_needing_review: number; drafts_pending: number;
  outbox: Record<string, number>; reminders_due: number; mail: string;
}
export interface MailStatus { sending: string; from: string | null; smtp_host: string | null; any_recipient_allowed: boolean; allowed_domains: string[] | null; background_sender: boolean }

export interface Passage { chunk_id: string; section_id: string; policy_title: string; version: string; effective: string; heading: string; text: string }
export interface Statement { text: string; source_id: string; section_id: string; quote: string }
export interface PolicyAnswer { status: string; statements: Statement[]; passages: Passage[]; reasons: string[]; model: string; note: string }
