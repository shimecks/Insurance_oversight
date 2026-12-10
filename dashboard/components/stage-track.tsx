import type { StageInfo } from "@/lib/types";

import styles from "./stage-track.module.css";

/** Where the claim is in the process. It shows position only: a claim can skip a stage or go back. */
export function StageTrack({ stages, current }: { stages: StageInfo[]; current: string }) {
  const at = stages.findIndex((stage) => stage.key === current);
  return (
    <ol className={styles.track} aria-label="Stages">
      {stages.map((stage, index) => (
        <li
          key={stage.key}
          className={index === at ? styles.current : index < at ? styles.before : undefined}
          aria-current={index === at ? "step" : undefined}
          title={stage.label}
        >
          <span>{stage.number}</span>
          <span className={styles.label}>{stage.label}</span>
        </li>
      ))}
    </ol>
  );
}
