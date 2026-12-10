import { getActivity } from "@/lib/api";
import { formatMoment, humanize, plural } from "@/lib/format";
import type { AgentRun } from "@/lib/types";

const seconds = (value: number) => `${value < 10 ? value.toFixed(1) : Math.round(value)}s`;
const cost = (usd: number) => (usd === 0 ? "$0" : usd < 0.001 ? "under $0.001" : `$${usd.toFixed(3)}`);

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
        {plural(activity.runs.length, "run")}, {cost(activity.cost_usd)} in total. Times here are real, not simulated.
      </p>
      <ul className="runs">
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
        <span className="note block">{seconds(run.seconds)}, {cost(run.cost_usd)}, {run.tokens.toLocaleString("en-US")} tokens</span>
      </summary>
      {run.error && !run.steps.some((step) => step.error === run.error) && <p className="error">{run.error}</p>}
      <ol>
        {run.steps.map((step) => (
          <li key={`${step.name}-${step.started_at}`} className="run-step">
            <span>
              {step.name}
              {step.model && <span className="note block">{step.model}</span>}
              {step.error && <span className="error block">{step.error}</span>}
            </span>
            <span className="note">{seconds(step.seconds)}{step.model && `, ${cost(step.cost_usd)}`}</span>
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
