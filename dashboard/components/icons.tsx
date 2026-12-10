import type { ClaimStatus } from "@/lib/types";

const PATHS = {
  pipeline: "M4 5v14M10 5v9M16 5v12M22 5v5",
  approvals: "M14 4H7a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-6M9.5 12.5l3 3L21 7",
  mailbox: "M3.5 6.5h18v13h-18zM3.5 7l9 7 9-7",
  inbox: "M3.5 13.5 6 5h13l2.5 8.5v6h-18zM3.5 13.5h5.5a3.5 3.5 0 0 0 7 0h5.5",
  sent: "M21 4 3.5 11l6.5 3.5L13.5 21 21 4ZM10 14.5 21 4",
  swarm: "M3 6h9M7 12h13M5 18h7M16 18h6M16 6h3",
  handlers: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7ZM2.5 20c0-3.5 2.8-6 6.5-6s6.5 2.5 6.5 6M16 4.5a3.5 3.5 0 0 1 0 6.2M18.5 14.6c2.2.9 3.5 2.9 3.5 5.4",
  limits: "M4 18a9 9 0 1 1 17 0M12.5 15.5 17 9",
  check: "m5 12.5 5 5L20 7",
  cross: "M6 6l12 12M18 6 6 18",
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM12 7v5l3.5 2",
  alert: "M12 3.5 2.5 20h19L12 3.5ZM12 10v4.5M12 17.3v.2",
  raised: "M12 20V5M5.5 11 12 4.5l6.5 6.5",
  person: "M12 11.5a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM4.5 20.5c0-3.9 3.3-6.5 7.5-6.5s7.5 2.6 7.5 6.5",
  file: "M6 3h8l5 5v13H6zM14 3v5h5",
  move: "M4 12h15M13 6l6 6-6 6",
  note: "M4 19h4L19.5 7.5l-4-4L4 15zM13 6l4 4",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14ZM16 16l5 5",
  back: "M20 12H5M11 6l-6 6 6 6",
  closed: "M5 11h14v10H5zM8 11V7.5a4 4 0 0 1 8 0V11",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 16 }: { name: IconName; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 25 25"
      fill="none"
      stroke="currentColor"
      strokeWidth={size > 18 ? 1.6 : 2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}

const STATUS_ICON: Record<ClaimStatus, IconName> = {
  on_track: "check",
  due_soon: "clock",
  stale: "alert",
  escalated: "raised",
};

export const StatusIcon = ({ status, size = 13 }: { status: ClaimStatus; size?: number }) => (
  <Icon name={STATUS_ICON[status]} size={size} />
);

const EVENT_ICON: Record<string, IconName> = {
  email_received: "mailbox",
  email_sent: "sent",
  document_received: "file",
  stage_moved: "move",
  note: "note",
  alert: "alert",
  approval: "approvals",
  closed: "closed",
};

export const EventIcon = ({ kind }: { kind: string }) => <Icon name={EVENT_ICON[kind] ?? "note"} size={15} />;
