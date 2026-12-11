"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { agentErrorText, formatCost, formatNumber, formatSeconds, plural } from "@/lib/format";
import type { JobProgress, JobState, SwarmProgress } from "@/lib/types";

import { Icon, type IconName } from "./icons";
import styles from "./swarm.module.css";

const STATE: Record<JobState, { label: string; meaning: string; icon: IconName }> = {
  queued: { label: "Queued", meaning: "Waiting for a free agent", icon: "clock" },
  working: { label: "Working", meaning: "An agent is on this claim now", icon: "swarm" },
  done: { label: "Finished", meaning: "Nothing needs approval", icon: "check" },
  waiting: { label: "Draft ready", meaning: "Finished, and a person must approve the reply", icon: "person" },
  busy: { label: "Skipped", meaning: "Someone else was working on this claim", icon: "note" },
  failed: { label: "Failed", meaning: "Stopped by an error", icon: "alert" },
};
const STATES = Object.keys(STATE) as JobState[];

/** A round axis step that gives about six ticks. */
function axisStep(seconds: number) {
  return [1, 2, 5, 10, 15, 30, 60, 120, 300, 600].find((step) => seconds / step <= 7) ?? 1200;
}

/** Seconds since the run started, ticking while it runs. */
function useElapsed(run: SwarmProgress) {
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    if (!run.running) return;
    const timer = setInterval(() => setNow(Date.now()), 200);
    return () => clearInterval(timer);
  }, [run.running]);
  const recorded = Math.max(0, ...run.jobs.map((job) => (job.started_after ?? 0) + (job.seconds ?? 0)));
  const end = run.finished_at ? Date.parse(run.finished_at) : now;
  const elapsed = end && run.started_at ? (end - Date.parse(run.started_at)) / 1000 : 0;
  return Math.max(recorded, elapsed);
}

/** One row for each claim's agent, so agents that worked at the same time sit above each other. */
export function SwarmLanes({ run, names }: { run: SwarmProgress; names: Record<string, string> }) {
  const elapsed = useElapsed(run);
  const step = axisStep(elapsed);
  const scale = run.running ? Math.max(step, Math.ceil(elapsed / step) * step) : Math.max(elapsed, 1);
  const ticks = Array.from({ length: Math.floor(scale / step) + 1 }, (_, index) => index * step);
  const jobs = run.jobs.toSorted((a, b) => (a.started_after ?? Infinity) - (b.started_after ?? Infinity));
  const count = (state: JobState) => run.jobs.filter((job) => job.state === state).length;
  const sum = (key: "tokens" | "cost_usd") => run.jobs.reduce((total, job) => total + job[key], 0);
  const left = count("queued") + count("working");

  const figures: [string, string][] = [
    ["Time", formatSeconds(elapsed)],
    ["Claims finished", `${run.jobs.length - left} of ${run.jobs.length}`],
    ["Drafts for a person", String(count("waiting"))],
    ["Failed", String(count("failed"))],
    ["Tokens", formatNumber(sum("tokens"))],
    ["Cost", formatCost(sum("cost_usd"))],
  ];

  return (
    <section aria-labelledby="run" className={styles.run}>
      <h2 id="run">
        {run.running ? "This run" : "Latest run"}
        {run.jobs.length > 0 && `: ${plural(run.jobs.length, "claim")}`}, up to {plural(run.max_concurrency, "agent")} at once
      </h2>
      <dl className={styles.figures}>
        {figures.map(([label, value]) => (
          <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
        ))}
      </dl>
      {run.running && <div className="working-bar" />}

      <ul className={styles.legend} aria-label="Key">
        {STATES.filter((state) => state !== "queued" && count(state) > 0).map((state) => (
          <li key={state}>
            <span className={`${styles.swatch} ${styles[state]}`} aria-hidden="true" />
            {STATE[state].label} <span className="note">{STATE[state].meaning}</span>
          </li>
        ))}
      </ul>

      <div className={`sheet scroll-x ${styles.chart}`} tabIndex={0} role="region" aria-label="When each agent worked">
        <table>
          <thead>
            <tr>
              <th scope="col">Claim</th>
              <th scope="col" className={styles.plot}>
                <span className="visually-hidden">Seconds from the start</span>
                <span className={styles.axis} aria-hidden="true">
                  {ticks.map((tick) => (
                    <span key={tick} style={{ left: `${(tick / scale) * 100}%` }}>{tick}s</span>
                  ))}
                </span>
              </th>
              <th scope="col">Result</th>
              <th scope="col">Time</th>
              <th scope="col">Cost</th>
            </tr>
          </thead>
          <tbody>
            {jobs.map((job) => (
              <Lane key={job.claim_id} job={job} name={names[job.claim_id]} elapsed={elapsed} scale={scale} ticks={ticks} />
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

type LaneProps = { job: JobProgress; name?: string; elapsed: number; scale: number; ticks: number[] };

function Lane({ job, name, elapsed, scale, ticks }: LaneProps) {
  const start = job.started_after;
  const seconds = job.seconds ?? (start === null ? 0 : Math.max(0, elapsed - start));
  const { label, icon, meaning } = STATE[job.state];
  const about =
    start === null
      ? meaning
      : `${name ?? job.claim_id}: ${label.toLowerCase()}. Started at ${formatSeconds(start)}, took ${formatSeconds(seconds)}, ${formatNumber(job.tokens)} tokens`;
  return (
    <tr>
      <th scope="row">
        <Link href={`/claims/${job.claim_id}`}>{name ?? job.claim_id}</Link>
        <span className="note block">{job.claim_id}</span>
      </th>
      <td className={styles.plot} title={about}>
        <span className={styles.lane}>
          {ticks.map((tick) => <i key={tick} style={{ left: `${(tick / scale) * 100}%` }} />)}
          {start !== null && (
            <span
              className={`${styles.bar} ${styles[job.state]}`}
              style={{ left: `${(start / scale) * 100}%`, width: `${(seconds / scale) * 100}%` }}
            />
          )}
        </span>
      </td>
      <td>
        <span className={job.state === "failed" ? `error ${styles.result}` : styles.result}>
          <Icon name={icon} size={14} /> {label}
        </span>
        {(job.state === "waiting" || job.state === "done") && (
          <Link href={`/swarm/review?claim=${job.claim_id}`} className={`block ${styles.open}`}>See the email</Link>
        )}
        {job.error && <span className={`note block ${styles.why}`}>{agentErrorText(job.error)}</span>}
      </td>
      <td>{start === null ? "" : formatSeconds(seconds)}</td>
      <td>{job.seconds === null ? "" : formatCost(job.cost_usd)}</td>
    </tr>
  );
}
