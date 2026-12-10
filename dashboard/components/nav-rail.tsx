"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { Icon, type IconName } from "./icons";
import styles from "./shell.module.css";

type Item = { href: string; label: string; icon: IconName; count?: number; counted?: string };

export function NavRail({ isManager, approvals, emails }: { isManager: boolean; approvals: number; emails: number }) {
  const path = usePathname();
  const groups: Item[][] = [
    [
      { href: "/", label: "Pipeline", icon: "pipeline" },
      { href: "/approvals", label: "Approvals", icon: "approvals", count: approvals, counted: "waiting for you" },
      { href: "/mailbox", label: "Mailbox", icon: "mailbox" },
      { href: "/sent", label: "Sent", icon: "sent" },
    ],
  ];
  if (isManager) {
    groups.push(
      [
        { href: "/inbox", label: "Inbox", icon: "inbox", count: emails, counted: "waiting for the agent" },
        { href: "/swarm", label: "Swarm", icon: "swarm" },
      ],
      [
        { href: "/handlers", label: "Handlers", icon: "handlers" },
        { href: "/limits", label: "Limits", icon: "limits" },
      ],
    );
  }
  const isCurrent = (href: string) => (href === "/" ? path === "/" || path.startsWith("/claims") : path.startsWith(href));

  return (
    <nav className={styles.rail} aria-label="Main">
      <span className={styles.brand}>
        <svg width="30" height="30" viewBox="0 0 30 30" role="img" aria-label="Claims oversight">
          <path d="M4 7h22M4 23h12" stroke="currentColor" strokeWidth="3" />
          <path d="M4 15h22" stroke="#f0a63c" strokeWidth="3" />
        </svg>
      </span>
      {groups.map((items) => (
        <ul key={items[0].href}>
          {items.map((item) => (
            <li key={item.href}>
              <Link href={item.href} className={styles.link} aria-current={isCurrent(item.href) ? "page" : undefined}>
                <Icon name={item.icon} size={21} />
                {item.label}
                {!!item.count && (
                  <span className={styles.badge}>
                    {item.count}
                    <span className="visually-hidden"> {item.counted}</span>
                  </span>
                )}
              </Link>
            </li>
          ))}
        </ul>
      ))}
    </nav>
  );
}
