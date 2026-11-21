// A notice is never colour alone: it always carries a symbol and text.
const SYMBOL = { danger: "✕", warning: "!", success: "✓", info: "i" };

export default function ErrorNotice({ tone = "danger", children }) {
  return (
    <div className={`notice notice-${tone}`} role={tone === "danger" ? "alert" : "status"}>
      <span className="notice-icon" aria-hidden="true">{SYMBOL[tone]}</span>
      <div>{children}</div>
    </div>
  );
}
