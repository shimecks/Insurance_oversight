"use client";

import { useCallback, useEffect, useState } from "react";

import { formatCost, formatMoment, formatNumber, formatSeconds, humanize, plural } from "@/lib/format";
import type { DraftStatus, EventDraft, EventEmail, EventRecord, EventTrace, LlmCall, TracedRun } from "@/lib/types";

import styles from "./event-panel.module.css";
import { Icon } from "./icons";
import { Letter } from "./letter";
import { TraceData } from "./trace-data";

type Loaded<T> = { state: "loading" } | { state: "failed"; status: number } | { state: "ready"; data: T };

/** Reads one address. `retry` reads it again. */
function useLoaded<T>(url: string): [Loaded<T>, () => void] {
  const [attempt, setAttempt] = useState(0);
  const [loaded, setLoaded] = useState<Loaded<T>>({ state: "loading" });
  useEffect(() => {
    const stop = new AbortController();
    fetch(url, { signal: stop.signal })
      .then(async (response) =>
        setLoaded(response.ok ? { state: "ready", data: await response.json() } : { state: "failed", status: response.status }),
      )
      .catch(() => { if (!stop.signal.aborted) setLoaded({ state: "failed", status: 0 }); });
    return () => stop.abort();
  }, [url, attempt]);
  const retry = useCallback(() => {
    setLoaded({ state: "loading" });
    setAttempt((count) => count + 1);
  }, []);
  return [loaded, retry];
}

/** The emails come from our own records. The agent's side loads after them, because Langfuse can be slow or off. */
export function EventPanel({ claimId, eventKey }: { claimId: string; eventKey: string }) {
  const base = `/claims/${encodeURIComponent(claimId)}/event`;
  const query = `?key=${encodeURIComponent(eventKey)}`;
  const [record, retry] = useLoaded<EventRecord>(base + query);

  if (record.state === "loading") return <Loading>Loading the event</Loading>;
  if (record.state === "failed") {
    return (
      <div className={styles.section}>
        <p role="alert" className="error">This event couldn&apos;t be loaded. Check that the claims API is running.</p>
        <button type="button" className="button" onClick={retry}>Try again</button>
      </div>
    );
  }
  const { emails, draft, has_trace: hasTrace } = record.data;
  return (
    <>
      <div className={styles.section}>
        {emails.map((email) => <Email key={email.email_id} email={email} />)}
        {draft && <Draft draft={draft} />}
        {emails.length === 0 && !draft && <p>This event has no email.</p>}
      </div>
      <section aria-labelledby="agent-side" className={styles.section}>
        <h3 id="agent-side" className={styles.title}>What the agent read and answered</h3>
        {hasTrace ? (
          <Trace url={`${base}/trace${query}`} />
        ) : (
          <p>
            No agent run is linked to this event. Either a person or the system recorded it, it came with the demo&apos;s
            history, or tracing was off at the time.
          </p>
        )}
      </section>
    </>
  );
}

function Loading({ children }: { children: string }) {
  return (
    <div role="status" className={styles.section}>
      <p className="note">{children}</p>
      <div className="working-bar" />
    </div>
  );
}

function Email({ email }: { email: EventEmail }) {
  const received = email.direction === "inbound";
  return (
    <article className={styles.email}>
      <h3 className={styles.title}>{received ? "Email received" : email.sent_automatically ? "Email sent automatically" : "Email sent"}</h3>
      <dl className={styles.address}>
        <div><dt>From</dt><dd>{email.from_address}</dd></div>
        <div><dt>To</dt><dd>{email.to_address}</dd></div>
        <div><dt>Date</dt><dd>{formatMoment(email.sent_at)}</dd></div>
        <div><dt>Subject</dt><dd>{email.subject || "No subject"}</dd></div>
        {email.attachments.length > 0 && (
          <div>
            <dt>Attached</dt>
            <dd>
              <ul>
                {email.attachments.map((file) => (
                  <li key={file.source_file}>
                    {humanize(file.type)} <span className="note">{file.source_file}, {file.status}</span>
                  </li>
                ))}
              </ul>
            </dd>
          </div>
        )}
      </dl>
      <Letter body={email.body} />
    </article>
  );
}

const DRAFT_STATE: Record<DraftStatus, string> = {
  awaiting_handler: "Not sent. It is waiting for the handler.",
  awaiting_manager: "Not sent. It is waiting for the manager.",
  approved: "Approved, but not sent yet.",
  sent: "Sent.",
  rejected: "Rejected. It was never sent.",
  outdated: "Never sent, because it went out of date.",
};

/** Says who wrote the text. When a person changed it, shows both versions. */
function Draft({ draft }: { draft: EventDraft }) {
  const sent = draft.status === "sent";
  const origin = !draft.written_by_agent
    ? "The handler wrote this email."
    : draft.from_template
      ? "The agent filled in an approved template. No AI model wrote this text."
      : "The agent wrote this email.";
  const changes =
    draft.edited === null
      ? draft.written_by_agent && "The agent's first version wasn't recorded, so any edits can't be shown."
      : draft.edited
        ? "A person changed it before approving."
        : sent && "Nobody changed it.";
  return (
    <article className={styles.email}>
      <h3 className={styles.title}>{sent ? "How it was written" : "Draft"}</h3>
      <p>{[DRAFT_STATE[draft.status], origin, changes].filter(Boolean).join(" ")}</p>
      {draft.edited ? (
        <div className={styles.versions}>
          <Version title="What the agent wrote" subject={draft.original_subject ?? ""} body={draft.original_body ?? ""} />
          <Version title={sent ? "What was sent" : "After the edit"} subject={draft.subject} body={draft.body} />
        </div>
      ) : (
        !sent && <Version title={`To ${draft.to_address}`} subject={draft.subject} body={draft.body} />
      )}
      {draft.handler_notes.length > 0 && (
        <div className={styles.notes}>
          <h4><Icon name="note" size={14} /> The agent&apos;s notes for the handler</h4>
          <ul>{draft.handler_notes.map((text) => <li key={text}>{text}</li>)}</ul>
          <p className="note">Not part of the email.</p>
        </div>
      )}
    </article>
  );
}

function Version({ title, subject, body }: { title: string; subject: string; body: string }) {
  return (
    <div className={styles.version}>
      <h4>{title}</h4>
      <p className={styles.subject}>{subject}</p>
      <Letter body={body} />
    </div>
  );
}

function Trace({ url }: { url: string }) {
  const [trace, retry] = useLoaded<EventTrace>(url);
  if (trace.state === "loading") return <Loading>Loading the trace from Langfuse. This can take a few seconds</Loading>;
  if (trace.state === "failed") {
    return (
      <div role="alert" className={styles.problem}>
        <p>
          {trace.status === 503
            ? "The trace can't be loaded, because Langfuse is off or can't be reached. Any email above comes from our own records, so it is complete."
            : "The trace couldn't be loaded. Check that the claims API is running."}
        </p>
        <button type="button" className="button" onClick={retry}>Try again</button>
      </div>
    );
  }
  const { runs, missing } = trace.data;
  return (
    <div className={styles.runs}>
      {runs.length > 0 && <p className="note">Recorded by Langfuse. Times here are real, not simulated.</p>}
      {runs.map((run) => <Run key={run.trace_id} run={run} />)}
      {missing > 0 && (
        <div className={styles.problem}>
          <p>
            Langfuse doesn&apos;t have {plural(missing, "run")} linked to this event. A new run may not have arrived yet, and
            old ones may have been deleted.
          </p>
          <button type="button" className="button" onClick={retry}>Check again</button>
        </div>
      )}
    </div>
  );
}

function Run({ run }: { run: TracedRun }) {
  const approval = run.reason === "approval";
  return (
    <section className={styles.run}>
      <header>
        <h4>{approval ? "After a person's decision" : `Agent run: ${humanize(run.reason).toLowerCase()}`}</h4>
        <p className="note">{formatMoment(run.started_at)}, {formatSeconds(run.seconds)}</p>
      </header>
      {run.failed && <p className="error">This run failed. {run.error}</p>}
      {run.calls.length === 0 && (
        <p>
          {approval
            ? "The decision continued the paused run. The AI model wasn't asked anything."
            : "The AI model wasn't asked anything. This run used only templates and rules."}
        </p>
      )}
      {run.calls.map((call, index) => <Call key={index} call={call} />)}
      {run.url && <a href={run.url} target="_blank" rel="noreferrer">Open the full trace in Langfuse</a>}
    </section>
  );
}

function Call({ call }: { call: LlmCall }) {
  const [raw, setRaw] = useState(false);
  const answered = call.answer !== null && call.answer !== undefined;
  return (
    <article className={styles.call}>
      <header>
        <h5>{call.step}</h5>
        <p className="note">
          {[call.model, formatSeconds(call.seconds), call.cost_usd > 0 && formatCost(call.cost_usd), `${formatNumber(call.tokens)} tokens`].filter(Boolean).join(", ")}
        </p>
        <button type="button" className="button plain" aria-pressed={raw} onClick={() => setRaw(!raw)}>
          {raw ? "Show as text" : "Show raw JSON"}
        </button>
      </header>
      {call.error && <p className="error">{call.error}</p>}
      {raw ? (
        <pre className={styles.raw} tabIndex={0} aria-label="Raw JSON">
          {JSON.stringify({ instructions: call.instructions, read: call.facts, answered: call.answer }, null, 2)}
        </pre>
      ) : (
        <>
          <details open>
            <summary>What it read</summary>
            <TraceData value={call.facts} />
          </details>
          <details>
            <summary>Its instructions</summary>
            <p className={styles.instructions}>{call.instructions ?? "None were recorded."}</p>
          </details>
          <details open>
            <summary>What it answered</summary>
            {answered ? <TraceData value={call.answer} /> : <p>No answer was recorded.</p>}
          </details>
        </>
      )}
    </article>
  );
}
