"use client";

import { type ReactNode, useId } from "react";

import styles from "./claim-step.module.css";

type ChoiceProps<T extends string> = {
  legend: string;
  options: [T, string][];
  value: T | "";
  onChange: (value: T) => void;
};

export function Choice<T extends string>({ legend, options, value, onChange }: ChoiceProps<T>) {
  const name = useId();
  return (
    <fieldset>
      <legend>{legend}</legend>
      <div className={styles.choices}>
        {options.map(([key, label]) => (
          <label key={key}>
            <input type="radio" name={name} checked={value === key} onChange={() => onChange(key)} /> {label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

type FieldProps = { label: string; hint?: string; value: string; onChange: (value: string) => void };
type InputProps = { id: string; value: string; "aria-describedby"?: string };

function Field({ label, hint, value, children }: Omit<FieldProps, "onChange"> & { children: (props: InputProps) => ReactNode }) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children({ id, value, "aria-describedby": hint ? `${id}-hint` : undefined })}
      {hint && <p id={`${id}-hint`} className="note">{hint}</p>}
    </div>
  );
}

export function TextField({ onChange, type = "text", ...field }: FieldProps & { type?: "text" | "date" | "email" }) {
  return (
    <Field {...field}>
      {(props) => (
        <input
          {...props}
          type={type}
          maxLength={type === "date" ? undefined : 200}
          onChange={(event) => onChange(event.target.value)}
        />
      )}
    </Field>
  );
}

export function LongTextField({ onChange, rows = 3, className, ...field }: FieldProps & { rows?: number; className?: string }) {
  return (
    <Field {...field}>
      {(props) => (
        <textarea
          {...props}
          className={className}
          rows={rows}
          maxLength={2000}
          onChange={(event) => onChange(event.target.value)}
        />
      )}
    </Field>
  );
}

export function MoneyField({ onChange, ...field }: FieldProps) {
  return (
    <Field {...field}>
      {(props) => (
        <div className={styles.money}>
          <span aria-hidden="true">$</span>
          <input
            {...props}
            type="number"
            min="0"
            max="99999999"
            step="0.01"
            inputMode="decimal"
            onChange={(event) => onChange(event.target.value)}
          />
        </div>
      )}
    </Field>
  );
}
