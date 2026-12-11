/** Selectable lens powers (mirrors the Prescription validation in Frappe: 0.25 steps). */

function range(from: number, to: number, step: number): number[] {
  const out: number[] = [];
  const n = Math.round((to - from) / step);
  for (let i = 0; i <= n; i++) out.push(Math.round((from + i * step) * 100) / 100);
  return out;
}

export const signed = (v: number) => (v > 0 ? `+${v.toFixed(2)}` : v.toFixed(2));

export const SPH_OPTIONS = range(-20, 10, 0.25).reverse();
export const CYL_OPTIONS = [...range(-6, -0.25, 0.25).reverse(), ...range(0.25, 6, 0.25)];
export const ADD_OPTIONS = range(0.75, 4, 0.25);
export const AXIS_OPTIONS = range(1, 180, 1);

export const RELATIONS = ["Self", "Spouse", "Child", "Parent", "Other"] as const;
export const RX_TYPES = ["Contact Lens", "Spectacle"] as const;
