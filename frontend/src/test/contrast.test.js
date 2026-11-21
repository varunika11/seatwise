// @vitest-environment node
// Enforces WCAG AA contrast for every colour pair the UI uses, in both themes.
// Text needs 4.5:1; graphics (bars, marks, control borders) need 3:1.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const css = readFileSync(new URL("../theme.css", import.meta.url), "utf8");

function tokens(theme) {
  const block = css.match(new RegExp(`:root\\[data-theme="${theme}"\\]\\s*\\{([^}]*)\\}`));
  if (!block) throw new Error(`no ${theme} token block in theme.css`);
  return Object.fromEntries([...block[1].matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{6})/g)].map((m) => [m[1], m[2]]));
}

function luminance(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

const TEXT = ["ink", "muted", "accent-text", "danger", "warning", "success"];
const GRAPHICS = ["bar-random", "bar-greedy", "bar-best", "accent", "field-border"];
const PLAIN_BACKGROUNDS = ["bg", "surface", "accent-tint"];

const PAIRS = [
  ...TEXT.flatMap((fg) => PLAIN_BACKGROUNDS.map((bg) => [fg, bg, 4.5])),
  ["danger", "danger-bg", 4.5],
  ["warning", "warning-bg", 4.5],
  ["muted", "danger-bg", 4.5],
  ["muted", "warning-bg", 4.5],
  ["ink", "danger-bg", 4.5],
  ["ink", "warning-bg", 4.5],
  ["on-accent", "accent", 4.5],
  ...GRAPHICS.flatMap((fg) => PLAIN_BACKGROUNDS.map((bg) => [fg, bg, 3])),
];

describe.each(["light", "dark"])("%s theme", (theme) => {
  const t = tokens(theme);

  it("defines every token the checks use", () => {
    for (const [fg, bg] of PAIRS) {
      expect(t[fg], `--${fg}`).toBeDefined();
      expect(t[bg], `--${bg}`).toBeDefined();
    }
  });

  it.each(PAIRS)("--%s on --%s meets %s:1", (fg, bg, minimum) => {
    expect(contrast(t[fg], t[bg])).toBeGreaterThanOrEqual(minimum);
  });
});

describe("contrast formula", () => {
  it("matches known values", () => {
    expect(contrast("#000000", "#FFFFFF")).toBeCloseTo(21, 5);
    expect(contrast("#777777", "#FFFFFF")).toBeCloseTo(4.48, 2);
  });
});
