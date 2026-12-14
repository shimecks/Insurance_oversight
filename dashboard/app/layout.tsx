import type { Metadata } from "next";
import { Literata, Mona_Sans } from "next/font/google";

import { switchRole } from "@/app/actions";
import { AutoSubmitSelect } from "@/components/auto-submit-select";
import { ClockBar } from "@/components/clock-bar";
import { NavRail } from "@/components/nav-rail";
import { Notices } from "@/components/notices";
import styles from "@/components/shell.module.css";
import { getDemoBudget, getInbox, getQueue, getSimulator, getTeam, getUnmatched } from "@/lib/api";
import { formatDollars } from "@/lib/format";
import { currentUser } from "@/lib/role";

import "./globals.css";

const mona = Mona_Sans({ subsets: ["latin"], axes: ["wdth"], variable: "--font-mona" });
const literata = Literata({ subsets: ["latin"], axes: ["opsz"], variable: "--font-literata" });

export const metadata: Metadata = {
  title: "Claims oversight",
  description: "See which auto claims have gone quiet, and why.",
};

async function shellData() {
  const user = await currentUser();
  const [team, simulator, queue, unmatched, inbox, budget] = await Promise.all([
    getTeam(),
    getSimulator(),
    getQueue(user.user_id),
    getUnmatched(),
    getInbox(),
    getDemoBudget(),
  ]);
  const approvals = queue.drafts.length + queue.moves.length + queue.documents.length + queue.steps.length + unmatched.length;
  return { user, team, now: simulator.now, approvals, emails: inbox.length, budget };
}

export default async function RootLayout({ children }: LayoutProps<"/">) {
  // The page itself shows the error when the API is down, so the shell just drops its controls.
  const data = await shellData().catch(() => null);

  return (
    <html lang="en" className={`${mona.variable} ${literata.variable}`}>
      <body>
        <a href="#content" className={styles.skip}>Skip to content</a>
        <Notices>
          <div className={styles.shell}>
            <NavRail isManager={data?.user.isManager ?? true} approvals={data?.approvals ?? 0} emails={data?.emails ?? 0} />
            <div>
              <header className={styles.top}>
                {data && (
                  <>
                    <ClockBar now={data.now} handlerId={data.user.isManager ? null : data.user.user_id} />
                    <form action={switchRole} className={styles.role}>
                      <label htmlFor="role">View as</label>
                      <AutoSubmitSelect
                        id="role"
                        name="role"
                        key={data.user.user_id}
                        defaultValue={data.user.isManager ? "manager" : data.user.user_id}
                      >
                        <option value="manager">{data.team.manager.name} (manager)</option>
                        {data.team.handlers.map((h) => (
                          <option key={h.user_id} value={h.user_id}>{h.name}</option>
                        ))}
                      </AutoSubmitSelect>
                    </form>
                    {data.budget && (
                      <p
                        className={data.budget.agent_on ? styles.budget : `${styles.budget} ${styles.budgetSpent}`}
                        title="This public demo calls a real LLM. It switches the agent off when its budget is spent."
                      >
                        {data.budget.agent_on
                          ? `AI budget: ${formatDollars(data.budget.spent_usd)} of ${formatDollars(data.budget.limit_usd)} used`
                          : "AI budget used up: agent off"}
                      </p>
                    )}
                  </>
                )}
              </header>
              <main id="content" tabIndex={-1}>{children}</main>
            </div>
          </div>
        </Notices>
      </body>
    </html>
  );
}
