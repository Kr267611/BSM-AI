/** Where a system of the company list stands, as the API names it (departments._state), and how the FMS panel shows it. */

export type State = "juda" | "setup_baaki" | "login_gaya" | "sheet_nahi_khuli" | "layout_badla" | "sirf_link" | "band";

export const STATE_TEXT: Record<State, string> = {
  juda: "Connected", setup_baaki: "Setup pending", login_gaya: "Sign in again", sheet_nahi_khuli: "Sheet won't open",
  layout_badla: "Layout changed", sirf_link: "Link only", band: "Not rolled out",
};

export const STATE_CLS: Record<State, string> = {
  juda: "bg-ok-soft text-ok", setup_baaki: "bg-attn-soft text-attn", login_gaya: "bg-attn-soft text-attn", sheet_nahi_khuli: "bg-bad-soft text-bad",
  layout_badla: "bg-bad-soft text-bad", sirf_link: "bg-paper text-ink-3", band: "bg-paper text-ink-3",
};
