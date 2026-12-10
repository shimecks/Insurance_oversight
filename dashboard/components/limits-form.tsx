"use client";

import { useActionState } from "react";

import { changeLimits, type UpdateState } from "@/app/actions";
import type { Limits, StageInfo } from "@/lib/types";

import { Changes } from "./changes";
import styles from "./limits-form.module.css";

const START: UpdateState = { result: null, error: null };

export function LimitsForm({ stages, limits, now }: { stages: StageInfo[]; limits: Limits; now: string }) {
  const [state, action, pending] = useActionState(changeLimits, START);
  // Moving the clock or resetting the demo makes the last result out of date.
  const isCurrent = state.result?.now === now && JSON.stringify(state.result.limits) === JSON.stringify(limits);
  const rows = stages
    .filter((stage) => stage.key in limits.stage_limits_business_days)
    .map((stage) => ({
      name: `stage:${stage.key}`,
      label: `${stage.number}. ${stage.label}`,
      days: limits.stage_limits_business_days[stage.key],
    }));
  rows.push({
    name: "manager",
    label: "Manager alert, after the handler's task is due",
    days: limits.manager_alert_business_days,
  });

  return (
    // The key refills the fields after a reset or a save.
    <form action={action} className={styles.layout} key={JSON.stringify(limits)}>
      <div className="sheet">
        {rows.map((row) => (
          <label key={row.name} className={styles.row}>
            <span>{row.label}</span>
            <input type="number" name={row.name} defaultValue={row.days} min={1} step={1} required />
            <span className="note" aria-hidden="true">business days</span>
          </label>
        ))}
      </div>
      <div className={styles.side}>
        <p>
          How long a claim can sit in each stage before it goes stale. Saving checks every open claim against the new
          limits.
        </p>
        <p>Resetting the demo puts the original limits back.</p>
        <button className="button primary" disabled={pending}>{pending ? "Saving…" : "Save limits"}</button>
        <div role="status" className={styles.result}>
          {state.error && <p className="error">{state.error}</p>}
          {isCurrent && state.result && <><p><strong>Limits saved</strong></p><Changes changes={state.result.changes} /></>}
        </div>
      </div>
    </form>
  );
}
