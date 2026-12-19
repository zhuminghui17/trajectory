import { Analytics } from "@vercel/analytics/next";
import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "Trajectory",
  description: "One goal. Different paths. AI agent navigation & evaluation.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className="antialiased font-sans min-h-screen">
        <header className="border-b border-line bg-surface">
          <div className="mx-auto max-w-[1400px] px-6 h-14 flex items-center gap-8">
            <Link href="/" className="flex items-baseline gap-3">
              <span className="font-semibold tracking-tight text-lg">Trajectory</span>
              <span className="text-xs text-ink-2 hidden sm:inline">One goal. Different paths.</span>
            </Link>
            <nav className="flex gap-5 text-sm text-ink-2">
              <Link href="/" className="hover:text-ink">New experiment</Link>
              <Link href="/history" className="hover:text-ink">History</Link>
            </nav>
          </div>
        </header>
        <main className="mx-auto max-w-[1400px] px-6 py-6">{children}</main>
        <Analytics />
      </body>
    </html>
  );
}
