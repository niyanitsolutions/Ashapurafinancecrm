/** A bounded preview with the complete original text available by keyboard/touch. */
export function CompactText({ text }: { text: string }) {
  if (text.length <= 110 && text.split("\n").length < 4) return <span className="crm-complete-text">{text}</span>;
  return <details className="crm-long-text"><summary><span>{text.slice(0, 110)}…</span><span className="crm-read-more">Read more</span></summary><div className="crm-complete-text">{text}</div></details>;
}
