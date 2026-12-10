import type { Metadata } from "next";
import { Archivo } from "next/font/google";
import Link from "next/link";

import { switchRole } from "@/app/actions";
import { AutoSubmitSelect } from "@/components/auto-submit-select";
import { ClockBar } from "@/components/clock-bar";
import { getHandlers, getSimulator } from "@/lib/api";
import { currentHandlerId } from "@/lib/role";

import "./globals.css";

// The width axis gives the narrow pipeline columns a condensed cut of the same typeface.
const archivo = Archivo({ subsets: ["latin"], axes: ["wdth"], variable: "--font-archivo" });

export const metadata: Metadata = {
  title: "Claims oversight",
  description: "See which auto claims have gone quiet, and why.",
};

async function Header() {
  // The page itself shows the error when the API is down, so the header just drops its controls.
  const data = await Promise.all([getSimulator(), getHandlers(), currentHandlerId()]).catch(() => null);
  if (!data) return <header className="top"><p className="brand">Claims oversight</p></header>;
  const [simulator, handlers, handlerId] = data;
  const handler = handlers.find((h) => h.user_id === handlerId) ?? null;

  return (
    <header className="top">
      <div className="top-row">
        <p className="brand">Claims oversight</p>
        <nav aria-label="Main">
          <Link href="/">Pipeline</Link>
          {!handler && (
            <>
              <Link href="/handlers">Handlers</Link>
              <Link href="/inbox">Inbox</Link>
              <Link href="/limits">Limits</Link>
            </>
          )}
        </nav>
        <form action={switchRole} className="role">
          <label htmlFor="role">View as</label>
          <AutoSubmitSelect id="role" name="role" key={handlerId} defaultValue={handler?.user_id ?? "manager"}>
            <option value="manager">Manager</option>
            {handlers.map((h) => (
              <option key={h.user_id} value={h.user_id}>{h.name}</option>
            ))}
          </AutoSubmitSelect>
        </form>
      </div>
      <ClockBar now={simulator.now} handlerId={handler?.user_id ?? null} />
    </header>
  );
}

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={archivo.variable}>
      <body>
        <Header />
        <main>{children}</main>
      </body>
    </html>
  );
}
