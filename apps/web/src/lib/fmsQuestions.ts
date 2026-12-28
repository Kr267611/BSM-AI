/** The questions about a connected sheet (fms_answers on the server): their groups, what the form starts with, and what it sends.
 *  Pure, so tests/fms-questions.test.mjs can run it without a browser. */

export type Rule = { col: number | null; is: string; doer: string };
export type Value = { col?: number; name?: string; emp_id?: string; text?: string; choice?: string; rules?: Rule[] };
export type Column = { col: number; letter: string; head: string; few: boolean; values: string[] };
export type Question = {
  key: string; tab: string; stage: string; topic: string; kind: "column" | "doer" | "rule" | "text" | "choice" | "person"; ask: string; why: string;
  optional: boolean; guess: Value | null; guess_text: string; value: Value | null; answer: string; by: string; at: number | null;
  choices?: { id: string; label: string }[]; word?: string; name?: string;
  /** open: the sheet leaves it unclear, a person has to answer. show: to put before them, also the doer beside "who does it when". */
  open: boolean; show: boolean;
};
export type Asked = {
  system_id: string; system: string; ready: boolean; note: string; open: number; answered: number; sure: number;
  questions: Question[]; columns: Record<string, Column[]>;
};
export type Waiting = {
  systems: { system_id: string; system: string; department: string; open: number; answered: number; sure: number }[];
  open: number; waiting: number; not_connected: number;
};
/** What stands in the form for one question. `mode`: a doer is one name, or the name in a column. */
export type Draft = { col: number | null; mode: "name" | "col"; name: string; emp_id: string; text: string; choice: string; rules: Rule[] };
export type Group = { id: string; title: string; tab: string; questions: Question[] };

/** One group per stage, in the order of the sheet; the whole sheet first, the doers last before the free question. */
export function groups(asked: Pick<Asked, "questions">): Group[] {
  const many = new Set(asked.questions.map((q) => q.tab).filter(Boolean)).size > 1;
  const out = new Map<string, Group>();
  for (const q of asked.questions) {
    const id = q.kind === "person" ? "people" : `${q.tab}|${q.stage}`;
    const title = q.kind === "person" ? "Who the doers are" : q.stage || (q.tab ? "The whole sheet" : "Anything else");
    if (!out.has(id)) out.set(id, { id, title, tab: many ? q.tab : "", questions: [] });
    out.get(id)!.questions.push(q);
  }
  return [...out.values()];
}

/** The page's three parts: what needs a person, what BSM AI took by itself or people answered, and the free question. */
export function parts({ questions }: Pick<Asked, "questions">): { needed: Group[]; known: Group[]; more: Group[] } {
  const only = (keep: (q: Question) => boolean) => groups({ questions: questions.filter(keep) });
  return { needed: only((q) => q.show), known: only((q) => !q.show && !q.optional), more: only((q) => !q.show && q.optional) };
}

/** Questions of a group that need a person. */
export function openIn(questions: Question[]): number {
  return questions.filter((q) => q.open).length;
}

/** The form starts with the answer, else with BSM AI's guess. */
export function draftOf(q: Question): Draft {
  const v = q.value ?? q.guess ?? {};
  return {
    col: v.col ?? null, mode: v.col !== undefined && v.col !== null ? "col" : "name", name: v.name ?? q.name ?? "", emp_id: v.emp_id ?? "",
    text: v.text ?? "", choice: v.choice ?? "", rules: (v.rules ?? []).map((r) => ({ ...r })),
  };
}

/** What a draft sends; null when it is not filled in, so the question stays open. */
export function valueOf(q: Question, d: Draft): Value | null {
  const t = (s: string) => s.trim();
  switch (q.kind) {
    case "column": return d.col === null ? null : { col: d.col };
    case "doer": return d.mode === "col" ? (d.col === null ? null : { col: d.col }) : t(d.name) ? { name: t(d.name) } : null;
    case "rule": return { rules: d.rules.map((r) => ({ col: r.col, is: t(r.is), doer: t(r.doer) })) };
    case "person": return t(d.name) ? { name: t(d.name), emp_id: t(d.emp_id) } : null;
    case "choice": return d.choice ? { choice: d.choice } : null;
    default: return t(d.text) ? { text: t(d.text) } : null;
  }
}

/** The answers of a group to save: filled in, and either asked for or changed. A guess nobody was asked about is not an answer. */
export function toSave(questions: Question[], drafts: Record<string, Draft>): { key: string; value: Value }[] {
  return questions.flatMap((q) => {
    const value = valueOf(q, drafts[q.key] ?? draftOf(q));
    if (!value || (!q.open && JSON.stringify(value) === JSON.stringify(valueOf(q, draftOf(q))))) return [];
    return [{ key: q.key, value }];
  });
}

/** Why a group can't be saved as it stands; "" when it can. */
export function halfFilled(questions: Question[], drafts: Record<string, Draft>): string {
  for (const q of questions) {
    const d = drafts[q.key];
    if (!d) continue;
    if (q.kind === "rule" && d.rules.some((r) => r.col === null || !r.is.trim() || !r.doer.trim())) return "Fill in every condition, or remove it.";
    if (q.kind === "person" && d.emp_id.trim() && !d.name.trim()) return `Give the name of the person with the employee ID ${d.emp_id.trim()}.`;
  }
  return "";
}

export function columnLabel(c: Column): string {
  return `${c.letter} · ${c.head || "no heading"}${c.values.length ? ` (${c.values.slice(0, 2).join(", ").slice(0, 40)})` : ""}`;
}

/** The line above the systems list. */
export function waitingNote(w: Waiting): string {
  const s = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
  const rest = w.not_connected ? ` ${s(w.not_connected, "more system")} will be asked about once connected.` : "";
  return `BSM AI has ${s(w.open, "question")} about ${s(w.waiting, "connected system")}, where the sheet itself is not clear.${rest}`;
}

/** The system to go on with after `now`: the next one in the list with open questions. */
export function nextSystem(w: Waiting | null, now: string): string | null {
  return w?.systems.find((x) => x.open > 0 && x.system_id !== now)?.system_id ?? null;
}
