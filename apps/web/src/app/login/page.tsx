"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { post, setToken } from "@/lib/api";
import { ErrorNote, btnPrimary, inputCls } from "@/components/Page";
import { Loom } from "@/components/Sidebar";

/** Only same-site paths, so a crafted link can't bounce someone to another site. */
function safeNext(next: string | null) {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : "/";
}

function LoginForm() {
  const params = useSearchParams();
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!password) return;
    setBusy(true);
    setError("");
    try {
      const res = await post<{ token: string }>("/api/login", { password });
      setToken(res.token);
      window.location.href = safeNext(params.get("next"));
    } catch (err) {
      setError(err instanceof Error && err.message !== "Failed to fetch" ? err.message : "Server tak nahi pahunch paaye. Thodi der baad try karo.");
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="w-full max-w-[360px]">
      <div className="flex items-center gap-2.5">
        <Loom />
        <span className="text-[19px] font-semibold tracking-tight">BSM AI</span>
      </div>
      <h1 className="mt-8 text-[26px] leading-tight font-semibold tracking-[-0.015em]">Bhaskar Silk Mills ka business agent</h1>
      <p className="mt-2 text-[15px] text-ink-2">Company ka password daalo.</p>
      <label htmlFor="password" className="mt-7 block text-[13.5px] font-medium text-ink-2">
        Password
      </label>
      <input
        id="password"
        type="password"
        autoComplete="current-password"
        autoFocus
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        className={`${inputCls} mt-1.5 w-full`}
      />
      {error && (
        <div className="mt-3">
          <ErrorNote text={error} />
        </div>
      )}
      <button type="submit" disabled={busy || !password} className={`${btnPrimary} mt-5 w-full justify-center`}>
        {busy ? "Check ho raha hai…" : "Login karo"}
      </button>
    </form>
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
