const NOTE = /(\[[A-Z][a-z]+: [^\]]+\])/; // the agent's notes to the person, such as "[Handler: confirm the date.]"

export const unresolvedNotes = (body: string) => body.split(NOTE).filter((part) => NOTE.test(part)).length;

/** The text of an email. Notes the agent left for a person are highlighted. */
export function Letter({ body }: { body: string }) {
  return (
    <div className="letter">
      {body.split(NOTE).map((part, index) => (NOTE.test(part) ? <mark key={index}>{part}</mark> : part))}
    </div>
  );
}
