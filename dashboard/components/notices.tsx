"use client";

import { createContext, type ReactNode, use, useCallback, useRef, useState } from "react";

import { Icon } from "./icons";
import styles from "./notices.module.css";

const NoticeContext = createContext<(text: string) => void>(() => {});

/** Confirms what just happened. Needed because a decided item leaves the page along with its own message. */
export const useNotify = () => use(NoticeContext);

export function Notices({ children }: { children: ReactNode }) {
  const [notice, setNotice] = useState<{ id: number; text: string } | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const notify = useCallback((text: string) => {
    clearTimeout(timer.current);
    setNotice({ id: Date.now(), text });
    timer.current = setTimeout(() => setNotice(null), 6000);
  }, []);

  return (
    <NoticeContext value={notify}>
      {children}
      <div role="status" className={styles.region}>
        {notice && (
          <p key={notice.id} className={styles.notice}>
            <Icon name="check" /> {notice.text}
          </p>
        )}
      </div>
    </NoticeContext>
  );
}
