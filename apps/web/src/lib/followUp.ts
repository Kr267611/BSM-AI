// Small helpers of the FMS follow-up pages (reminders, doers, weekly report, my score). Pure, so tests can run them.

/** Opens WhatsApp with the message typed in; the person presses Send there. No number: WhatsApp asks whom to send it to. */
export function waLink(phone: string, text: string) {
  return `https://wa.me/${phone}?text=${encodeURIComponent(text)}`;
}

/** An Indian number without its country code, any other with a plus. */
export function phoneLabel(phone: string) {
  if (/^91\d{10}$/.test(phone)) return `${phone.slice(2, 7)} ${phone.slice(7)}`;
  return phone && `+${phone}`;
}

/** "At week close X, now Y": the saved score never changes, the live one follows the sheet. live: live scores of that week are
 *  still kept. locked.from: its first day, when the week started on another weekday then. */
export function closeNote(locked: { score_pct: number | null; from?: string } | null | undefined, now: number | null, live = true) {
  if (!locked || locked.score_pct === null) return "";
  const from = locked.from && new Date(`${locked.from}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
  const close = `At week close ${from ? `(week from ${from}) ` : ""}${locked.score_pct.toFixed(2)}`;
  if (!live) return `${close} (live scores go back 8 weeks)`;
  if (now === null) return `${close}, these jobs are no longer in the sheet`;
  return now === locked.score_pct ? `${close}, unchanged` : `${close}, now ${now.toFixed(2)}`;
}
