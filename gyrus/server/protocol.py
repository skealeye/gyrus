"""JSON messages between the backend and the UI. Every message has a "t" (type) field.

Client -> server: spawn{cwd,cols,rows,req[,resume,model,effort,verbose,autoResume]} (resume "continue" or a Claude id;
                  model/effort/verbose as a restored session had them; autoResume false: Auto-resume off), input{sid,data}, resize{sid,cols,rows},
                  kill{sid}, forget{sid} (tile closed or restarted: kills it if alive, frees its state),
                  focus{sid}, dismiss{sid}, conversation{sid}, history{sid}, summaries{},
                  control{sid,kind,value}  (kind model|effort|remote|verbose|cancel|autoresume; a model value is a
                  /model picker label, set for this session only; autoresume on|off is the hub's own switch),
                  snapshot{enabled,sessions:[{sid,name,slot,minimized,pinned}][,req,flush]} (what the restore file needs
                  from the UI; nothing is written while enabled is false; flush: write now, answered by saved),
                  conversations{req,cwd}, outside{req}, sleep{sid,req} (the tab sleeps: answered by slept, then
                  the session ends as with forget)
Server -> client: spawned{sid,req}, slept{req,record} (record {cwd,claudeId,model,effort,verbose,autoResume}, or null),
                  spawn_failed{req,reason,message} (reason folder|conversation|start|claude),
                  saved{req,ok} (a flushed snapshot is written, or ok false: it couldn't be),
                  output{sid,data}, exit{sid,code}, ids{sid,claudeId} (a session's Claude id, learned or changed),
                  conversations{req,items:[{id,first,last,at,count,questions,mtime,tag[,sid]}]} (tag open|outside|null;
                  sid for open ones), outside{req,items:[{id,cwd,at,question,answer}]},
                  status{sid,state,since,message,ended}, error{sid,message[,kind]} (kind: a model/remote
                  control the hub couldn't finish in Claude's menu), attention{sid,message} (Claude's own
                  dialog waits on the user, e.g. first-time Remote Control consent),
                  conversation{sid,exchanges:[{question,answer,tools,at,last}]} (latest 50),
                  history{sid,exchanges:[...same]} (latest 200), conversation_changed{sid},
                  summary{sid,question,answer,at,count,activity} (pushed on every transcript or status change;
                  question/answer/at null before the first question; answer is the last text block),
                  summaries{items:[{sid,question,answer,at,count,activity}]} (the cache, for the asking client),
                  stats{sid,model_id,model_name,effort,tokens_in,tokens_out,context_pct,cost_usd,share_5h},
                  limits{five_hour,seven_day,at}  (each window {pct,resets_at} or null),
                  controls{sid,pending:{kind:value},waiting,restarting,remote,verbose,autoResume,resumeAt,resumeBy,
                  resumeNote}  (resumeAt: Unix s the session resumes after a usage limit, by "claude" or "gyrus", or
                  null; resumeNote: why Gyrus didn't resume it: draft|busy|again|unknown, or null)
"""

import json

UNAUTHORIZED = 4401


def encode(t: str, **fields) -> str:
    return json.dumps({"t": t, **fields})


def decode(raw: str) -> dict:
    msg = json.loads(raw)
    if not isinstance(msg, dict) or "t" not in msg:
        raise ValueError("message needs a 't' field")
    return msg
