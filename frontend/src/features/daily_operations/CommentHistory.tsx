import { businessTime, type Row } from "./api";
type Event = { at?: string; actor_id?: string; actor_name?: string; before?: Record<string, unknown> | null; after?: Record<string, unknown> };
export function CommentHistory({ record }: { record?: Row }) {
  const entries = ((record?.history ?? []) as Event[]).map((event, index) => ({ ...event, index })).filter(event => typeof event.after?.remarks === "string" && event.after.remarks.trim() && event.after.remarks !== event.before?.remarks).sort((a,b) => (Date.parse(a.at ?? "") || 0) - (Date.parse(b.at ?? "") || 0) || a.index - b.index);
  const comments = entries.map(event => ({ text: String(event.after!.remarks), at: event.at, author: event.actor_name ?? event.actor_id }));
  if (!comments.length && record?.remarks) comments.push({ text: String(record.remarks), at: String(record.updated_at ?? record.created_at ?? ""), author: undefined });
  return <aside aria-label="Comment History" className="min-w-0 rounded-lg border border-border bg-background p-4"><h2 className="mb-3 font-semibold">Comment History</h2>{!comments.length && <p className="text-sm text-textSecondary">No comments yet.</p>}<ol className="space-y-4">{comments.map((comment,index) => <li key={index} className="border-b border-border pb-3 last:border-0"><p className="text-xs text-textSecondary">{comment.at ? businessTime(comment.at) : "Date not recorded"}</p>{comment.author && <p className="mt-1 break-all text-xs text-textSecondary">Author: {comment.author}</p>}<p className="mt-2 whitespace-pre-wrap break-words text-sm">{comment.text}</p></li>)}</ol></aside>;
}
