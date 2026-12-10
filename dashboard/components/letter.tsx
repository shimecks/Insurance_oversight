// Anything in square brackets except a claim ID, with or without the closing bracket. The API refuses to send it.
const NOTE = /(\[(?!CLM-)[^\]]*(?:\]|$))/;

export const unresolvedNotes = (body: string) => body.split(NOTE).filter((part) => NOTE.test(part)).length;

/** The text of an email. Text in square brackets is highlighted, because it must not be sent. */
export function Letter({ body }: { body: string }) {
  return (
    <div className="letter">
      {body.split(NOTE).map((part, index) => (NOTE.test(part) ? <mark key={index}>{part}</mark> : part))}
    </div>
  );
}
