"use client";

// The BSM AI desktop app opens this page in the person's normal browser to pair their PC.
// Approving hands a one-time code to the app over 127.0.0.1 (the app proves it asked with PKCE).

import { useSearchParams } from "next/navigation";
import { Suspense, useState, useSyncExternalStore } from "react";
import { getUserEmail, linkPc } from "@/lib/api";
import { ErrorNote, btnGhost, btnPrimary } from "@/components/Page";
import { Logo } from "@/components/Sidebar";

const never = () => () => {};

function back(port: number, query: string) {
  return `http://127.0.0.1:${port}/done?${query}`;
}

function LinkForm() {
  const params = useSearchParams();
  const email = useSyncExternalStore(never, getUserEmail, () => "");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState("");
  const [error, setError] = useState("");

  const portText = params.get("port") ?? "";
  const port = /^\d{4,5}$/.test(portText) ? Number(portText) : 0;
  const challenge = params.get("challenge") ?? "";
  const pc = (params.get("pc") ?? "").trim();
  const valid = port >= 1024 && port <= 65535 && /^[A-Za-z0-9_-]{43}$/.test(challenge) && pc.length > 0 && pc.length <= 60;

  async function approve() {
    setBusy(true);
    setError("");
    try {
      const { code } = await linkPc(challenge, pc);
      setDone("Done. Go back to the BSM AI app.");
      window.location.href = back(port, `code=${encodeURIComponent(code)}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong. Please try again.");
      setBusy(false);
    }
  }

  function cancel() {
    setDone("Cancelled. You can close this tab.");
    window.location.href = back(port, "cancel=1");
  }

  let body;
  if (!valid) {
    body = <p className="mt-6 text-[15px] text-ink-2">This link is incomplete. In the BSM AI app, click &apos;Connect this PC&apos; again.</p>;
  } else if (!email) {
    const next = `/link?${params.toString()}`;
    body = (
      <>
        <p className="mt-6 text-[15px] text-ink-2">Sign in with Google to connect this PC.</p>
        <a href={`/login?next=${encodeURIComponent(next)}`} className={`${btnPrimary} mt-5 inline-flex`}>
          Sign in with Google
        </a>
      </>
    );
  } else if (done) {
    body = <p className="mt-6 text-[15px] text-ink-2">{done}</p>;
  } else {
    body = (
      <>
        <p className="mt-6 text-[16px] leading-relaxed">
          Connect the BSM AI app on this computer (<b>{pc}</b>) to your account (<b>{email}</b>)?
        </p>
        <p className="mt-2 text-[13.5px] text-ink-3">Wrong account? Click Cancel and sign in with the right one.</p>
        {error && (
          <div className="mt-4">
            <ErrorNote text={error} />
          </div>
        )}
        <div className="mt-6 flex gap-3">
          <button type="button" onClick={approve} disabled={busy} className={btnPrimary}>
            {busy ? "Connecting…" : "Yes, connect"}
          </button>
          <button type="button" onClick={cancel} disabled={busy} className={btnGhost}>
            Cancel
          </button>
        </div>
      </>
    );
  }

  return (
    <div className="w-full max-w-[420px]">
      <div className="flex items-center gap-2.5">
        <Logo />
        <span className="text-[19px] font-semibold tracking-tight">BSM AI</span>
      </div>
      <h1 className="mt-8 text-[24px] leading-tight font-semibold tracking-[-0.015em]">Connect the BSM AI app</h1>
      {body}
    </div>
  );
}

export default function LinkPage() {
  return (
    <div className="flex h-full items-center justify-center px-6">
      <Suspense>
        <LinkForm />
      </Suspense>
    </div>
  );
}
