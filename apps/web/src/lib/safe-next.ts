/**
 * Only same-site paths, so a crafted link can't bounce someone to another site after sign-in.
 * Browsers drop tabs and line breaks from an address ("/<tab>/evil.example" becomes "//evil.example"),
 * so any space or control character is refused too.
 */
export function safeNext(next: string | null) {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.includes("\\")) return "/";
  return /[\u0000-\u0020\u007f]/.test(next) ? "/" : next;
}
