import type { Metadata } from "next";
import { Schibsted_Grotesk } from "next/font/google";
import "./globals.css";
import { Sidebar } from "@/components/Sidebar";

const schibsted = Schibsted_Grotesk({
  subsets: ["latin"],
  variable: "--font-schibsted",
  weight: ["400", "500", "600", "700"],
});

export const metadata: Metadata = {
  title: "BSM AI — Business Agent",
  description: "AI business agent for Bhaskar Silk Mills: answers straight from ERP, FMS sheets and documents.",
};


export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" data-theme="dark" className={schibsted.variable}>
      <body className="h-dvh overflow-hidden">
        <div className="flex h-full">
          <Sidebar />
          <main className="min-w-0 flex-1 overflow-hidden">{children}</main>
        </div>
      </body>
    </html>
  );
}
