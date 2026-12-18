"use client";

import { useCallback, useEffect, useState } from "react";
import { api, inr, post, timeAgo } from "@/lib/api";
import { btnGhost, btnPrimary, ErrorNote, Page, Section } from "@/components/Page";
import { can, useMe } from "@/lib/access";

type Summary = {
  runs: number;
  ok: number;
  failed: number;
  stopped: number;
  flagged: number;
  avg_seconds: number;
  p90_seconds: number;
  cost_inr: number;
  thumbs_down: number;
  days: number;
};

type RunRow = {
  id: string;
  ts: number;
  source: string;
  user_email: string;
  bot: string;
  question: string;
  status: "ok" | "error" | "crash" | "stopped";
  error: string;
  models: string[] | null;
  flags: string[] | null;
  steps: number;
  seconds: number;
  cost_inr: number;
  tool_count: number;
  rating: number | null;
  feedback_note: string | null;
};

type ToolStep = { id: string; name: string; input: unknown; ok?: boolean; ms?: number; rows?: number; error?: string; result?: unknown };
type RunDetail = RunRow & { answer: string; route: Record<string, unknown> | null; tools: ToolStep[] | null; conversation_id: string };

type Check = { check: string; ok: boolean; detail: string };
type CaseResult = {
  id: string;
  area: string;
  question: string;
  passed: boolean;
  checks: Check[];
  answer: string;
  tools: string[];
  models: string[];
  run_id: string;
  seconds: number;
  cost_inr: number;
};
type Suite = {
  id: string;
  ts: number;
  model: string;
  status: "running" | "done" | "failed";
  passed: number;
  total: number;
  cost_inr: number;
  seconds: number;
  error: string;
  started_by: string;
  results?: CaseResult[];
};
type EvalList = { cases: { id: string; area: string; question: string }[]; suites: Suite[] };

const FILTERS = [
  { key: "", label: "All" },
  { key: "problems", label: "Failed" },
  { key: "flagged", label: "Flagged" },
  { key: "down", label: "👎" },
  { key: "eval", label: "Evals" },
] as const;
type FilterKey = (typeof FILTERS)[number]["key"];

function query(f: FilterKey) {
  if (f === "flagged") return "?flagged=1";
  if (f === "down") return "?rating=down";
  if (f === "eval") return "?source=eval";
  if (f === "problems") return "?status=error";
  return "";
}

export default function LogsPage() {
  const [tab, setTab] = useState<"runs" | "evals">("runs");
  return (
    <Page
      title="Run logs & evals"
      intro="A record of every question: which tools ran, how long it took, what it cost and what went wrong. Evals test the agent: fixed questions, sample data, checked by plain rules."
      actions={
        <div role="tablist" className="flex rounded-lg border border-line-strong bg-surface p-0.5 text-[13.5px]">
          {(["runs", "evals"] as const).map((t) => (
            <button
              key={t}
              role="tab"
              aria-selected={tab === t}
              onClick={() => setTab(t)}
              className={`rounded-md px-3 py-1 font-medium ${tab === t ? "bg-accent text-white" : "text-ink-2 hover:text-ink"}`}
            >
              {t === "runs" ? "Runs" : "Evals"}
            </button>
          ))}
        </div>
      }
    >
      {tab === "runs" ? <Runs /> : <Evals />}
    </Page>
  );
}

// ---- Runs -------------------------------------------------------------------------

function Runs() {
  const [filter, setFilter] = useState<FilterKey>("");
  const [data, setData] = useState<{ summary: Summary; runs: RunRow[] } | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  const load = useCallback(async (f: FilterKey) => {
    setError("");
    try {
      if (f === "problems") {
        const [a, b] = await Promise.all([
          api<{ summary: Summary; runs: RunRow[] }>("/api/runs?status=error"),
          api<{ summary: Summary; runs: RunRow[] }>("/api/runs?status=crash"),
        ]);
        setData({ summary: a.summary, runs: [...a.runs, ...b.runs].sort((x, y) => y.ts - x.ts) });
      } else {
        setData(await api(`/api/runs${query(f)}`));
      }
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- loading data for the chosen filter
    load(filter);
  }, [filter, load]);

  if (error) return <ErrorNote text={`Could not load the logs: ${error}`} />;
  if (!data) return <p className="text-[14px] text-ink-3">Loading…</p>;
  const s = data.summary;

  return (
    <>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Tile label={`Questions (${s.days} days)`} value={s.runs.toLocaleString("en-IN")} note={`${inr(s.cost_inr)} spent`} />
        <Tile
          label="Failed"
          value={s.failed.toLocaleString("en-IN")}
          note={s.runs ? `${((s.failed / s.runs) * 100).toFixed(1)}% · ${s.stopped} stopped midway` : "—"}
          state={s.failed ? "bad" : "ok"}
        />
        <Tile
          label="Flagged by checks"
          value={s.flagged.toLocaleString("en-IN")}
          note={`${s.thumbs_down} 👎 from users`}
          state={s.flagged || s.thumbs_down ? "attn" : "ok"}
        />
        <Tile label="Answer time" value={`${s.avg_seconds.toFixed(1)}s`} note={`9 in 10 questions within ${s.p90_seconds.toFixed(1)}s`} />
      </div>

      <Section title="Runs" note="Eval runs are not counted above. Records are kept for 90 days.">
        <div className="mb-3 flex flex-wrap gap-1.5">
          {FILTERS.map((f) => (
            <button
              key={f.key}
              onClick={() => setFilter(f.key)}
              aria-pressed={filter === f.key}
              className={`rounded-full border px-3 py-1 text-[13px] ${
                filter === f.key ? "border-accent bg-accent text-white" : "border-line-strong bg-surface text-ink-2 hover:text-ink"
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>
        {data.runs.length === 0 ? (
          <p className="rounded-xl border border-line bg-surface px-5 py-6 text-[14px] text-ink-3">
            No runs yet. Ask a question in chat and it shows up here.
          </p>
        ) : (
          <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line bg-surface">
            {data.runs.map((r) => (
              <li key={r.id}>
                <button
                  onClick={() => setOpen(open === r.id ? null : r.id)}
                  aria-expanded={open === r.id}
                  className="flex w-full items-start gap-3 px-4 py-3 text-left hover:bg-paper"
                >
                  <StatusDot status={r.status} />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[14px] font-medium">{r.question || "(empty question)"}</p>
                    <p className="mt-0.5 flex flex-wrap gap-x-3 text-[12.5px] text-ink-3">
                      <span>{timeAgo(r.ts)}</span>
                      <span>{r.source === "chat" ? r.user_email || "password login" : r.source}</span>
                      <span>{(r.models ?? []).join(", ") || "—"}</span>
                      <span>
                        {r.tool_count} tools · {r.seconds.toFixed(1)}s · {inr(r.cost_inr)}
                      </span>
                    </p>
                    {(r.flags?.length || r.rating) && (
                      <p className="mt-1 flex flex-wrap gap-1.5">
                        {r.rating !== null && r.rating < 0 && <Chip tone="bad">👎 {r.feedback_note || ""}</Chip>}
                        {r.flags?.map((f) => (
                          <Chip key={f} tone="attn">
                            {flagLabel(f)}
                          </Chip>
                        ))}
                      </p>
                    )}
                  </div>
                  <span className="font-mono text-[11.5px] text-ink-3">{r.id}</span>
                </button>
                {open === r.id && <RunDetailView id={r.id} />}
              </li>
            ))}
          </ul>
        )}
      </Section>
    </>
  );
}

function flagLabel(f: string) {
  if (f.startsWith("numbers_not_in_data")) return `Number not found in the data: ${f.split(": ")[1] ?? ""}`;
  if (f === "gave_up") return "Short 'not found' answer";
  if (f === "english_reply") return "Answered in a different language";
  if (f.startsWith("tool_errors")) return `Tool errors: ${f.split(": ")[1] ?? ""}`;
  return f;
}

function RunDetailView({ id }: { id: string }) {
  const [r, setR] = useState<RunDetail | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api<RunDetail>(`/api/runs/${id}`).then(setR).catch((e) => setError(e.message));
  }, [id]);
  if (error) return <div className="px-4 pb-4"><ErrorNote text={error} /></div>;
  if (!r) return <p className="px-4 pb-4 text-[13px] text-ink-3">Loading…</p>;
  return (
    <div className="space-y-4 border-t border-line bg-paper/60 px-4 py-4 text-[13.5px]">
      {r.error && <ErrorNote text={r.error.split("\n").slice(-3).join(" ")} />}
      {r.route && (
        <p className="text-ink-2">
          Route: <b>{String(r.route.intent ?? "")}</b> · {String(r.route.router ?? "")} · {String(r.route.reason ?? "")}
        </p>
      )}
      <div>
        <p className="mb-1.5 font-medium">Tools ({r.tools?.length ?? 0})</p>
        {!r.tools?.length ? (
          <p className="text-ink-3">No tools ran.</p>
        ) : (
          <ol className="space-y-2">
            {r.tools.map((t, i) => (
              <li key={t.id || i} className="rounded-lg border border-line bg-surface px-3 py-2">
                <p className="flex flex-wrap items-center gap-2">
                  <span className={`font-mono font-medium ${t.ok === false ? "text-bad" : ""}`}>{t.name}</span>
                  <span className="text-[12px] text-ink-3">
                    {t.ok === false ? "fail" : "ok"}
                    {t.ms !== undefined ? ` · ${t.ms} ms` : ""}
                    {t.rows ? ` · ${t.rows} rows` : ""}
                  </span>
                </p>
                <pre className="mt-1 max-h-24 overflow-auto font-mono text-[11.5px] whitespace-pre-wrap text-ink-2">{JSON.stringify(t.input)}</pre>
                {t.error && <p className="mt-1 text-[12.5px] text-bad">{t.error}</p>}
              </li>
            ))}
          </ol>
        )}
      </div>
      <div>
        <p className="mb-1.5 font-medium">Answer</p>
        <p className="max-h-60 overflow-auto rounded-lg border border-line bg-surface px-3 py-2 whitespace-pre-wrap">{r.answer || "—"}</p>
      </div>
    </div>
  );
}

// ---- Evals ------------------------------------------------------------------------

function Evals() {
  const [list, setList] = useState<EvalList | null>(null);
  const [suite, setSuite] = useState<Suite | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [models, setModels] = useState<{ id: string; label: string }[]>([]);
  const [model, setModel] = useState("auto");

  const loadList = useCallback(() => api<EvalList>("/api/evals").then(setList).catch((e) => setError(e.message)), []);
  const openSuite = useCallback((id: string) => api<Suite>(`/api/evals/${id}`).then(setSuite).catch((e) => setError(e.message)), []);

  useEffect(() => {
    loadList();
    api<{ models: { id: string; label: string; has_key: boolean; enabled: boolean }[] }>("/api/models")
      .then((m) => setModels(m.models.filter((x) => x.has_key && x.enabled)))
      .catch(() => {});
  }, [loadList]);

  // While a suite runs, refresh it every few seconds.
  useEffect(() => {
    if (suite?.status !== "running") return;
    const t = setTimeout(() => {
      openSuite(suite.id);
      loadList();
    }, 4000);
    return () => clearTimeout(t);
  }, [suite, openSuite, loadList]);

  async function run() {
    setBusy(true);
    setError("");
    try {
      const { id } = await post<{ id: string }>("/api/evals/run", { model });
      await openSuite(id);
      loadList();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function downloadFeedback() {
    try {
      const { cases } = await api<{ cases: unknown[] }>("/api/evals/feedback-cases");
      const blob = new Blob([JSON.stringify({ cases }, null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "thumbs-down-cases.json";
      a.click();
      URL.revokeObjectURL(a.href);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const edit = can(useMe(), "logs", "edit");
  const running = list?.suites.some((s) => s.status === "running");

  return (
    <>
      {error && <ErrorNote text={error} />}
      <div className="flex flex-wrap items-end gap-3 rounded-xl border border-line bg-surface px-5 py-4">
        <div className="w-full min-w-0 lg:w-auto lg:flex-1">
          <p className="text-[15px] font-medium">{list ? `${list.cases.length} questions` : "…"} on sample data</p>
          <p className="mt-0.5 text-[13px] text-ink-3">
            A fake Drive and sample ERP. Approval cards are always rejected: nothing is sent or changed. Every question goes to the real model,
            so it uses a little budget/quota.
          </p>
        </div>
        <label className="text-[13px] text-ink-2">
          Model{" "}
          <select
            value={model}
            onChange={(e) => setModel(e.target.value)}
            className="ml-1 rounded-lg border border-line-strong bg-surface px-2 py-1.5 text-[13.5px]"
          >
            <option value="auto">Auto (router)</option>
            {models.map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </select>
        </label>
        {edit && <button className={btnPrimary} onClick={run} disabled={busy || running}>
          {running ? "Running…" : "Run evals"}
        </button>}
        <button className={btnGhost} onClick={downloadFeedback} title="Answers marked 👎, as draft eval cases">
          👎 questions (JSON)
        </button>
      </div>

      {suite && <SuiteView suite={suite} />}

      <Section title="Past eval runs">
        {!list?.suites.length ? (
          <p className="text-[14px] text-ink-3">No evals have run yet.</p>
        ) : (
          <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line bg-surface">
            {list.suites.map((s) => (
              <li key={s.id}>
                <button onClick={() => openSuite(s.id)} className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-[14px] hover:bg-paper">
                  <Score passed={s.passed} total={s.total} status={s.status} />
                  <span className="flex-1 text-ink-2">
                    {s.model} · {timeAgo(s.ts)} · {inr(s.cost_inr)} · {Math.round(s.seconds)}s
                    {s.error ? ` · ${s.error}` : ""}
                  </span>
                  <span className="font-mono text-[11.5px] text-ink-3">{s.id}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </Section>
    </>
  );
}

function SuiteView({ suite }: { suite: Suite }) {
  const [open, setOpen] = useState<string | null>(null);
  const results = suite.results ?? [];
  return (
    <Section title={`Eval run ${suite.id}`} note={`${suite.model} · ${suite.status === "running" ? "running" : suite.status}`}>
      <div className="mb-3 flex items-center gap-3">
        <Score passed={suite.passed} total={suite.total} status={suite.status} big />
        <p className="text-[13px] text-ink-3">
          {results.length}/{suite.total} questions done · {inr(suite.cost_inr)} · {Math.round(suite.seconds)}s
        </p>
      </div>
      <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line bg-surface">
        {results.map((r) => (
          <li key={r.id}>
            <button
              onClick={() => setOpen(open === r.id ? null : r.id)}
              aria-expanded={open === r.id}
              className="flex w-full items-start gap-3 px-4 py-2.5 text-left hover:bg-paper"
            >
              <Chip tone={r.passed ? "ok" : "bad"}>{r.passed ? "Pass" : "Fail"}</Chip>
              <div className="min-w-0 flex-1">
                <p className="text-[14px]">{r.question}</p>
                <p className="mt-0.5 text-[12.5px] text-ink-3">
                  {r.id} · {r.tools.join(", ") || "no tools"} · {r.seconds.toFixed(1)}s
                </p>
                {!r.passed && (
                  <p className="mt-1 flex flex-wrap gap-1.5">
                    {r.checks
                      .filter((c) => !c.ok)
                      .map((c) => (
                        <Chip key={c.check} tone="bad">
                          ✗ {c.check}
                        </Chip>
                      ))}
                  </p>
                )}
              </div>
            </button>
            {open === r.id && (
              <div className="space-y-3 border-t border-line bg-paper/60 px-4 py-3 text-[13.5px]">
                <ul className="space-y-1">
                  {r.checks.map((c) => (
                    <li key={c.check} className={c.ok ? "text-ink-2" : "text-bad"}>
                      {c.ok ? "✓" : "✗"} {c.check}
                      {c.detail && <span className="text-ink-3"> · {c.detail}</span>}
                    </li>
                  ))}
                </ul>
                <p className="max-h-52 overflow-auto rounded-lg border border-line bg-surface px-3 py-2 whitespace-pre-wrap">{r.answer || "—"}</p>
                <p className="text-[12px] text-ink-3">Run log id: {r.run_id}</p>
              </div>
            )}
          </li>
        ))}
        {suite.status === "running" && <li className="px-4 py-3 text-[13px] text-ink-3">Running the next question…</li>}
      </ul>
    </Section>
  );
}

// ---- small pieces -----------------------------------------------------------------

function Tile({ label, value, note, state }: { label: string; value: string; note: string; state?: "ok" | "attn" | "bad" }) {
  return (
    <div className="rounded-xl border border-line bg-surface px-5 py-4">
      <p className="text-[13px] text-ink-2">{label}</p>
      <p className="mt-1 text-[26px] font-semibold tracking-tight" style={state && state !== "ok" ? { color: `var(--${state})` } : undefined}>
        {value}
      </p>
      <p className="mt-0.5 text-[12.5px] text-ink-3">{note}</p>
    </div>
  );
}

function StatusDot({ status }: { status: RunRow["status"] }) {
  const tone = status === "ok" ? "ok" : status === "stopped" ? "attn" : "bad";
  const label = { ok: "OK", error: "Error", crash: "Crash", stopped: "Stopped" }[status];
  return (
    <span className="mt-0.5 flex w-14 flex-none items-center gap-1.5 text-[12px] font-medium" style={{ color: `var(--${tone})` }}>
      <span className="size-2 rounded-full" style={{ background: `var(--${tone})` }} aria-hidden />
      {label}
    </span>
  );
}

function Chip({ tone, children }: { tone: "ok" | "attn" | "bad"; children: React.ReactNode }) {
  return (
    <span className="inline-flex max-w-full items-center truncate rounded-full px-2 py-0.5 text-[12px] font-medium" style={{ background: `var(--${tone}-soft)`, color: `var(--${tone})` }}>
      {children}
    </span>
  );
}

function Score({ passed, total, status, big }: { passed: number; total: number; status: Suite["status"]; big?: boolean }) {
  const pct = total ? passed / total : 0;
  const tone = status === "failed" ? "bad" : pct >= 0.8 ? "ok" : pct >= 0.6 ? "attn" : "bad";
  return (
    <span className={`font-semibold tabular-nums ${big ? "text-[26px]" : "w-16 text-[14px]"}`} style={{ color: `var(--${tone})` }}>
      {passed}/{total}
    </span>
  );
}
