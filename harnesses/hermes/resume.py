import os
import sys

HERMES_APP = os.environ.get("HERMES_APP", os.path.expanduser("~/.hermes/hermes-agent"))
sys.path.insert(0, HERMES_APP)
sid, prompt_file = sys.argv[1], sys.argv[2]
rest = sys.argv[3:]
model = rest[rest.index("-m") + 1] if "-m" in rest else None
provider = rest[rest.index("--provider") + 1] if "--provider" in rest else None
toolsets = rest[rest.index("-t") + 1] if "-t" in rest else None
os.environ.setdefault("HERMES_YOLO_MODE", "1")
import run_agent

_Orig = run_agent.AIAgent

class ResumedAgent(_Orig):
    def __init__(self, *a, **k):
        k["session_id"] = sid
        super().__init__(*a, **k)

    def chat(self, message, stream_callback=None):
        hist = []
        try:
            hist = [m for m in (self._session_db.get_messages_as_conversation(sid) or []) if m.get("role") != "session_meta"]
        except Exception as e:
            print(f"resume: history load failed: {e!r}", file=sys.stderr)
        print(f"resume: session {sid}, {len(hist)} prior messages", file=sys.stderr)
        result = self.run_conversation(message, conversation_history=hist, stream_callback=stream_callback)
        return result["final_response"]

run_agent.AIAgent = ResumedAgent
from hermes_cli import oneshot

sys.exit(oneshot.run_oneshot(open(prompt_file).read(), model=model, provider=provider, toolsets=toolsets))
