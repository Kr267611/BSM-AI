"use client";

import { useState } from "react";
import { ChevronDown, RefreshCw } from "lucide-react";
import { errText } from "@/components/DepartmentScore";
import { card } from "@/components/Num";
import { ErrorNote, Section, btnGhost, inputCls } from "@/components/Page";
import { Waiting } from "@/components/Waiting";
import { post, timeAgo } from "@/lib/api";
import { bookNote, broken, facts, found, holds, links, sums, whatItIs, type Book, type BookColumn, type BookSheet, type BookTab } from "@/lib/fmsBook";
import { useKept } from "@/lib/useKept";

/** Every tab of a system's sheets as BSM AI understood it: what it is for, its columns and how each is worked out. */
export default function SheetBook({ systemId, edit }: { systemId: string; edit: boolean }) {
  const path = `/api/fms/systems/${systemId}/book`;
  const { data, error, load } = useKept<Book>(path);
  const [again, setAgain] = useState<Book | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState("");
  const [want, setWant] = useState("");
  const book = again ?? data;

  async function read() {
    setBusy(true);
    setFailed("");
    try {
      setAgain(await post<Book>(path));
    } catch (e) {
      setFailed(errText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section title="Every tab of this sheet" note="BSM AI reads all tabs, columns, rows and formulas once a day, and Ask FMS answers from it. The Google Sheet is only read.">
      {!book ? <Waiting what="tabs" error={error} retry={load} /> : (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <input type="search" aria-label="Find a tab, column or formula" placeholder="Find a tab, column or formula" className={`${inputCls} min-w-0 flex-1`}
              value={want} onChange={(e) => setWant(e.target.value)} />
            {edit && (
              <button className={btnGhost} onClick={read} disabled={busy}>
                <span className="inline-flex items-center gap-1.5"><RefreshCw size={13} aria-hidden className={busy ? "animate-spin motion-reduce:animate-none" : ""} /> {busy ? "Reading all tabs…" : "Read again now"}</span>
              </button>
            )}
          </div>
          {failed && <div className="mt-3"><ErrorNote text={failed} /></div>}
          <div className="mt-4 space-y-6">
            {book.sheets.map((s, i) => <OneSheet key={i} sheet={s} want={want} />)}
          </div>
        </>
      )}
    </Section>
  );
}

function OneSheet({ sheet: s, want }: { sheet: BookSheet; want: string }) {
  const hits = found(s.tabs, want);
  const searching = Boolean(want.trim());
  const note = bookNote(s);
  return (
    <div>
      {s.sheet && <h3 className="mb-1 text-[14px] font-semibold">Sheet {s.sheet}</h3>}
      {note && <p className="text-[14px] text-ink-2">{note}</p>}
      {s.error && <ErrorNote text={s.error} />}
      {s.tabs.length > 0 && (
        <>
          <p role="status" className="mb-2 text-[13px] text-ink-3">
            {searching ? `Found in ${hits.length} of ${s.tabs.length} tabs` : `${sums(s.tabs)}${s.at ? ` · read ${timeAgo(s.at)}` : ""}`}
          </p>
          {s.used_by_systems.length > 0 && <p className="mb-2 text-[13px] text-ink-2">Other systems take data from this sheet: {s.used_by_systems.join(", ")}</p>}
          {hits.length > 0 && (
            <ul className={`${card} divide-y divide-line`}>
              {hits.map((h) => <TabRow key={`${h.tab.tab}|${searching}`} tab={h.tab} columns={h.columns} start={searching && h.columns.length < h.tab.columns.length} />)}
            </ul>
          )}
        </>
      )}
    </div>
  );
}

function TabRow({ tab, columns, start }: { tab: BookTab; columns: BookColumn[]; start: boolean }) {
  const [open, setOpen] = useState(start);
  const errors = broken(tab);
  const more = links(tab);
  const empty = !tab.columns.length && !tab.lines?.length;
  return (
    <li>
      <button aria-expanded={open} disabled={empty} className="flex w-full items-start gap-2 px-3 py-2.5 text-left enabled:hover:bg-paper" onClick={() => setOpen(!open)}>
        <ChevronDown size={15} aria-hidden className={`mt-1 flex-none transition-transform motion-reduce:transition-none ${open ? "" : "-rotate-90"} ${empty ? "invisible" : "text-ink-3"}`} />
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-baseline gap-x-2">
            <span className="text-[14.5px] font-medium break-words">{tab.tab.trim() || "(no name)"}</span>
            <span className="text-[13px] text-ink-2">{whatItIs(tab)}</span>
          </span>
          {facts(tab) && <span className="block text-[13px] text-ink-3">{facts(tab)}{errors > 0 && <span className="text-attn"> · {errors} {errors === 1 ? "cell shows" : "cells show"} an error</span>}</span>}
        </span>
      </button>
      {open && (
        <div className="px-3 pb-4 sm:pl-9">
          {more.map((l) => <p key={l} className="text-[13px] break-words text-ink-2">{l}</p>)}
          {columns.length < tab.columns.length && <p className="text-[13px] text-ink-3">Only the columns with your words:</p>}
          {columns.length > 0 && <ul className="mt-2 space-y-2.5">{columns.map((c) => <Column key={c.col} column={c} />)}</ul>}
          {!!tab.lines?.length && <ul className="mt-2 max-w-[80ch] space-y-1 text-[13.5px] text-ink-2">{tab.lines.map((l, i) => <li key={i} className="break-words">{l}</li>)}</ul>}
        </div>
      )}
    </li>
  );
}

function Column({ column: c }: { column: BookColumn }) {
  return (
    <li className="flex gap-3 text-[13.5px]">
      <span className="w-7 flex-none text-right text-[12.5px] text-ink-3">{c.col}</span>
      <div className="min-w-0 flex-1">
        <p className="break-words"><span className="font-medium">{c.name}</span> <span className="text-ink-3">{holds(c)}</span></p>
        <p className="break-words text-ink-2">{c.how}{c.errors ? <span className="text-attn"> · {c.errors} with an error</span> : null}</p>
        {c.formula && <code className="mt-0.5 block font-mono text-[12px] break-words text-ink-3">{c.formula}</code>}
      </div>
    </li>
  );
}
