import { humanize } from "@/lib/format";

import styles from "./trace-data.module.css";

const isEmpty = (value: unknown) =>
  value === null || value === undefined || value === "" || (Array.isArray(value) && value.length === 0);

/**
 * Anything the agent was given or answered, as readable text. It makes no assumptions about the fields, so a new one
 * shows up by itself. React escapes the text, so an email can't add markup to the page.
 */
export function TraceData({ value }: { value: unknown }) {
  if (isEmpty(value)) return <span className="note">None</span>;
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value)) {
    return (
      <ul className={styles.list}>
        {value.map((item, index) => <li key={index}><TraceData value={item} /></li>)}
      </ul>
    );
  }
  if (typeof value === "object") {
    return (
      <dl className={styles.fields}>
        {Object.entries(value as Record<string, unknown>).map(([name, item]) => (
          <div key={name} className={typeof item === "object" && !isEmpty(item) ? styles.nested : undefined}>
            <dt>{humanize(name)}</dt>
            <dd className={name === "body" ? "letter" : undefined}><TraceData value={item} /></dd>
          </div>
        ))}
      </dl>
    );
  }
  return <span className={styles.text}>{String(value)}</span>;
}
