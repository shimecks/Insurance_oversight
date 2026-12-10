"use client";

import { type KeyboardEvent, useRef, useState, useTransition } from "react";

import { sendAsClaimant } from "@/app/actions";
import { firstName } from "@/lib/format";

import styles from "./mailbox.module.css";

const EXAMPLES = [
  ["Ask about documents", "What documents do you still need from me?"],
  ["Ask for an update", "Is there any update?"],
  ["Mention a lawyer", "I have spoken to a lawyer about the accident, and they will be contacting you."],
  ["Appeal", "I want to appeal the decision on my claim. I don't think all of my evidence was considered."],
];

type Props = {
  claimId: string;
  name: string;
  /** Documents the claim still needs. The demo makes a sample of each one that is ticked. */
  missing: { type: string; name: string }[];
};

export function Composer({ claimId, name, missing }: Props) {
  const [documents, setDocuments] = useState<string[]>([]);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [withSubject, setWithSubject] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();
  const field = useRef<HTMLTextAreaElement>(null);

  const empty = !body.trim() && documents.length === 0;
  const send = () => {
    if (empty || pending) return;
    start(async () => {
      const outcome = await sendAsClaimant(claimId, {
        subject,
        body: body.trim() || "Please find the documents attached.",
        documents,
      });
      setError(outcome.error);
      if (outcome.error) return;
      setDocuments([]);
      setSubject("");
      setBody("");
      setWithSubject(false);
    });
  };
  const sendOnShortcut = (event: KeyboardEvent) => {
    if (event.key !== "Enter" || !(event.metaKey || event.ctrlKey)) return;
    event.preventDefault();
    send();
  };

  return (
    <form
      className={styles.composer}
      aria-label={`Write as ${name}`}
      onSubmit={(event) => { event.preventDefault(); send(); }}
      onKeyDown={sendOnShortcut}
    >
      <div className={styles.examples}>
        <span className="note">Try:</span>
        {EXAMPLES.map(([label, text]) => (
          <button key={label} type="button" title={text} onClick={() => { setBody(text); field.current?.focus(); }}>
            {label}
          </button>
        ))}
      </div>
      <div className={styles.write}>
        {withSubject && (
          <input
            aria-label="Subject"
            placeholder="Subject"
            maxLength={200}
            value={subject}
            onChange={(event) => setSubject(event.target.value)}
            autoFocus
          />
        )}
        <textarea
          ref={field}
          className="letter"
          aria-label="Message"
          placeholder={`Write as ${firstName(name)}…`}
          rows={2}
          maxLength={10000}
          value={body}
          onChange={(event) => setBody(event.target.value)}
        />
      </div>
      {missing.length > 0 && (
        <details className={styles.attach}>
          <summary>Attach sample documents{documents.length > 0 && ` (${documents.length})`}</summary>
          <div>
            <label>
              <input
                type="checkbox"
                checked={documents.length === missing.length}
                onChange={(event) => setDocuments(event.target.checked ? missing.map((one) => one.type) : [])}
              />{" "}
              Everything still needed
            </label>
            {missing.map((one) => (
              <label key={one.type}>
                <input
                  type="checkbox"
                  checked={documents.includes(one.type)}
                  onChange={(event) =>
                    setDocuments(
                      event.target.checked ? [...documents, one.type] : documents.filter((type) => type !== one.type),
                    )
                  }
                />{" "}
                {one.name}
              </label>
            ))}
          </div>
        </details>
      )}
      <div className={styles.sendRow}>
        <button className="button primary" disabled={pending || empty}>{pending ? "Sending…" : "Send"}</button>
        {!withSubject && (
          <button type="button" className="button plain" onClick={() => setWithSubject(true)}>New subject</button>
        )}
        {error ? <p role="alert" className="error">{error}</p> : <span className="note">Ctrl or Cmd + Enter sends</span>}
      </div>
    </form>
  );
}
