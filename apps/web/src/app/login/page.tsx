"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState, useSyncExternalStore } from "react";
import { API_URL, api, post, setToken, setUserEmail, setUserName } from "@/lib/api";
import { ErrorNote, btnPrimary, inputCls } from "@/components/Page";
import { Logo } from "@/components/Sidebar";
import { usePanel } from "@/lib/panel";

/** Only same-site paths, so a crafted link can't bounce someone to another site. */
function safeNext(next: string | null) {
  return next && next.startsWith("/") && !next.startsWith("//") && !next.includes("\\") ? next : "/";
}

type AuthConfig = { password: boolean; google: boolean; domain: string };

// Google sign-in comes back as /login#token=…&name=…&next=… (or #error=…). The fragment never reaches a server log.
const subscribeHash = (cb: () => void) => {
  window.addEventListener("hashchange", cb);
  return () => window.removeEventListener("hashchange", cb);
};

function LoginForm() {
  const params = useSearchParams();
  const hash = useSyncExternalStore(subscribeHash, () => window.location.hash.slice(1), () => "");
  const panel = usePanel();
  const back = new URLSearchParams(hash);
  const googleError = back.get("error") ?? "";
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const next = safeNext(params.get("next"));

  // Finish a Google sign-in: keep the token, drop it from the address bar, go on.
  useEffect(() => {
    const p = new URLSearchParams(hash);
    const token = p.get("token");
    if (!token) return;
    setToken(token);
    setUserName(p.get("name") ?? "");
    setUserEmail(p.get("email") ?? "");
    history.replaceState(null, "", "/login");
    window.location.href = safeNext(p.get("next"));
  }, [hash]);

  useEffect(() => {
    api<AuthConfig>("/api/auth/config")
      .then(setConfig)
      .catch(() => setConfig({ password: true, google: false, domain: "" }));
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!password || !name.trim()) return;
    setBusy(true);
    setError("");
    try {
      const res = await post<{ token: string }>("/api/login", { password });
      setToken(res.token);
      setUserName(name);
      setUserEmail("");
      window.location.href = next;
    } catch (err) {
      setError(err instanceof Error && err.message !== "Failed to fetch" ? err.message : "Could not reach the server. Try again in a minute.");
      setBusy(false);
    }
  }

  if (back.get("token")) {
    return <p className="text-[15px] text-ink-2">Signing you in…</p>;
  }

  const google = config?.google;
  const password_ = Boolean(config?.password);
  return (
    <div className="w-full max-w-[360px]">
      <div className="flex items-center gap-2.5">
        <Logo />
        <span className="text-[19px] font-semibold tracking-tight">BSM AI</span>
      </div>
      <h1 className="mt-8 text-[26px] leading-tight font-semibold tracking-[-0.015em]">Business agent for Bhaskar Silk Mills</h1>
      <p className="mt-2 text-[15px] text-ink-2">
        {google ? "Sign in with your company Google account. BSM AI can then read the sheets and files you can open in Drive." : "Enter your name and the company password."}
      </p>

      {googleError && (
        <div className="mt-5">
          <ErrorNote text={googleError} />
        </div>
      )}

      {panel && (
        <p className="mt-5 rounded-xl border border-line bg-surface px-3.5 py-3 text-[13.5px] text-ink-2">
          Google sign-in does not open inside the panel. The button below signs you in in a new tab; after that, click ⟳ in the panel.
        </p>
      )}

      {google && (
        <>
          <a
            href={`${API_URL}/api/auth/google/start?next=${encodeURIComponent(next)}`}
            {...(panel ? { target: "_blank", rel: "noopener" } : {})}
            className="mt-7 flex h-11 w-full items-center justify-center gap-3 rounded-xl border border-line-strong bg-white text-[15px] font-medium text-[#1f1f1f] transition hover:bg-[#f2f4f8]"
          >
            <GoogleMark />
            Sign in with Google
          </a>
          {config?.domain && <p className="mt-2 text-center text-[12.5px] text-ink-3">Only @{config.domain} accounts</p>}
        </>
      )}

      {google && password_ && (
        <details className="mt-7 text-[14px] text-ink-2">
          <summary className="cursor-pointer select-none hover:text-ink">Use the company password instead</summary>
          <PasswordForm {...{ name, setName, password, setPassword, error, busy, submit }} />
        </details>
      )}
      {!google && password_ && <PasswordForm {...{ name, setName, password, setPassword, error, busy, submit }} />}
    </div>
  );
}

function PasswordForm(p: {
  name: string;
  setName: (v: string) => void;
  password: string;
  setPassword: (v: string) => void;
  error: string;
  busy: boolean;
  submit: (e: React.FormEvent) => void;
}) {
  return (
    <form onSubmit={p.submit}>
      <label htmlFor="name" className="mt-5 block text-[13.5px] font-medium text-ink-2">
        Your name
      </label>
      <input id="name" autoComplete="name" maxLength={30} value={p.name} onChange={(e) => p.setName(e.target.value)} className={`${inputCls} mt-1.5 w-full`} />
      <label htmlFor="password" className="mt-4 block text-[13.5px] font-medium text-ink-2">
        Password
      </label>
      <input
        id="password"
        type="password"
        autoComplete="current-password"
        value={p.password}
        onChange={(e) => p.setPassword(e.target.value)}
        className={`${inputCls} mt-1.5 w-full`}
      />
      {p.error && (
        <div className="mt-3">
          <ErrorNote text={p.error} />
        </div>
      )}
      <button type="submit" disabled={p.busy || !p.password || !p.name.trim()} className={`${btnPrimary} mt-5 w-full justify-center`}>
        {p.busy ? "Checking…" : "Log in"}
      </button>
    </form>
  );
}

/** Google's four-colour "G", as Google asks sign-in buttons to show it. */
function GoogleMark() {
  return (
    <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden>
      <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
      <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
      <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
      <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
    </svg>
  );
}

export default function LoginPage() {
  return (
    <div className="flex h-full items-center justify-center px-6">
      <Suspense>
        <LoginForm />
      </Suspense>
    </div>
  );
}
