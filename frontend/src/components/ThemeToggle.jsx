import { useEffect, useState } from "react";

const KEY = "seatwise-theme";
const NEXT = { system: "light", light: "dark", dark: "system" };
const LABEL = { system: "Theme: system", light: "Theme: light", dark: "Theme: dark" };

function readMode() {
  try {
    return localStorage.getItem(KEY) || "system";
  } catch {
    return "system";
  }
}

// matchMedia is missing in some environments (old browsers, test DOMs): treat as light.
function systemQuery() {
  return typeof window.matchMedia === "function" ? window.matchMedia("(prefers-color-scheme: dark)") : null;
}

function apply(mode) {
  const dark = mode === "dark" || (mode === "system" && Boolean(systemQuery()?.matches));
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

export default function ThemeToggle() {
  const [mode, setMode] = useState(readMode);

  useEffect(() => {
    apply(mode);
    try {
      localStorage.setItem(KEY, mode);
    } catch {
      /* not saved: still applies for this visit */
    }
    const media = mode === "system" ? systemQuery() : null;
    if (!media) return undefined;
    const follow = () => apply("system");
    media.addEventListener("change", follow);
    return () => media.removeEventListener("change", follow);
  }, [mode]);

  return (
    // The visible text is the accessible name (no title/aria-label that would differ from it).
    <button type="button" className="btn small" onClick={() => setMode(NEXT[mode])}>
      {LABEL[mode]}
    </button>
  );
}
