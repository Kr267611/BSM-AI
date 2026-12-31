// Which employee each doer of the FMS sheets is: what the Doers tab says about it. Pure, so tests can run it.

export type Employee = { code: string; name: string; team: string; designation: string };
/** A name of the sheets that is tied to nobody in the employee list; the same name in several departments is one. */
export type Open = {
  names: string[]; kind: "person" | "role" | "several" | "gone"; code: string; jobs: number;
  places: { department_id: string; department: string; doer: string; jobs: number }[]; options: Employee[];
};
export type People = { list: { count: number; by: string; at: number; file: string } | null; doers: number; tied: number; open: Open[] };

/** The names a person can settle here, and those that are better corrected in the sheet. */
export function inTwo(open: Open[]) {
  const rest = open.filter((o) => o.kind === "role" || o.kind === "several");
  return { ask: open.filter((o) => !rest.includes(o)), rest };
}

export function places(o: Open) {
  return `${[...new Set(o.places.map((p) => p.department))].join(", ")} · ${o.jobs.toLocaleString("en-IN")} ${o.jobs === 1 ? "job" : "jobs"}`;
}

export function why(o: Open) {
  if (o.kind === "role") return "A role, not a person.";
  if (o.kind === "several") return "More than one person in one cell.";
  if (o.kind === "gone") return `The employee ID ${o.code} is no longer in the list.`;
  return o.options.length ? "" : "Nobody in the list has this name.";
}

export function employeeLabel(e: Employee) {
  return `${[e.name, e.team, e.designation].filter(Boolean).join(" · ")} (${e.code})`;
}

export function listNote({ doers, tied }: Pick<People, "doers" | "tied">) {
  return doers ? `${tied} of ${doers} doers are known employees.` : "";
}
