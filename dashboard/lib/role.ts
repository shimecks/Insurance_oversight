import "server-only";

import { cookies } from "next/headers";

import { getTeam } from "./api";
import type { Person } from "./types";

export const ROLE_COOKIE = "demo-role";

/**
 * Who the dashboard is being viewed as. Demo only: this is not access control.
 * A saved handler who isn't on the team counts as the manager, so the board can't come up empty.
 */
export async function currentUser(): Promise<Person & { isManager: boolean }> {
  const [jar, team] = await Promise.all([cookies(), getTeam()]);
  const saved = jar.get(ROLE_COOKIE)?.value;
  const handler = team.handlers.find((person) => person.user_id === saved);
  return { ...(handler ?? team.manager), isManager: !handler };
}

/** The handler being viewed as, or null for the manager. */
export async function currentHandlerId(): Promise<string | null> {
  const user = await currentUser();
  return user.isManager ? null : user.user_id;
}
