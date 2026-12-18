"use client";

import Link from "next/link";
import { can, useMe } from "@/lib/access";
import { useEffect, useState } from "react";
import { api, del, post, put, BOTS_CHANGED, DEFAULT_BOT, type Bot, type ModelsResponse } from "@/lib/api";
import { useBots } from "@/lib/useBots";
import { BotMark } from "@/components/Sidebar";
import { btnGhost, btnPrimary, ErrorNote, inputCls, Page } from "@/components/Page";

type PluginLite = { id: string; name: string; status: string };
type Draft = Omit<Bot, "id" | "builtin"> & { id?: string; builtin?: boolean };

const COLORS = ["#d9a441", "#4fb3a9", "#e07a8f", "#6fa8dc", "#9cc36b", "#c39bd3"];

const EMPTY: Draft = { name: "", description: "", color: COLORS[3], instructions: "", plugins: null, model: "auto", starters: [] };

export default function BotsPage() {
  const bots = useBots();
  const [plugins, setPlugins] = useState<PluginLite[]>([]);
  const [models, setModels] = useState<{ id: string; label: string }[]>([]);
  const me = useMe();
  const edit = can(me, "bots", "edit");
  const [editing, setEditing] = useState<Draft | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<PluginLite[]>("/api/plugins").then((p) => setPlugins(p.filter((x) => x.status !== "not_connected"))).catch(() => {});
    api<ModelsResponse>("/api/models").then((r) => setModels(r.models.filter((m) => m.provider !== "demo"))).catch(() => {});
  }, []);

  async function save(d: Draft) {
    setError("");
    const body = { name: d.name, description: d.description, color: d.color, instructions: d.instructions, plugins: d.plugins, model: d.model, starters: d.starters };
    try {
      if (d.id) await put(`/api/bots/${d.id}`, body);
      else await post("/api/bots", body);
      setEditing(null);
      window.dispatchEvent(new Event(BOTS_CHANGED));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function remove(b: Bot) {
    if (!confirm(`Remove the '${b.name}' bot? Its past chats are kept.`)) return;
    try {
      await del(`/api/bots/${b.id}`);
      setEditing(null);
      window.dispatchEvent(new Event(BOTS_CHANGED));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <Page
      title="Bots"
      intro="Each bot has one job, with its own instructions, connectors and model. A bot only sees the tools of its connectors, and anything that writes still needs your approval."
      actions={
        !editing && edit && (
          <button className={btnPrimary} onClick={() => setEditing({ ...EMPTY })}>
            New bot
          </button>
        )
      }
    >
      {error && <div className="mb-5"><ErrorNote text={error} /></div>}
      {editing && !editing.id && <BotForm draft={editing} plugins={plugins} models={models} onSave={save} onCancel={() => setEditing(null)} />}
      <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line bg-surface">
        {bots.map((b) =>
          editing?.id === b.id ? (
            <li key={b.id} className="p-5">
              <BotForm draft={editing} plugins={plugins} models={models} onSave={save} onCancel={() => setEditing(null)} onDelete={b.builtin ? undefined : () => remove(b)} />
            </li>
          ) : (
            <li key={b.id} className="flex flex-wrap items-start gap-4 px-5 py-4">
              <BotMark bot={b} size={32} />
              <div className="min-w-[240px] flex-1">
                <h2 className="text-[15px] font-semibold">{b.name}</h2>
                <p className="mt-0.5 max-w-[62ch] text-[14px] text-ink-2">{b.description}</p>
                <p className="mt-2 text-[12.5px] text-ink-3">
                  {b.plugins === null ? "All enabled connectors" : `Connectors: ${b.plugins.map((p) => plugins.find((x) => x.id === p)?.name ?? p).join(", ")}`}
                  {". "}
                  Model: {b.model === "auto" ? "Auto" : (models.find((m) => m.id === b.model)?.label ?? b.model)}
                </p>
                {!edit && b.instructions && (
                  <details className="mt-2 text-[13.5px] text-ink-2">
                    <summary className="cursor-pointer text-ink-3 hover:text-ink">Instructions</summary>
                    <p className="mt-1.5 max-w-[70ch] whitespace-pre-wrap">{b.instructions}</p>
                  </details>
                )}
              </div>
              <div className="flex items-center gap-2 pt-0.5">
                {can(me, "chat") && <Link href={b.id === DEFAULT_BOT ? "/" : `/?bot=${b.id}`} className={btnGhost}>
                  Open chat
                </Link>}
                {edit && <button className={btnGhost} onClick={() => setEditing({ ...b })}>
                  Edit
                </button>}
              </div>
            </li>
          ),
        )}
      </ul>
    </Page>
  );
}

function BotForm(props: {
  draft: Draft;
  plugins: PluginLite[];
  models: { id: string; label: string }[];
  onSave: (d: Draft) => void;
  onCancel: () => void;
  onDelete?: () => void;
}) {
  const [d, setD] = useState<Draft>(props.draft);
  const [starters, setStarters] = useState(props.draft.starters.join("\n"));
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setD((x) => ({ ...x, [k]: v }));
  const all = d.plugins === null;

  function togglePlugin(id: string, on: boolean) {
    const cur = d.plugins ?? props.plugins.map((p) => p.id);
    set("plugins", on ? [...new Set([...cur, id])] : cur.filter((p) => p !== id));
  }

  return (
    <form
      className="mb-6 grid gap-4 rounded-xl border border-line bg-surface p-5"
      onSubmit={(e) => {
        e.preventDefault();
        props.onSave({ ...d, starters: starters.split("\n").map((s) => s.trim()).filter(Boolean) });
      }}
    >
      <div className="grid gap-4 sm:grid-cols-[1fr_auto]">
        <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
          Name
          <input className={inputCls} value={d.name} onChange={(e) => set("name", e.target.value)} placeholder="e.g. Purchase Bot" required maxLength={40} />
        </label>
        <fieldset className="grid gap-1.5 text-[13px] font-medium text-ink-2">
          <legend className="mb-1.5">Colour</legend>
          <div className="flex gap-1.5">
            {COLORS.map((c) => (
              <button
                key={c}
                type="button"
                aria-label={`Colour ${c}`}
                aria-pressed={d.color === c}
                onClick={() => set("color", c)}
                className={`size-8 rounded-md ${d.color === c ? "ring-2 ring-accent ring-offset-2" : ""}`}
                style={{ background: c }}
              />
            ))}
          </div>
        </fieldset>
      </div>
      <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
        Job in one line
        <input className={inputCls} value={d.description} onChange={(e) => set("description", e.target.value)} placeholder="e.g. PO routes, quotation and rate-list checks" maxLength={200} />
      </label>
      <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
        Instructions (how the bot should work)
        <textarea className={`${inputCls} min-h-[160px] font-normal`} value={d.instructions} onChange={(e) => set("instructions", e.target.value)} placeholder="You are the Purchase Bot. For every PO, state its route..." />
      </label>
      <fieldset className="text-[13px] font-medium text-ink-2">
        <legend className="mb-2">Connectors (what the bot can use)</legend>
        <label className="mb-2 flex items-center gap-2 font-normal text-ink">
          <input type="checkbox" checked={all} onChange={(e) => set("plugins", e.target.checked ? null : props.plugins.map((p) => p.id))} />
          All enabled connectors
        </label>
        {!all && (
          <div className="flex flex-wrap gap-x-5 gap-y-2">
            {props.plugins.map((p) => (
              <label key={p.id} className="flex items-center gap-2 font-normal text-ink">
                <input type="checkbox" checked={d.plugins?.includes(p.id) ?? false} onChange={(e) => togglePlugin(p.id, e.target.checked)} />
                {p.name}
              </label>
            ))}
          </div>
        )}
      </fieldset>
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
          Model
          <select className={inputCls} value={d.model} onChange={(e) => set("model", e.target.value)}>
            <option value="auto">Auto (picked per question)</option>
            {props.models.map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </select>
        </label>
        <label className="grid gap-1.5 text-[13px] font-medium text-ink-2">
          Starter questions (one per line)
          <textarea className={`${inputCls} min-h-[84px] font-normal`} value={starters} onChange={(e) => setStarters(e.target.value)} />
        </label>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <button type="submit" className={btnPrimary}>
          Save
        </button>
        <button type="button" className={btnGhost} onClick={props.onCancel}>
          Cancel
        </button>
        {props.onDelete && (
          <button type="button" className="ml-auto text-[13.5px] font-medium text-bad hover:underline" onClick={props.onDelete}>
            Delete bot
          </button>
        )}
      </div>
    </form>
  );
}
