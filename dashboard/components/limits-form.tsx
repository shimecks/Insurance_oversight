"use client";

import { useActionState } from "react";

import { changeLimits, type UpdateState } from "@/app/actions";
import type { Limits, StageInfo } from "@/lib/types";

import { Changes } from "./changes";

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
    <form action={action} className="limits" key={JSON.stringify(limits)}>
      {rows.map((row) => (
        <label key={row.name}>
          <span>{row.label}</span>
          <input type="number" name={row.name} defaultValue={row.days} min={1} step={1} required />
        </label>
      ))}
      <button disabled={pending}>Save limits</button>
      <div role="status">
        {state.error && <p className="error">{state.error}</p>}
        {isCurrent && state.result && <><p>Limits saved</p><Changes changes={state.result.changes} /></>}
      </div>
    </form>
  );
}
