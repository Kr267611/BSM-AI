"use client";

// The BSM AI desktop app (or the Android app, with app=phone) opens this page in the person's normal browser to pair
// their PC or phone. Approving hands a one-time code back to the app (the app proves it asked with PKCE): the desktop app
// over 127.0.0.1, the Android app through an intent that Chrome gives only to its package.

import { useSearchParams } from "next/navigation";
import { Suspense, useState, useSyncExternalStore } from "react";
import { getUserEmail, linkPc } from "@/lib/api";
import { readLink, returnUrl } from "@/lib/link";
import { ErrorNote, btnGhost, btnPrimary } from "@/components/Page";
import { Logo } from "@/components/Sidebar";

const never = () => () => {};

function LinkForm() {
  const params = useSearchParams();
  const email = useSyncExternalStore(never, getUserEmail, () => "");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState("");
  const [error, setError] = useState("");
  const [openApp, setOpenApp] = useState("");

  const { app, port, challenge, pc, valid } = readLink(new URLSearchParams(params.toString()));
  const phone = app === "phone";
  const thing = phone ? "phone" : "PC";

  async function approve() {
    setBusy(true);
    setError("");
    try {
      const { code } = await linkPc(challenge, pc, app);
      const url = returnUrl(app, port, `code=${encodeURIComponent(code)}`);
      setDone(phone ? "Done. If the BSM AI app did not open by itself, tap the button below." : "Done. Go back to the BSM AI app.");
      if (phone) setOpenApp(url);
      window.location.href = url;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong. Please try again.");
      setBusy(false);
    }
  }

  function cancel() {
    setDone("Cancelled. You can close this tab.");
    window.location.href = returnUrl(app, port, "cancel=1");
  }

  let body;
  if (!valid) {
    body = <p className="mt-6 text-[15px] text-ink-2">This link is incomplete. In the BSM AI app, tap &apos;Connect this {thing}&apos; again.</p>;
  } else if (!email) {
    const next = `/link?${params.toString()}`;
    body = (
      <>
        <p className="mt-6 text-[15px] text-ink-2">Sign in with Google to connect this {thing}.</p>
        <a href={`/login?next=${encodeURIComponent(next)}`} className={`${btnPrimary} mt-5 inline-flex`}>
          Sign in with Google
        </a>
      </>
    );
  } else if (done) {
    body = (
      <>
        <p className="mt-6 text-[15px] text-ink-2">{done}</p>
        {openApp && (
          <a href={openApp} className={`${btnPrimary} mt-5 inline-flex`}>
            Open the BSM AI app
          </a>
        )}
      </>
    );
  } else {
    body = (
      <>
        <p className="mt-6 text-[16px] leading-relaxed">
          Connect the BSM AI app on this {phone ? "phone" : "computer"} (<b>{pc}</b>) to your account (<b>{email}</b>)?
        </p>
        {phone && (
          <p className="mt-2 text-[13.5px] text-ink-2">
            BSM AI will open apps, chats and the call screen on this phone when you ask it to.
          </p>
        )}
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
