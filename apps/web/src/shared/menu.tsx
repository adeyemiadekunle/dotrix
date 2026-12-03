import type { ReactNode } from "react";

import { Ic } from "../core/icons";

export function Mi({
  icon,
  label,
  onClick,
  r,
  danger,
  disabled,
}: {
  icon: string;
  label: ReactNode;
  onClick?: () => void;
  r?: ReactNode;
  danger?: boolean;
  disabled?: boolean;
}) {
  return (
    <button className={`mi ${danger ? "danger" : ""}`} disabled={disabled} onClick={onClick}>
      <Ic n={icon} s={15} />
      {label}
      {r != null && <span className="r">{r}</span>}
    </button>
  );
}

export const Sep = () => <div className="msep" />;
