"use client";

import { useState } from "react";
import { ShieldAlert } from "lucide-react";
import { post } from "@/lib/api";
import type { AnswersCard, DriveCard, SheetCard } from "@/lib/api";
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

      {approval.card && "kind" in approval.card && approval.card.kind === "answers" ? (
        <AnswersCardTable card={approval.card} />
      ) : approval.card && "kind" in approval.card ? (
        <DriveCardTable card={approval.card} />
      ) : approval.card ? (
        <SheetCardTable card={approval.card} />
      ) : approval.tool === "wa_send" ? (
        <label className="mt-3 block text-[12.5px] text-ink-2">
          Message (you can edit it before sending)
          <textarea
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            rows={3}
            className="mt-1 w-full resize-y rounded-lg border border-line bg-surface px-3 py-2 text-[16px] text-ink outline-none focus:border-accent md:text-[14px]"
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
          className="rounded-lg bg-accent px-4 py-1.5 text-[14px] font-semibold text-white hover:bg-accent-deep disabled:opacity-60"
        >
          {busy === "approve" ? "Sending…" : approval.card ? "Yes, make the changes" : "Approve and send"}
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

/** Every answer that will be saved, beside what BSM AI goes by until now. */
function AnswersCardTable({ card }: { card: AnswersCard }) {
  return (
    <div className="scroll-thin mt-3 max-h-72 overflow-auto rounded-lg border border-line bg-surface">
      <table className="w-full text-left text-[13px]">
        <thead className="sticky top-0 bg-paper text-[12px] text-ink-3">
          <tr><th className="px-3 py-1.5 font-medium">Question</th><th className="px-3 py-1.5 font-medium">Until now</th><th className="px-3 py-1.5 font-medium">Answer</th></tr>
        </thead>
        <tbody className="divide-y divide-line">
          {card.rows.map((r) => (
            <tr key={r.key}>
              <td className="px-3 py-1.5">{r.stage && <b className="font-medium">{r.stage}: </b>}{r.ask}</td>
              <td className="px-3 py-1.5 text-ink-3">{r.before || "—"}</td>
              <td className="px-3 py-1.5 text-ink">{r.after}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Exactly the files that will change, and how. Nothing is deleted for good: "Trash" can be undone. */
function DriveCardTable({ card }: { card: DriveCard }) {
  return (
    <div className="mt-3">
      <p className="text-[12.5px] text-ink-2">Your Google Drive: {card.count} {card.count === 1 ? "action" : "actions"}</p>
      <div className="scroll-thin mt-2 max-h-72 overflow-auto rounded-lg border border-line bg-surface">
        <table className="w-full text-left text-[13px]">
          <thead className="sticky top-0 bg-paper text-[12px] text-ink-3">
            <tr>
              <th className="px-3 py-1.5 font-medium">File</th>
              <th className="px-3 py-1.5 font-medium">Action</th>
              <th className="px-3 py-1.5 font-medium">Before</th>
              <th className="px-3 py-1.5 font-medium">After</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {card.actions.map((a) => (
              <tr key={a.file_id}>
                <td className="px-3 py-1.5">
                  {a.link ? (
                    <a href={a.link} target="_blank" rel="noreferrer" className="text-accent underline-offset-2 hover:underline">
                      {a.file}
                    </a>
                  ) : (
                    a.file
                  )}
                  <span className="ml-1.5 text-[11.5px] text-ink-3">{a.kind}</span>
                </td>
                <td className="px-3 py-1.5">
                  {a.label}
                  {a.count ? <span className="text-ink-3"> ({a.count} jagah)</span> : null}
                </td>
                <td className="px-3 py-1.5 text-ink-3 line-through decoration-ink-3/40">{a.before}</td>
                <td className="whitespace-pre-wrap px-3 py-1.5 text-ink">{a.after || "(empty)"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function shown(value: string, formula: string) {
  return formula || value || "—";
}

/** Exactly the cells that will change: nothing outside this table is written. */
function SheetCardTable({ card }: { card: SheetCard }) {
  return (
    <div className="mt-3">
      <p className="text-[12.5px] text-ink-2">
        {card.spreadsheet} › {card.tab}: {card.count} {card.count === 1 ? "change" : "changes"}
      </p>
      {card.warnings.length > 0 && (
        <ul className="mt-1.5 space-y-0.5 text-[12.5px] text-attn">
          {card.warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      )}
      <div className="scroll-thin mt-2 max-h-72 overflow-auto rounded-lg border border-line bg-surface">
        <table className="w-full text-left text-[13px]">
          <thead className="sticky top-0 bg-paper text-[12px] text-ink-3">
            <tr>
              <th className="px-3 py-1.5 font-medium">Row</th>
              <th className="px-3 py-1.5 font-medium">Name</th>
              <th className="px-3 py-1.5 font-medium">Column</th>
              <th className="px-3 py-1.5 font-medium">Before</th>
              <th className="px-3 py-1.5 font-medium">After</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {card.rows.map((r) => (
              <tr key={r.cell}>
                <td className="px-3 py-1.5 text-ink-3 tabular-nums">{r.row}</td>
                <td className="px-3 py-1.5">{r.key}</td>
                <td className="px-3 py-1.5">{r.column}</td>
                <td className="px-3 py-1.5 font-mono text-[12px] text-ink-3 line-through decoration-ink-3/40">
                  {shown(r.before_value, r.before_formula)}
                </td>
                <td className="px-3 py-1.5 font-mono text-[12px] text-ink">{r.after || "(empty)"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
