import "server-only";

import { cookies } from "next/headers";

import { getHandlers } from "./api";

export const ROLE_COOKIE = "demo-role";

/**
 * The handler being viewed as, or null for the manager. Demo only: this is not access control.
 * A saved handler who isn't on the team counts as the manager, so the board can't come up empty.
 */
export async function currentHandlerId(): Promise<string | null> {
  const saved = (await cookies()).get(ROLE_COOKIE)?.value;
  if (!saved || saved === "manager") return null;
  return (await getHandlers()).some((handler) => handler.user_id === saved) ? saved : null;
}
