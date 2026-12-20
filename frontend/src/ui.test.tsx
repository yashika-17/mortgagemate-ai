import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Badge, Confirm, StatusBadge } from "./ui";

describe("StatusBadge", () => {
  it("uses plain words, not codes", () => {
    render(<><StatusBadge status="NEEDS_REVIEW" /><StatusBadge status="uncertain" /></>);
    expect(screen.getByText("Needs a look")).toBeTruthy();
    expect(screen.getByText("Uncertain")).toBeTruthy();
  });
  it("renders children in a badge", () => {
    render(<Badge tone="green">Sent</Badge>);
    expect(screen.getByText("Sent").className).toContain("badge-green");
  });
});

describe("Confirm", () => {
  it("does nothing until the person presses the confirm button", () => {
    const yes = vi.fn(); const no = vi.fn();
    render(<Confirm title="Send this message?" confirmText="Approve and send" onConfirm={yes} onCancel={no}>Text</Confirm>);
    expect(yes).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText("Approve and send"));
    expect(yes).toHaveBeenCalledOnce();
  });
  it("closes with Escape, without confirming", () => {
    const yes = vi.fn(); const no = vi.fn();
    render(<Confirm title="Delete?" confirmText="Delete" onConfirm={yes} onCancel={no}>Text</Confirm>);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(no).toHaveBeenCalledOnce();
    expect(yes).not.toHaveBeenCalled();
  });
});
