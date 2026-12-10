"use client";

import { useActionState } from "react";

import { addEmail, type EmailState } from "@/app/actions";

import styles from "./email-form.module.css";

const START: EmailState = { addedId: null, error: null, values: null };

export function EmailForm({ from, subject }: { from: string; subject: string }) {
  const [state, action, pending] = useActionState(addEmail, START);
  // A failed try keeps what was typed. A successful one starts over.
  const values = state.values ?? { from_address: from, subject, body: "" };

  return (
    <form action={action} className={styles.form}>
      <div className="field">
        <label htmlFor="from_address">From</label>
        <input id="from_address" name="from_address" type="email" defaultValue={values.from_address} required />
      </div>
      <div className="field">
        <label htmlFor="subject">Subject</label>
        <input id="subject" name="subject" maxLength={200} defaultValue={values.subject} />
      </div>
      <div className="field">
        <label htmlFor="body">Message</label>
        <textarea id="body" name="body" className="letter" rows={6} maxLength={10000} defaultValue={values.body} required />
      </div>
      <button className="button primary" disabled={pending}>{pending ? "Adding…" : "Add email"}</button>
      <div role="status">
        {state.error && <p className="error">{state.error}</p>}
        {state.addedId && <p>Email added. It is waiting in the inbox.</p>}
      </div>
    </form>
  );
}
