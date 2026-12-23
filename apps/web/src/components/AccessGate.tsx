"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { canOpen, PAGES, useAccess } from "@/lib/access";
import { btnPrimary, Page } from "./Page";

const OPEN = ["/login", "/link"];

/** Around every page: shows it only to people who may open it. The server refuses its data anyway. */
export function AccessGate({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const open = OPEN.includes(pathname);
  const { me, failed } = useAccess(!open);
  if (open || failed) return children;
  if (!me) return null; // a moment, until we know who this is

  const page = PAGES.find((p) => (p.href === "/" ? pathname === "/" : pathname.startsWith(p.href)));
  // My score says itself what to do when this login is not on the doer list.
  if (!page || page.href === "/my-score" || canOpen(me, page.href)) return children;

  const first = PAGES.find((p) => canOpen(me, p.href));
  return (
    <Page title="You don't have access">
      <p className="max-w-[60ch] text-[15px] leading-relaxed text-ink-2">
        {first
          ? page.modules.length
            ? `Ask your admin to turn on ${page.label} for you.`
            : "This page is for admins only."
          : "Your account has no modules yet. Ask your admin to turn some on."}
        {me.email && ` You are signed in as ${me.email}.`}
      </p>
      {first && (
        <Link href={first.href} className={`${btnPrimary} mt-6 inline-flex`}>
          Open {first.label}
        </Link>
      )}
    </Page>
  );
}
