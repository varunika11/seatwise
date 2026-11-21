// Display names and bar colours for the allocation strategies, in comparison order.
export const STRATEGIES = [
  { key: "random", name: "Random", note: "baseline", bar: "var(--bar-random)" },
  { key: "greedy", name: "Greedy", note: "nearest free seat", bar: "var(--bar-greedy)" },
  { key: "min_total", name: "Optimal", note: "min total distance", bar: "var(--bar-best)" },
];

export function strategyName(key) {
  return STRATEGIES.find((s) => s.key === key)?.name ?? key;
}

// Plain-language reasons for an unassigned student. Describes the situation only;
// never promises an action the system doesn't take.
export const REASONS = {
  city_over_capacity: "No center could be assigned because the city has more students than seats.",
  no_centers_in_city: "No center could be assigned because there is no exam center in the city.",
};

export function formatKm(value, digits = 1) {
  if (value === null || value === undefined) return "–";
  return `${value.toLocaleString("en-IN", { minimumFractionDigits: digits, maximumFractionDigits: digits })} km`;
}
