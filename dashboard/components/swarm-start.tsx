"use client";

import { useState } from "react";

import { startSwarm } from "@/app/actions";
import { plural } from "@/lib/format";

import styles from "./swarm.module.css";
import { useDecision } from "./use-decision";

const SIZES = [1, 5, 25];

/** `last` is the size of the previous run, or the API's default before any run. */
export function SwarmStart({ running, waiting, last }: { running: boolean; waiting: number; last: number }) {
  const [agents, setAgents] = useState(SIZES.includes(last) ? last : 5);
  const { decide, pending, error } = useDecision();

  return (
    <form
      className={styles.start}
      onSubmit={(event) => {
        event.preventDefault();
        decide(() => startSwarm(agents), `Started, with up to ${plural(agents, "agent")} at once`);
      }}
    >
      <fieldset disabled={running || pending} className={styles.sizes}>
        <legend>Agents at once</legend>
        {SIZES.map((size) => (
          <label key={size}>
            <input type="radio" name="agents" value={size} checked={agents === size} onChange={() => setAgents(size)} />
            <span>{size}</span>
          </label>
        ))}
      </fieldset>
      <button className="button primary" disabled={running || pending || waiting === 0}>
        {running || pending ? "Working…" : "Start the agents"}
      </button>
      {error && <p role="alert" className="error">{error}</p>}
    </form>
  );
}
