"use client";

import { useRouter } from "next/navigation";
import { useId, useState, useTransition } from "react";

import { decideDraft } from "@/app/actions";
import { humanize, plural, WAITING_LABEL } from "@/lib/format";
import type { DraftStatus, DraftToApprove, Person, PolicyPassage, WaitingOn } from "@/lib/types";

import styles from "./draft-review.module.css";
import { Icon } from "./icons";
import { Letter, unresolvedNotes } from "./letter";
import { useNotify } from "./notices";

type Props = {
  item: DraftToApprove;
  /** Who may decide now. More than one when the claim has no handler yet. */
  reviewers: Person[];
  /** Opens after the decision is saved. */
  next?: string;
};

/** A reply the agent wrote that has not been sent, with everything a person needs to decide on it. */
export function DraftReview({ item, reviewers, next }: Props) {
  const { draft } = item;
  const forManager = draft.status === "awaiting_manager";
  const id = useId();
  const [mode, setMode] = useState<"read" | "edit" | "reject">("read");
  const [subject, setSubject] = useState(draft.subject);
  const [body, setBody] = useState(draft.body);
  const [note, setNote] = useState("");
  const [waitingOn, setWaitingOn] = useState<WaitingOn | "">("");
  const [reviewerId, setReviewerId] = useState(reviewers[0].user_id);
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();
  const notify = useNotify();
  const router = useRouter();

  const reviewer = reviewers.find((person) => person.user_id === reviewerId) ?? reviewers[0];
  const shown = mode === "edit" ? { subject, body } : draft;
  const notes = unresolvedNotes(shown.subject) + unresolvedNotes(shown.body);
  const approveLabel =
    !forManager && draft.route === "handler_then_manager" ? "Approve and pass to the manager" : "Approve and send";

  const said: Record<DraftStatus, string> = {
    sent: `Sent to ${item.policyholder_name}`,
    approved: "Approved",
    awaiting_manager: "Approved. It now needs the manager",
    awaiting_handler: forManager ? "Sent back to the handler" : "It still needs the handler",
    rejected: "Draft rejected. Nothing was sent",
    outdated: "Not sent, because it is out of date",
  };

  const decide = (approved: boolean) =>
    start(async () => {
      const { result, error: problem } = await decideDraft(draft.draft_id, {
        user_id: reviewer.user_id,
        approved,
        ...(approved ? {} : { note: note.trim() || undefined }),
        ...(approved && mode === "edit" ? { subject, body } : {}),
        ...(approved && waitingOn ? { waiting_on: waitingOn } : {}),
      });
      setError(problem);
      if (!result) return;
      notify(said[result]);
      if (next) router.push(next, { scroll: false });
    });

  return (
    <article className={styles.draft} aria-labelledby={`${id}-state`}>
      <header className={styles.state}>
        <h2 id={`${id}-state`}>Not sent</h2>
        <p>
          {forManager
            ? `${item.handler_name ?? "The handler"} approved it. It needs a second approval from ${reviewer.name}.`
            : `Waiting for ${reviewers.length > 1 ? "any handler on the team" : reviewer.name} to approve it.`}
        </p>
      </header>

      {item.moved_since && (
        <p className={`${styles.warning} ${styles.moved}`}>
          <Icon name="alert" /> The claim changed stage after this was written. Check that it still fits, or reject it.
        </p>
      )}
      <div className={styles.why}>
        <h3>Why it needs a person</h3>
        <ul>
          {draft.route_reasons.map((reason) => <li key={reason}>{reason}</li>)}
          {draft.route_reasons.length === 0 && <li>No reason was recorded</li>}
        </ul>
        {draft.handler_notes.length > 0 && (
          <div className={styles.notes}>
            <h3><Icon name="note" size={14} /> {forManager ? "Notes for the handler" : "Notes for you"}</h3>
            <ul>{draft.handler_notes.map((text) => <li key={text}>{text}</li>)}</ul>
            <p className="note">Only your team sees these. They are not part of the email.</p>
          </div>
        )}
        {item.notes.map((text, index) => (
          <p key={index} className={styles.sentBack}><strong>The manager sent it back:</strong> {text}</p>
        ))}
        {item.passages.length > 0 && <Passages passages={item.passages} />}
      </div>

      {mode === "edit" ? (
        <div className={styles.paper}>
          <div className="field">
            <label htmlFor={`${id}-subject`}>Subject</label>
            <input id={`${id}-subject`} value={subject} maxLength={300} onChange={(e) => setSubject(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor={`${id}-body`}>Message</label>
            <textarea
              id={`${id}-body`}
              className={`letter ${styles.editor}`}
              rows={12}
              maxLength={20000}
              value={body}
              onChange={(e) => setBody(e.target.value)}
              autoFocus
            />
          </div>
        </div>
      ) : (
        <div className={styles.paper}>
          <p className={styles.subject}>{draft.subject}</p>
          <p className="note">To {draft.to_address}</p>
          <Letter body={draft.body} />
        </div>
      )}

      <footer className={styles.actions}>
        {notes > 0 && mode !== "reject" && (
          <p className={styles.warning}>
            <Icon name="alert" />
            <span>
              The email still has {plural(notes, "note")} in square brackets.{" "}
              {forManager
                ? "Send it back so the handler can fix it."
                : `Take ${notes === 1 ? "it" : "them"} out before you approve.`}
            </span>
          </p>
        )}

        {mode === "reject" && (
          <div className="field">
            <label htmlFor={`${id}-note`}>
              {forManager ? "What should the handler change?" : "Why are you rejecting it? (optional)"}
            </label>
            <textarea
              id={`${id}-note`}
              rows={3}
              maxLength={2000}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              autoFocus
            />
          </div>
        )}

        <div className={styles.decide}>
          {!forManager && mode !== "reject" && (
            <div className={styles.options}>
              {reviewers.length > 1 && (
                <label>
                  Approve as
                  <select value={reviewerId} onChange={(e) => setReviewerId(e.target.value)}>
                    {reviewers.map((person) => (
                      <option key={person.user_id} value={person.user_id}>{person.name}</option>
                    ))}
                  </select>
                </label>
              )}
              <label>
                Then the claim waits on
                <select value={waitingOn} onChange={(e) => setWaitingOn(e.target.value as WaitingOn | "")}>
                  <option value="">No change</option>
                  {Object.entries(WAITING_LABEL).map(([key, label]) => (
                    <option key={key} value={key}>{humanize(label)}</option>
                  ))}
                </select>
              </label>
            </div>
          )}

          {mode === "reject" ? (
            <div className="row">
              <button
                className="button danger"
                onClick={() => decide(false)}
                disabled={pending || (forManager && !note.trim())}
              >
                {pending ? "Saving…" : forManager ? "Send back to the handler" : "Reject draft"}
              </button>
              <button className="button plain" onClick={() => setMode("read")} disabled={pending}>Cancel</button>
            </div>
          ) : (
            <div className="row">
              <button
                className={`button ${notes > 0 ? "" : "primary"}`}
                onClick={() => decide(true)}
                disabled={pending || notes > 0 || (mode === "edit" && !body.trim())}
              >
                {pending ? "Saving…" : approveLabel}
              </button>
              {mode === "read" && !forManager && (
                <button
                  className={`button ${notes > 0 ? "primary" : ""}`}
                  onClick={() => setMode("edit")}
                  disabled={pending}
                >
                  Edit draft
                </button>
              )}
              {mode === "edit" ? (
                <button
                  className="button plain"
                  onClick={() => { setMode("read"); setSubject(draft.subject); setBody(draft.body); }}
                  disabled={pending}
                >
                  Discard edits
                </button>
              ) : (
                <button className="button danger" onClick={() => setMode("reject")} disabled={pending}>
                  {forManager ? "Send back" : "Reject"}
                </button>
              )}
            </div>
          )}
        </div>
        {error && <p role="alert" className="error">{error}</p>}
      </footer>
    </article>
  );
}

/** What the agent read in the policy documents before it wrote the draft, so a person can check it. */
function Passages({ passages }: { passages: PolicyPassage[] }) {
  return (
    <details className={styles.passages}>
      <summary>
        <Icon name="note" size={14} /> The agent searched the policies and used {plural(passages.length, "passage")}
      </summary>
      <ol>
        {passages.map((passage) => (
          <li key={`${passage.source}:${passage.section}`}>
            <p className={styles.source}>
              {passage.section} <span className="note">in {policyName(passage.source)}</span>
            </p>
            <blockquote>{passage.text}</blockquote>
          </li>
        ))}
      </ol>
    </details>
  );
}

const policyName = (file: string) => humanize(file.replace(/\.md$/, "").replaceAll("-", " "));
