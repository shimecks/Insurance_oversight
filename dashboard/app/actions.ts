"use server";

import { refresh } from "next/cache";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import { advanceClock, resetSimulator } from "@/lib/api";
import { ROLE_COOKIE } from "@/lib/role";
import type { AdvanceResult } from "@/lib/types";

export type ClockState = { result: AdvanceResult | null; error: string | null };

export async function moveClock(_previous: ClockState, form: FormData): Promise<ClockState> {
  const step = String(form.get("step"));
  try {
    if (step === "reset") {
      await resetSimulator();
      refresh();
      return { result: null, error: null };
    }
    const result = await advanceClock(Number(step));
    refresh();
    return { result, error: null };
  } catch (error) {
    console.error(error);
    return { result: null, error: "The clock didn't move. Check that the claims API is running, then try again." };
  }
}

export async function switchRole(form: FormData) {
  (await cookies()).set(ROLE_COOKIE, String(form.get("role")), { httpOnly: true, sameSite: "lax" });
  redirect("/");
}
