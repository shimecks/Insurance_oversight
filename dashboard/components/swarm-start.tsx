"use client";

import { useState } from "react";

import { startSwarm } from "@/app/actions";
import { plural } from "@/lib/format";

import styles from "./swarm.module.css";
import { useDecision } from "./use-decision";

const SIZES = [1, 5, 25];

type Props = {
  running: boolean;
  emails: number;
  claims: number;
  /** The number of agents in the previous run, or the API's default before any run. */
  last: number;
};

export function SwarmStart({ running, emails, claims, last }: Props) {
  const [agents, setAgents] = useState(SIZES.includes(last) ? last : 5);
  const [wanted, setWanted] = useState<string | null>(null); // null until someone types: every claim that is waiting
  const shown = wanted === null || Number(wanted) > claims ? String(claims) : wanted;
  const { decide, pending, error } = useDecision();

  return (
    <form
      className={styles.start}
      onSubmit={(event) => {
        event.preventDefault();
        const count = Number(shown) || null; // emails that match no claim can still be sorted
        decide(
          () => startSwarm(agents, count),
          `Started${count ? ` on ${plural(count, "claim")}` : ""}, with up to ${plural(agents, "agent")} at once`,
        );
      }}
    >
      {!running && claims > 0 && (
        <label className={styles.count}>
          Claims to run
          <input
            type="number" min={1} max={claims} required value={shown} disabled={pending}
            onChange={(event) => setWanted(event.target.value)}
          />
          <span className="note">of {claims} waiting</span>
        </label>
      )}
      <fieldset disabled={running || pending} className={styles.sizes}>
        <legend>Agents at once</legend>
        {SIZES.map((size) => (
          <label key={size}>
            <input type="radio" name="agents" value={size} checked={agents === size} onChange={() => setAgents(size)} />
            <span>{size}</span>
          </label>
        ))}
      </fieldset>
      <button className="button primary" disabled={running || pending || emails === 0}>
        {running || pending ? "Working…" : "Start the agents"}
      </button>
      {error && <p role="alert" className="error">{error}</p>}
    </form>
  );
}
