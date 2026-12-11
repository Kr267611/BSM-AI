"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { post, setToken, setUserName } from "@/lib/api";
import { ErrorNote, btnPrimary, inputCls } from "@/components/Page";
import { Logo } from "@/components/Sidebar";

/** Only same-site paths, so a crafted link can't bounce someone to another site. */
function safeNext(next: string | null) {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : "/";
}

function LoginForm() {
  const params = useSearchParams();
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!password || !name.trim()) return;
    setBusy(true);
    setError("");
    try {
      const res = await post<{ token: string }>("/api/login", { password });
      setToken(res.token);
      setUserName(name);
      window.location.href = safeNext(params.get("next"));
    } catch (err) {
      setError(err instanceof Error && err.message !== "Failed to fetch" ? err.message : "Could not reach the server. Try again in a minute.");
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="w-full max-w-[360px]">
      <div className="flex items-center gap-2.5">
        <Logo />
        <span className="text-[19px] font-semibold tracking-tight">BSM AI</span>
      </div>
      <h1 className="mt-8 text-[26px] leading-tight font-semibold tracking-[-0.015em]">Business agent for Bhaskar Silk Mills</h1>
      <p className="mt-2 text-[15px] text-ink-2">Enter your name and the company password.</p>
      <label htmlFor="name" className="mt-7 block text-[13.5px] font-medium text-ink-2">
        Your name
      </label>
      <input
        id="name"
        autoComplete="name"
        autoFocus
        maxLength={30}
        value={name}
        onChange={(e) => setName(e.target.value)}
        className={`${inputCls} mt-1.5 w-full`}
      />
      <label htmlFor="password" className="mt-4 block text-[13.5px] font-medium text-ink-2">
        Password
      </label>
      <input
        id="password"
        type="password"
        autoComplete="current-password"
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        className={`${inputCls} mt-1.5 w-full`}
      />
      {error && (
        <div className="mt-3">
          <ErrorNote text={error} />
        </div>
      )}
      <button type="submit" disabled={busy || !password || !name.trim()} className={`${btnPrimary} mt-5 w-full justify-center`}>
        {busy ? "Checking…" : "Log in"}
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
