import { getActivity } from "@/lib/api";
import { formatCost, formatMoment, formatNumber, formatSeconds, humanize, plural } from "@/lib/format";
import type { AgentRun } from "@/lib/types";

import styles from "./agent-activity.module.css";


/** Render inside Suspense: Langfuse can take seconds to answer. */
export async function AgentActivity({ claimId }: { claimId: string }) {
  const activity = await getActivity(claimId);
  if (!activity) {
    return <p>Agent activity can&apos;t be loaded, because Langfuse is off or can&apos;t be reached. The timeline is complete.</p>;
  }
  if (activity.runs.length === 0) return <p>The agent hasn&apos;t worked on this claim yet.</p>;
  return (
    <>
      <p className="note">
        {plural(activity.runs.length, "run")}, {formatCost(activity.cost_usd)} in total. Times here are real, not simulated.
      </p>
      <ul className={styles.runs}>
        {activity.runs.map((run) => <li key={run.trace_id}><Run run={run} /></li>)}
      </ul>
    </>
  );
}

function Run({ run }: { run: AgentRun }) {
  return (
    <details open={run.failed}>
      <summary>
        {humanize(run.reason)}, {formatMoment(run.started_at)}
        {run.failed && <strong className="error"> Failed</strong>}
        <span className="note block">{formatSeconds(run.seconds)}, {formatCost(run.cost_usd)}, {formatNumber(run.tokens)} tokens</span>
      </summary>
      {run.error && !run.steps.some((step) => step.error === run.error) && <p className="error">{run.error}</p>}
      <ol>
        {run.steps.map((step) => (
          <li key={`${step.name}-${step.started_at}`} className={styles.step}>
            <span>
              {step.name}
              {step.model && <span className="note block">{step.model}</span>}
              {step.error && <span className="error block">{step.error}</span>}
            </span>
            <span className="note">{formatSeconds(step.seconds)}{step.model && `, ${formatCost(step.cost_usd)}`}</span>
          </li>
        ))}
      </ol>
      {run.passages.length > 0 && (
        <>
          <h3>Policy passages used</h3>
          <ul>
            {run.passages.map((passage) => (
              <li key={`${passage.source}-${passage.section}`}>
                {passage.section} <span className="note">{passage.source}, match {passage.score.toFixed(2)}</span>
              </li>
            ))}
          </ul>
        </>
      )}
      {run.url && <a href={run.url} target="_blank" rel="noreferrer">Open the full trace in Langfuse</a>}
    </details>
  );
}
