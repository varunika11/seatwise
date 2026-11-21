import { useEffect, useState } from "react";

// Map shapes are drawn on a canvas, which can't use CSS variables directly.
// This reads the current theme's token values and re-reads them when the theme changes.
function read(names) {
  const style = getComputedStyle(document.documentElement);
  return Object.fromEntries(names.map((n) => [n, style.getPropertyValue(`--${n}`).trim()]));
}

export default function useThemeTokens(names) {
  const key = names.join(",");
  const [tokens, setTokens] = useState(() => read(names));
  useEffect(() => {
    const list = key.split(",");
    setTokens(read(list));
    const observer = new MutationObserver(() => setTokens(read(list)));
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => observer.disconnect();
  }, [key]);
  return tokens;
}
