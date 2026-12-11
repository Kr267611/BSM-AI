"use client";

import { useState } from "react";
import { ShieldAlert } from "lucide-react";
import { post } from "@/lib/api";
import type { ApprovalStep } from "@/lib/turns";

export function ApprovalCard({ approval }: { approval: ApprovalStep }) {
  const [message, setMessage] = useState(String(approval.input.message ?? ""));
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState("");
  const recipients = Array.isArray(approval.input.to) ? (approval.input.to as string[]) : [];

  async function decide(decision: "approve" | "reject") {
    setBusy(decision);
    setError("");
    try {
      const edited = approval.tool === "wa_send" ? { ...approval.input, message } : undefined;
      await post(`/api/approvals/${approval.approval_id}`, { decision, input: edited });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not send the approval");
      setBusy(null);
    }
  }

  return (
    <section
      aria-label="Approval needed"
      className="mt-3 max-w-[640px] rounded-xl border border-attn/40 bg-attn-soft px-4 py-3.5"
    >
      <h3 className="flex items-center gap-2 text-[14px] font-semibold text-attn">
        <ShieldAlert size={16} /> Approval needed
      </h3>
      <p className="mt-1 text-[14px] text-ink">{approval.summary}</p>

      {recipients.length > 0 && (
        <ul className="mt-2.5 flex flex-wrap gap-1.5">
          {recipients.map((r) => (
            <li key={r} className="rounded-full bg-surface px-2.5 py-0.5 text-[12.5px] text-ink-2">
              {r}
            </li>
          ))}
        </ul>
      )}

      {approval.tool === "wa_send" ? (
        <label className="mt-3 block text-[12.5px] text-ink-2">
          Message (you can edit it before sending)
          <textarea
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            rows={3}
            className="mt-1 w-full resize-y rounded-lg border border-line bg-surface px-3 py-2 text-[16px] text-ink outline-none focus:border-indigo md:text-[14px]"
          />
        </label>
      ) : (
        <pre className="mt-3 overflow-x-auto rounded-lg bg-surface px-3 py-2 text-[12.5px] text-ink-2">
          {JSON.stringify(approval.input, null, 2)}
        </pre>
      )}

      {error && <p className="mt-2 text-[13px] text-bad">{error}</p>}

      <div className="mt-3 flex gap-2">
        <button
          onClick={() => decide("approve")}
          disabled={busy !== null}
          className="rounded-lg bg-indigo px-4 py-1.5 text-[14px] font-semibold text-white hover:bg-indigo-deep disabled:opacity-60"
        >
          {busy === "approve" ? "Sending…" : "Approve and send"}
        </button>
        <button
          onClick={() => decide("reject")}
          disabled={busy !== null}
          className="rounded-lg border border-line-strong bg-surface px-4 py-1.5 text-[14px] font-medium hover:bg-paper disabled:opacity-60"
        >
          Cancel
        </button>
      </div>
    </section>
  );
}
