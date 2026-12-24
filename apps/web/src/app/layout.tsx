import type { Metadata, Viewport } from "next";
import { Newsreader, Schibsted_Grotesk } from "next/font/google";
import { Suspense } from "react";
import "./globals.css";
import { AccessGate } from "@/components/AccessGate";
import { Sidebar } from "@/components/Sidebar";
import { TalkPanel } from "@/components/Talk";

const schibsted = Schibsted_Grotesk({
  subsets: ["latin"],
  variable: "--font-schibsted",
  weight: ["400", "500", "600", "700"],
});

/** Page titles and the chat greeting. */
const newsreader = Newsreader({
  subsets: ["latin"],
  variable: "--font-newsreader",
  weight: ["400", "500"],
});

export const metadata: Metadata = {
  title: "BSM AI — Business Agent",
  description: "AI business agent for Bhaskar Silk Mills: answers straight from ERP, FMS sheets and documents.",
};


/* On phones the keyboard shrinks the page instead of sliding it up, so the header stays on screen. */
export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  interactiveWidget: "resizes-content",
  themeColor: "#f7f6f3",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${schibsted.variable} ${newsreader.variable}`}>
      <body className="h-dvh overflow-hidden overscroll-none">
        <div className="flex h-full">
          <Sidebar />
          <main className="min-w-0 flex-1 overflow-hidden">
            <AccessGate>{children}</AccessGate>
          </main>
        </div>
        <Suspense>
          <TalkPanel />
        </Suspense>
      </body>
    </html>
  );
}
