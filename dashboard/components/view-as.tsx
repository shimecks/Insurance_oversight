import { switchRole } from "@/app/actions";
import { firstName } from "@/lib/format";
import type { Person } from "@/lib/types";

type Props = { person: Person; isManager?: boolean; returnTo: string };

/** Demo only: look at the same page as someone else. */
export function ViewAs({ person, isManager = false, returnTo }: Props) {
  return (
    <form action={switchRole}>
      <input type="hidden" name="role" value={isManager ? "manager" : person.user_id} />
      <input type="hidden" name="return_to" value={returnTo} />
      <button className="button">View as {firstName(person.name)}</button>
    </form>
  );
}
