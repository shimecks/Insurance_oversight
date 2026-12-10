"use client";

import Link from "next/link";
import { useState } from "react";

import { sendAsSomeoneNew } from "@/app/actions";

import styles from "./claim-step.module.css";
import { LongTextField, TextField } from "./fields";
import { useDecision } from "./use-decision";

const EXAMPLE = {
  from_address: "nina.park@example.com",
  subject: "Car accident this morning",
  body: `Hello,

Another car ran a red light and hit my car this morning on Garden Street. The other driver gave me their insurance details. Nobody was hurt.

My policy number is SYN-PA-20417. What do I need to do now?

Thank you,
Nina Park`,
};

/** Demo only: the first email from someone who has no claim. */
export function NewcomerForm() {
  const [email, setEmail] = useState(EXAMPLE);
  const [sent, setSent] = useState(false);
  const { decide, pending, error } = useDecision();
  const change = (field: keyof typeof EXAMPLE) => (value: string) => setEmail({ ...email, [field]: value });

  if (sent) {
    return (
      <div>
        <h2>Email sent</h2>
        <p>It matches no claim, so a person on the team must look at it and open one.</p>
        <div className="row">
          <Link href="/approvals" className="button primary">Open Approvals</Link>
          <button className="button" onClick={() => setSent(false)}>Write another</button>
        </div>
      </div>
    );
  }
  return (
    <div>
      <div>
        <h2>Write as someone new</h2>
        <p className="note">Their first email has no claim yet. This is where every claim starts.</p>
      </div>
      <form
        className={styles.form}
        onSubmit={(event) => {
          event.preventDefault();
          decide(async () => {
            const outcome = await sendAsSomeoneNew(email);
            if (!outcome.error) setSent(true);
            return outcome;
          }, "Email sent");
        }}
      >
        <TextField label="From" type="email" value={email.from_address} onChange={change("from_address")} />
        <TextField label="Subject" value={email.subject} onChange={change("subject")} />
        <LongTextField label="Message" className="letter" rows={10} value={email.body} onChange={change("body")} />
        <div className="row">
          <button className="button primary" disabled={pending || !email.from_address || !email.body.trim()}>
            {pending ? "Sending…" : "Send"}
          </button>
        </div>
        {error && <p role="alert" className="error">{error}</p>}
      </form>
    </div>
  );
}
