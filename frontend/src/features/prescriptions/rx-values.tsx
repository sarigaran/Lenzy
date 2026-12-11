import type { Prescription, RxEye } from "@/types/commerce";

import { signed } from "./rx-options";

const COLS: { key: keyof RxEye; label: string; fmt: (v: number | string) => string }[] = [
  { key: "sph", label: "SPH", fmt: (v) => signed(Number(v)) },
  { key: "cyl", label: "CYL", fmt: (v) => signed(Number(v)) },
  { key: "axis", label: "AXIS", fmt: (v) => `${v}°` },
  { key: "add", label: "ADD", fmt: (v) => signed(Number(v)) },
  { key: "bc", label: "BC", fmt: (v) => Number(v).toFixed(1) },
  { key: "dia", label: "DIA", fmt: (v) => Number(v).toFixed(1) },
];

/** Compact OD/OS table; columns with no value on either eye are hidden. */
export function RxValues({ rx }: { rx: Pick<Prescription, "od" | "os"> }) {
  const cols = COLS.filter((c) => rx.od[c.key] != null || rx.os[c.key] != null);
  if (!cols.length) return <p className="text-sm text-muted-foreground">Values will be read from the uploaded file.</p>;
  return (
    <div className="overflow-x-auto">
      <table className="min-w-72 text-sm tabular-nums">
        <thead>
          <tr className="text-left text-xs text-muted-foreground">
            <th className="py-1 pr-6 font-medium">Eye</th>
            {cols.map((c) => (
              <th key={c.key} className="py-1 pr-6 font-medium">{c.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {(["od", "os"] as const).map((eye) => (
            <tr key={eye} className="border-t">
              <td className="py-1.5 pr-6 font-medium">{eye === "od" ? "Right (OD)" : "Left (OS)"}</td>
              {cols.map((c) => {
                const v = rx[eye][c.key];
                return <td key={c.key} className="py-1.5 pr-6">{v == null ? "–" : c.fmt(v)}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
