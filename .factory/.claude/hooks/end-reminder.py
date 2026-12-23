#!/usr/bin/env python3
"""UserPromptSubmit hook: remind the user to run /end when they seem to be closing the session.

When the user's message sounds like a sign-off, print context that tells the agent to answer
the message and then remind the user, in one line, to type /end before /exit. /end checks that
the session's work and context are saved. It has disable-model-invocation, so only the user
can start it. Stdout becomes context for the agent; the prompt is never blocked.
Runs on Python 3.9, standard library only.
"""
import json
import os
import re
import sys

# Phrases that signal a wrap-up wherever they appear in a short message. Words that are also
# product vocabulary ("log off", "close the session", "good night") are left to WEAK, so a
# request such as "add a log off button" doesn't fire.
STRONG = re.compile(
    r"\b(wrap(ping)? (it |this |things )?up|signing off|call(ing)? it a (day|night)"
    r"|done for (the )?(today|tonight|day|night|now)|that(.?s| is) (all|it) for (now|today|tonight)"
    r"|(end|clos(e|ing)) (this|my) session"
    r"|before i (go|leave|log off|sign off|head out)|i.?m heading out"
    r"|see you (tomorrow|later|next week))\b"
)
STRONG_MAX = 200  # a longer message is a request or pasted text, not a sign-off
# Phrases that signal a wrap-up only as a whole short message, so "thanks, now fix X" doesn't fire.
_SIGN_OFF = (
    r"(thanks?( you)?( so much)?|thx|ty|that(.?s| is) (all|it|everything)|i.?m (done|good|all set)"
    r"|all (done|set)|nothing else|we.?re done|bye|goodbye|cheers|good ?night|logging off)"
)
WEAK = re.compile(
    r"^((ok(ay)?|great|cool|perfect|awesome|nice|sounds good|looks good)[\s,.!]*)*"
    + _SIGN_OFF
    + r"([\s,.!]+(for now|for today|" + _SIGN_OFF + r"))*[\s,.!]*$"
)

REMINDER = (
    "End-of-session check: the user may be closing this session. Answer their message first. "
    "Then, if they are wrapping up, remind them in one line to type /end before /exit, so this "
    "session's work and context are checked and saved (task board, knowledge bundle, git). "
    "Don't run the /end checklist yourself unless they ask. If they aren't ending, ignore this."
)


def main() -> None:
    # A background agent's prompts come from the dashboard, not from someone at this terminal.
    if os.environ.get("FACTORY_SESSION"):
        return
    try:
        prompt = (json.load(sys.stdin).get("prompt") or "").strip().lower()
    except (ValueError, AttributeError):
        return
    if not prompt or prompt.startswith(("/end", "/exit")):
        return
    if (len(prompt) <= STRONG_MAX and STRONG.search(prompt)) or (len(prompt) <= 60 and WEAK.match(prompt)):
        print(REMINDER)


if __name__ == "__main__":
    main()
