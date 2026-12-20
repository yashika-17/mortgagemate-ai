"""The workflow agent: one request, and the whole file is checked and a message is prepared.

    read_documents -> find_gaps --(nothing to ask)--> nothing_to_ask -> END
                          |
                          v
                    look_up_policy -> write_message -> check_message --(passed)--> save_draft -> END
                                           ^                |
                                           |-- try again ---|   (once; after that our fixed wording is used)

LangGraph runs this picture. Each box is a NODE: a function that reads the shared notebook (the
"state") and returns the lines it wants to add to it. Each arrow is an EDGE. Where the path depends on
what was found, a small function picks the next node (a "conditional edge").

WHO DECIDES WHAT?  The path, the gaps and the checks are plain Python. The AI does two jobs inside its
boxes: reading fields out of documents, and choosing friendly words. It cannot add steps or call tools.

WHERE IS THE HUMAN?  The graph ENDS by saving a draft with status "pending". Nothing here can send
anything. A person approves or rejects later (app/main.py), maybe days later and after a restart. That
is why the waiting lives in our database and not in a paused graph: a saved row survives restarts, can
be listed as a to-do queue, and the database guarantees that it is decided only once.
"""

import operator
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from app.borrower_message import (
    MESSAGE_SCHEMA,
    SYSTEM_PROMPT,
    MessageParts,
    build_prompt,
    check_parts,
    parse_reply,
    render,
    template_parts,
)
from app.field_extraction import extract_fields
from app.gaps import Gap, find_gaps
from app.llm import LlmError
from app.policy_index import PolicyIndex
from app.store import DocumentNotFoundError, MessageDraft

MAX_AI_ATTEMPTS = 2        # first try + one correction
MAX_DOCUMENTS_READ = 8     # per run, so one click can never use up a whole day's free AI requests


class AgentState(TypedDict, total=False):
    """The notebook passed from node to node."""

    borrower_id: str
    steps: Annotated[list[str], operator.add]  # "add" = each node's lines are appended, not replaced
    gaps: list[Gap]
    staff_notes: list[str]
    policy_text: dict[str, str]
    parts: MessageParts | None
    written_by: str
    attempts: int
    problems: list[str]
    draft: MessageDraft


@dataclass
class AgentResult:
    status: str                          # "draft_waiting" or "nothing_to_ask"
    steps: list[str]                     # what the agent did, in order, in plain words
    gaps: list[Gap] = field(default_factory=list)
    staff_notes: list[str] = field(default_factory=list)
    draft: MessageDraft | None = None


def build_agent(store, index: PolicyIndex, llm=None, today: Callable[[], date] = date.today):
    """Connect the nodes into a graph that can be run many times."""
    sections: dict[str, str] = {}
    for chunk in index.chunks:
        sections[chunk.section_id] = (sections.get(chunk.section_id, "") + "\n" + chunk.text).strip()

    def read_documents(state: AgentState) -> dict:
        """Have the AI read documents that nobody has read yet. Skipped when the AI is off."""
        if llm is None:
            return {"steps": ["AI is off: documents were not read into fields"]}
        waiting = [
            d
            for d in store.documents_for(state["borrower_id"])
            if d.fields_status == "not_run"
            and d.extracted_text.strip()
            and d.readability != "UNREADABLE"
            and d.predicted_type in (d.doc_type, "unknown")  # a document of the wrong type has none of the expected fields
        ]
        for document in waiting[:MAX_DOCUMENTS_READ]:
            result = extract_fields(document.extracted_text, document.doc_type, llm, today())
            try:
                store.save_extraction(state["borrower_id"], document.document_id, result)
            except DocumentNotFoundError:
                pass  # someone deleted it while the AI was reading: nothing to save
        steps = [f"read {min(len(waiting), MAX_DOCUMENTS_READ)} new document(s) with the AI"]
        if len(waiting) > MAX_DOCUMENTS_READ:
            steps.append(f"{len(waiting) - MAX_DOCUMENTS_READ} document(s) left for the next run")
        return {"steps": steps}

    def find(state: AgentState) -> dict:
        borrower_id = state["borrower_id"]
        gaps, notes = find_gaps(store.get(borrower_id), store.documents_for(borrower_id), today())
        return {
            "gaps": gaps,
            "staff_notes": notes,
            "steps": [f"found {len(gaps)} thing(s) to ask the borrower and {len(notes)} note(s) for staff"],
        }

    def nothing_to_ask(state: AgentState) -> dict:
        store.supersede_drafts(state["borrower_id"])  # an older message would now ask for things we already have
        return {"steps": ["nothing to ask the borrower, so no message was written"]}

    def look_up_policy(state: AgentState) -> dict:
        # Each gap already names its exact section, so we open that page directly. The search from Sprint 7
        # is for free questions; using it here would only add a chance of finding the wrong page.
        wanted = dict.fromkeys(gap.section_id for gap in state["gaps"])
        return {"policy_text": {s: sections[s] for s in wanted}, "steps": [f"looked up policy {', '.join(wanted)}"]}

    def write_message(state: AgentState) -> dict:
        attempts = state.get("attempts", 0) + 1
        template = {"parts": template_parts(state["gaps"]), "written_by": "template", "attempts": attempts}
        if llm is None:
            return {**template, "steps": ["wrote the message with our fixed wording (AI is off)"]}
        if attempts > MAX_AI_ATTEMPTS:
            return {**template, "steps": ["used our fixed wording, because the AI's versions did not pass the checks"]}
        prompt = build_prompt(state["gaps"], state["policy_text"], state.get("problems", []))
        try:
            raw = llm.complete_json(SYSTEM_PROMPT, prompt, MESSAGE_SCHEMA)
        except LlmError as error:
            return {**template, "steps": [f"used our fixed wording, because the AI failed: {error}"]}
        return {
            "parts": parse_reply(raw),
            "written_by": getattr(llm, "model", "") or "AI",
            "attempts": attempts,
            "steps": [f"the AI wrote the message (attempt {attempts})"],
        }

    def check_message(state: AgentState) -> dict:
        if state["parts"] is None:
            problems = ["it did not have the expected format"]
        else:
            problems = check_parts(state["parts"], state["gaps"], state["policy_text"])
        if problems and state["written_by"] == "template":
            # Our own wording broke our own rules: a programming mistake. Stop loudly instead of looping.
            raise RuntimeError(f"the fixed wording failed the checks: {problems}")
        return {"problems": problems, "steps": [f"checks: {'; '.join(problems)}" if problems else "checks passed"]}

    def save_draft(state: AgentState) -> dict:
        borrower = store.get(state["borrower_id"])
        body = render(state["parts"], borrower.name)
        draft = store.save_draft(
            MessageDraft(
                borrower_id=borrower.borrower_id,
                subject=state["parts"].subject,
                body=body,
                original_body=body,
                written_by=state["written_by"],
                gaps=[gap.as_dict() for gap in state["gaps"]],
                staff_notes=state["staff_notes"],
            )
        )
        return {"draft": draft, "steps": ["saved the draft; waiting for a person to approve it"]}

    graph = StateGraph(AgentState)
    graph.add_node("read_documents", read_documents)
    graph.add_node("find_gaps", find)
    graph.add_node("nothing_to_ask", nothing_to_ask)
    graph.add_node("look_up_policy", look_up_policy)
    graph.add_node("write_message", write_message)
    graph.add_node("check_message", check_message)
    graph.add_node("save_draft", save_draft)

    graph.add_edge(START, "read_documents")
    graph.add_edge("read_documents", "find_gaps")
    graph.add_conditional_edges(
        "find_gaps", lambda s: "look_up_policy" if s["gaps"] else "nothing_to_ask", ["look_up_policy", "nothing_to_ask"]
    )
    graph.add_edge("nothing_to_ask", END)
    graph.add_edge("look_up_policy", "write_message")
    graph.add_edge("write_message", "check_message")
    graph.add_conditional_edges(
        "check_message", lambda s: "write_message" if s["problems"] else "save_draft", ["write_message", "save_draft"]
    )
    graph.add_edge("save_draft", END)
    return graph.compile()


def run_agent(agent, borrower_id: str) -> AgentResult:
    # LangGraph can report every run, with its contents, to an outside service (LangSmith) if some
    # environment variable is set. Loan files must not leave this computer that way: always off.
    with tracing_context(enabled=False):
        state = agent.invoke({"borrower_id": borrower_id, "steps": []})
    draft = state.get("draft")
    return AgentResult(
        status="draft_waiting" if draft else "nothing_to_ask",
        steps=state["steps"],
        gaps=state["gaps"],
        staff_notes=state["staff_notes"],
        draft=draft,
    )


def is_out_of_date(draft: MessageDraft, store, today: date) -> bool:
    """Would the agent ask for different things now? (For example, the missing W-2 has arrived meanwhile.)"""
    gaps, _ = find_gaps(store.get(draft.borrower_id), store.documents_for(draft.borrower_id), today)
    return {gap.code for gap in gaps} != {gap["code"] for gap in draft.gaps}
