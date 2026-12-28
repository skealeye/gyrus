import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Exchange, HubClient, SessionStatus } from "../net/hubClient";
import { submitText } from "./compose";
import "./Conversation.css";

// Minimal prose: fenced blocks, paragraphs, and `code` spans. Not full markdown.
function inline(text: string): ReactNode[] {
  return text.split(/(`[^`\n]+`)/g).map((part, i) =>
    part.length > 2 && part.startsWith("`") && part.endsWith("`") ? <code key={i}>{part.slice(1, -1)}</code> : part,
  );
}

export function Prose({ text }: { text: string }) {
  const out: ReactNode[] = [];
  text.split(/```[^\n]*\n?/).forEach((chunk, i) => {
    if (i % 2 === 1) {
      out.push(<pre key={i}>{chunk.replace(/\n$/, "")}</pre>);
    } else {
      chunk.split(/\n{2,}/).filter((p) => p.trim()).forEach((p, j) => out.push(<p key={`${i}-${j}`}>{inline(p.trim())}</p>));
    }
  });
  return <div className="prose">{out}</div>;
}

export function Conversation({ client, sid, status }: { client: HubClient; sid: string | null; status: SessionStatus | null }) {
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [text, setText] = useState("");
  const scroller = useRef<HTMLDivElement>(null);
  const ask = status?.state === "permission" && !status.ended;
  const ended = !!status?.ended;

  useEffect(() => {
    if (!sid) return;
    let dead = false;
    const load = () => void client.conversation(sid).then((ex) => { if (!dead) setExchanges(ex); }, () => {}); // a failed read keeps what is shown; the next change reloads
    load();
    const off = client.onConversationChanged(sid, load);
    return () => { dead = true; off(); };
  }, [client, sid]);

  useEffect(() => {
    const el = scroller.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [exchanges]);

  const send = (data: string): boolean => {
    if (!sid || ended) return false;
    client.send(sid, data);
    return true;
  };
  const answer = (key: string) => send(key);
  const cardKey = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); send("\x1b"); }
    else if (e.key === "1" || e.key === "2" || e.key === "3") { e.preventDefault(); answer(e.key); }
  };

  return (
    <div className="convo">
      <div className="convo-scroll" ref={scroller}>
        {exchanges.length === 0 ? (
          <div className="convo-empty">Conversation will appear after the first reply</div>
        ) : exchanges.map((x, i) => (
          <div className="exchange" key={`${x.at}-${i}`}>
            <div className="bubble">{x.question}</div>
            {x.tools > 0 && <div className="tools-hidden">· {x.tools} tool call{x.tools === 1 ? "" : "s"} hidden</div>}
            {x.answer && <Prose text={x.answer} />}
          </div>
        ))}
      </div>
      {ask && (
        <div className="perm-card" role="group" aria-label="Permission request" tabIndex={0} onKeyDown={cardKey}>
          <div className="perm-text">{status?.message || "Claude needs permission"}</div>
          <div className="perm-actions">
            <button className="btn btn-primary" onClick={() => answer("1")}><kbd>1</kbd> Yes</button>
            <button className="btn" onClick={() => answer("2")}><kbd>2</kbd> Yes, don't ask again</button>
            <button className="btn" onClick={() => answer("3")}><kbd>3</kbd> No, tell Claude</button>
          </div>
        </div>
      )}
      <div className="convo-input">
        <textarea aria-label="Message Claude" rows={1} value={text} disabled={ended} placeholder="Message Claude…"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            e.stopPropagation();
            if (e.key === "Escape") { e.preventDefault(); send("\x1b"); }
            else if (ask && !text && (e.key === "1" || e.key === "2" || e.key === "3")) cardKey(e);
            else if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              if (submitText(text, send)) setText("");
            }
          }} />
      </div>
    </div>
  );
}
