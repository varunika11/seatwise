// Pure helpers for the allocation map (kept out of the component so they're easy to test).

export const LINE_CAP = 300;

export function cityKey(city) {
  return String(city).trim().toLowerCase();
}

// Lines (student -> assigned center) to draw for one city, at most `cap` of them.
// city === "" means "All cities": no lines, to keep the map readable and fast.
export function linesFor(city, pairs, studentCity, cap = LINE_CAP) {
  if (!city) return { lines: [], total: 0 };
  const inCity = pairs.filter((p) => cityKey(studentCity[p.student_id] ?? "") === city);
  return { lines: inCity.slice(0, cap), total: inCity.length };
}
