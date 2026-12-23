// Photos, PDFs and Excel files added to a question. The server checks the content again (apps/api/app/chat_files.py);
// these checks only give a quicker answer.

export const MAX_FILES = 5;
export const ACCEPT = "image/jpeg,image/png,image/webp,image/gif,application/pdf,.pdf,.xlsx,.xlsm,.xls,.csv";
export const PHOTO_SIDE = 2000; // pixels on the long side: enough to read a bill, and half the cost of a phone's full photo

const MAX_BYTES = 10 * 1024 * 1024;
const PHOTO = /\.(jpe?g|png|webp|gif)$/i;
const OTHER = /\.(pdf|xlsx|xlsm|xls|csv)$/i;

type Named = { name: string; type: string; size: number };

export type AddedFile = {
  key: string;
  name: string;
  kind: "image" | "pdf" | "sheet";
  state: "adding" | "ready" | "failed";
  id?: string; // the server's id, once it is added
  thumb?: string;
  error?: string;
};

export function isPhoto(f: { name: string; type: string }): boolean {
  return /^image\/(jpeg|png|webp|gif)$/.test(f.type) || (!f.type && PHOTO.test(f.name));
}

/** Why this file can't be added, in words for the person; null when it can. */
export function fileProblem(f: Named, already: number): string | null {
  if (already >= MAX_FILES) return `Up to ${MAX_FILES} files can go with one question.`;
  if (f.size === 0) return "This file is empty.";
  if (isPhoto(f)) return null;
  if (/\.docx?$/i.test(f.name)) return "Word files can't be read yet. Save it as a PDF and add that.";
  if (f.type !== "application/pdf" && !OTHER.test(f.name)) return "Add a photo (JPG, PNG), a PDF, or an Excel or CSV file.";
  if (f.size > MAX_BYTES) return "This file is over 10 MB. Add a smaller one.";
  return null;
}

export function kindOf(f: { name: string; type: string }): AddedFile["kind"] {
  return isPhoto(f) ? "image" : /\.(xlsx|xlsm|xls|csv)$/i.test(f.name) ? "sheet" : "pdf";
}

/** Photos are sent as JPG, whatever they were. */
export function jpgName(name: string): string {
  return `${name.replace(/\.[^.]+$/, "") || "photo"}.jpg`;
}

export function fitSize(width: number, height: number, side: number): [number, number] {
  const scale = Math.min(1, side / Math.max(width, height));
  return [Math.max(1, Math.round(width * scale)), Math.max(1, Math.round(height * scale))];
}

/** Must the question wait? With a note when the person has to do something first. */
export function holdFiles(
  files: Pick<AddedFile, "state">[],
  model: string,
  models: { id: string; label: string; provider: string }[],
): { hold: boolean; note: string } {
  if (files.length === 0) return { hold: false, note: "" };
  if (files.some((f) => f.state === "failed")) return { hold: true, note: "Remove the file that could not be added, then send." };
  const picked = models.find((m) => m.id === model);
  if (picked && picked.provider !== "anthropic")
    return { hold: true, note: `${picked.label} can't open photos and files. Choose Auto or a Claude model.` };
  return { hold: files.some((f) => f.state === "adding"), note: "" };
}

/** Files in a paste. Cells copied from Excel come with a picture of themselves: then the text is what was meant. */
export function pastedFiles<F>(data: { files: ArrayLike<F>; getData: (type: string) => string }): F[] {
  return data.getData("text/plain") ? [] : Array.from(data.files);
}
