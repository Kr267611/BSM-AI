"use client";

import { useCallback, useEffect, useState } from "react";
import { api, timeAgo, type DriveChange, type SheetChange } from "@/lib/api";
import { ErrorNote, Page, Section } from "@/components/Page";
import { UndoPlanButton } from "@/components/SheetChanges";

type Group = {
  plan_id: string;
  at: number;
  who: string;
  sheet: string;
  tab: string;
  undone: boolean;
  rows: SheetChange[];
};

function groups(changes: SheetChange[]): Group[] {
  const out = new Map<string, Group>();
  for (const c of changes) {
    if (c.undo_of) continue; // Undo's own rows show as "undone" on the original
    const g = out.get(c.plan_id) ?? {
      plan_id: c.plan_id,
      at: c.at,
      who: c.user_email,
      sheet: c.spreadsheet_name ?? c.tab,
      tab: c.tab,
      undone: false,
      rows: [],
    };
    g.rows.push(c);
    g.undone = g.undone || c.undone_at !== null;
    out.set(c.plan_id, g);
  }
  return [...out.values()];
}

type FileGroup = {
  plan_id: string;
  at: number;
  who: string;
  undone: boolean;
  undoable: boolean;
  rows: DriveChange[];
};

function fileGroups(changes: DriveChange[]): FileGroup[] {
  const out = new Map<string, FileGroup>();
  for (const c of changes) {
    const g = out.get(c.plan_id) ?? {
      plan_id: c.plan_id,
      at: c.at,
      who: c.user_email,
      undone: false,
      undoable: false,
      rows: [],
    };
    g.rows.push(c);
    g.undone = g.undone || c.undone_at !== null;
    g.undoable = g.undoable || c.undoable;
    out.set(c.plan_id, g);
  }
  return [...out.values()];
}

export default function DriveChangesPage() {
  const [items, setItems] = useState<Group[]>([]);
  const [files, setFiles] = useState<FileGroup[]>([]);
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);

  const load = useCallback(() => {
    Promise.all([
      api<SheetChange[]>("/api/sheet-changes"),
      api<DriveChange[]>("/api/drive-changes"),
    ])
      .then(([sheets, drive]) => {
        setItems(groups(sheets));
        setFiles(fileGroups(drive));
      })
      .catch((e) => setError(e.message))
      .finally(() => setLoaded(true));
  }, []);
  useEffect(load, [load]);

  return (
    <Page
      title="Drive changes"
      intro="AI ne aapke approval se Google Drive mein jo badlaav kiye. Galat laga to Undo karo, agar beech mein kisi ne wahi cheez na badli ho. File kabhi pakki delete nahi hoti: Trash se 30 din tak wapas aati hai."
    >
      {error && <ErrorNote text={error} />}
      {loaded && !items.length && !files.length && !error && (
        <p className="text-[14px] text-ink-3">
          Abhi koi badlaav nahi. Chat mein bolo, jaise &ldquo;Master Scoring
          mein Asha ka score 82 kar do&rdquo; ya &ldquo;Dec Report ko Archive
          folder mein daal do&rdquo;.
        </p>
      )}
      {files.length > 0 && (
        <Section title="Files">
          <ul className="space-y-3">
            {files.map((g) => (
              <li
                key={g.plan_id}
                className="rounded-xl border border-line bg-surface px-5 py-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-[14.5px] font-medium text-ink">
                    {g.rows.length} file kaam
                  </p>
                  {g.undoable && (
                    <UndoPlanButton planId={g.plan_id} done={g.undone} drive />
                  )}
                </div>
                <p className="mt-0.5 text-[12.5px] text-ink-3">
                  {g.who || "Password login"}, {timeAgo(g.at)}
                </p>
                <table className="mt-2 w-full text-left text-[13px]">
                  <tbody className="divide-y divide-line">
                    {g.rows.map((c) => (
                      <tr key={c.id}>
                        <td className="py-1 pr-3">
                          {c.link ? (
                            <a
                              href={c.link}
                              target="_blank"
                              rel="noreferrer"
                              className="text-indigo underline-offset-2 hover:underline"
                            >
                              {c.file_name}
                            </a>
                          ) : (
                            c.file_name
                          )}
                        </td>
                        <td className="py-1 pr-3 text-ink-2">{c.label}</td>
                        <td className="py-1 pr-3 text-ink-3 line-through decoration-ink-3/40">
                          {c.before}
                        </td>
                        <td className="py-1 text-ink">
                          {c.after}
                          {!c.undoable && (
                            <span className="ml-2 text-[12px] text-ink-3">
                              Wapas: Doc mein File › Version history
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </li>
            ))}
          </ul>
        </Section>
      )}
      {items.length > 0 && (
        <Section title="Sheet cells">
          <ul className="space-y-3">
            {items.map((g) => (
              <li
                key={g.plan_id}
                className="rounded-xl border border-line bg-surface px-5 py-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-[14.5px] font-medium text-ink">
                    {g.sheet} › {g.tab}: {g.rows.length} cells
                  </p>
                  <UndoPlanButton planId={g.plan_id} done={g.undone} />
                </div>
                <p className="mt-0.5 text-[12.5px] text-ink-3">
                  {g.who || "Password login"}, {timeAgo(g.at)}
                </p>
                <table className="mt-2 w-full text-left text-[13px]">
                  <tbody className="divide-y divide-line">
                    {g.rows.map((c) => (
                      <tr key={c.id}>
                        <td className="py-1 pr-3 font-mono text-[12px] text-ink-3">
                          {c.cell.split("!").pop()}
                        </td>
                        <td className="py-1 pr-3 font-mono text-[12px] text-ink-3 line-through decoration-ink-3/40">
                          {c.before_formula || c.before_value || "—"}
                        </td>
                        <td className="py-1 font-mono text-[12px] text-ink">
                          {c.after || "(khaali)"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </li>
            ))}
          </ul>
        </Section>
      )}
    </Page>
  );
}
