#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""loop — give a model a repair task, let it work through the harness, grade what it hands in.

    loop.py run TASK --condition B|C|E|F|G|H [--model claude-opus-5-5] [--effort medium]
                     [--max-turns 30] [--out DIR]

The conditions of the first pilot (the plan's B, C, E, F):

    B  the xarray program; the model sees what Python reports (parse errors, exceptions)
    C  B, the program checked against its document's declarations (structured
       diagnostics), and the task's oracle during the search
    E  the LyX document; the translator's and compiler's structured diagnostics
    F  E and the task's oracle during the search
    G  E with the bare document: the prose that states a value some task changes is
       cut (``tasks.py make --bare``); the same as E for a base without such prose
    H  F with the bare document

The model works only through tools that answer in JSON (read a file, the
statements, replace one statement, nest one deeper or shallower, check, run,
and in C and F verify against the oracle); it has no shell. The oracle file and
the right formula are never in its directory. When it submits, or runs out of
turns, the candidate is graded by ``tasks.py grade`` with the same oracle in every
condition.

``--model replay:FILE`` replays the tool calls listed in FILE (a JSON list of
``{"name": ..., "input": {...}}``) instead of calling a model, to check the loop
without spending anything.

The answer is one JSON object: the grade, each turn's tool calls and their
answers, the tokens and seconds. It is also written to ``DIR/trial.json``.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCH = HERE / "sch.py"
TASKS = HERE / "tasks.py"

CONDITIONS = {
    "B": {"form": "xarray", "contract": False, "oracle": False},
    "C": {"form": "xarray", "contract": True, "oracle": True},
    "E": {"form": "document", "contract": False, "oracle": False},
    "F": {"form": "document", "contract": False, "oracle": True},
    "G": {"form": "document", "contract": False, "oracle": False, "bare": True},
    "H": {"form": "document", "contract": False, "oracle": True, "bare": True},
}

# USD per million tokens (input, output), for the cost column; cache reads at 0.05x input.
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50)}


def out(obj, code=0):
    print(json.dumps(obj, ensure_ascii=False, indent=1))
    sys.exit(code)


def fail(msg):
    out({"ok": False, "error": msg}, 2)


def call(script, *args, timeout=None):
    r = subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, text=True,
                       timeout=timeout)
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        return {"ok": False, "error": (r.stderr or r.stdout).strip()[-400:]}


# ---------------------------------------------------------------- the tools
def tool_specs(cond):
    obj = {"type": "object", "additionalProperties": False}
    specs = [
        {"name": "read_file", "description": "Read a file of the working directory (the document or program, "
                                             "TASK.md, a data file).",
         "input_schema": {**obj, "properties": {"path": {"type": "string"}}, "required": ["path"]}},
        {"name": "statements", "description": "The statements of the document or program, each with its id "
                                              "(f1, f2, ...), line, depth (how many loops enclose it) and text.",
         "input_schema": {**obj, "properties": {}, "required": []}},
        {"name": "edit", "description": "Replace the statement with this id by new text (one line of LaTeX for a "
                                        "document, one line of Python for a program). The id stays the same.",
         "input_schema": {**obj, "properties": {"id": {"type": "string"}, "text": {"type": "string"}},
                          "required": ["id", "text"]}},
        {"name": "move", "description": "Nest the statement with this id deeper or shallower: depth 0 is the top "
                                        "level, each enclosing loop adds 1. Its text and its place in the order stay "
                                        "the same. A loop's body ends at the first statement that is not deeper "
                                        "than the loop.",
         "input_schema": {**obj, "properties": {"id": {"type": "string"}, "depth": {"type": "integer"}},
                          "required": ["id", "depth"]}},
        {"name": "check", "description": CHECK_DOC[cond_key(cond)],
         "input_schema": {**obj, "properties": {}, "required": []}},
        {"name": "run", "description": "Run the document or program and report printed scalars, result files "
                                       "with their statistics, and the error if it fails.",
         "input_schema": {**obj, "properties": {}, "required": []}},
    ]
    if cond["oracle"]:
        specs.append({"name": "verify", "description": "Run, then compare the results with the task's "
                                                       "independent checks; says which pass and which fail.",
                      "input_schema": {**obj, "properties": {}, "required": []}})
    specs.append({"name": "submit", "description": "Hand in the current version as your repair. Ends the task.",
                  "input_schema": {**obj, "properties": {}, "required": []}})
    return [{**s, "strict": True} for s in specs]


def cond_key(cond):
    return next(k for k, v in CONDITIONS.items() if v == cond)


CHECK_DOC = {
    "B": "Parse the program (Python syntax only).",
    "C": "Run the program under the declarations of its document: each statement's value must have the axes "
         "declared for its target, and a rename must stay within a declared kind of index. Structured "
         "diagnostics.",
    "E": "Translate and compile the document; the index checks of every equation. Structured diagnostics.",
    "F": "Translate and compile the document; the index checks of every equation. Structured diagnostics.",
}
CHECK_DOC["G"] = CHECK_DOC["E"]
CHECK_DOC["H"] = CHECK_DOC["F"]


class Work:
    """The working directory of one trial and the tools on it."""

    def __init__(self, task, cond, dest, timeout):
        self.task, self.cond, self.dest, self.timeout = task, cond, dest, timeout
        r = call(TASKS, "make", task, "--form", cond["form"], "--out", dest, *(["--bare"] if cond.get("bare") else []))
        if not r.get("ok"):
            fail(f"make: {r.get('error')}")
        self.doc = Path(r["doc"])
        self.statement = Path(r["statement"]).read_text()

    def run_tool(self, name, inp):
        if name == "read_file":
            p = (self.dest / inp["path"]).resolve()
            if not p.is_relative_to(self.dest.resolve()) or not p.is_file():
                return {"ok": False, "error": f"no file {inp['path']} in the working directory"}
            text = p.read_text(errors="replace")
            return {"ok": True, "path": inp["path"], "text": text[:20000], "truncated": len(text) > 20000}
        if name == "statements":
            s = call(SCH, "structure", self.doc)
            return {"ok": s.get("ok", False), "statements": [
                {k: st[k] for k in ("id", "line", "depth", "body") if k in st} for st in s.get("statements", [])]}
        if name == "edit":
            return call(SCH, "edit", self.doc, "--id", inp["id"], "--body", inp["text"], "--out", self.doc)
        if name == "move":
            return call(SCH, "move", self.doc, "--id", inp["id"], "--depth", inp["depth"], "--out", self.doc)
        if name == "check":
            if self.cond["contract"]:
                return call(SCH, "check", self.doc, "--contract", "--timeout", self.timeout)
            return self.plain(call(SCH, "check", self.doc))
        if name == "run":
            return self.plain(self.summary(call(SCH, "run", self.doc, "--timeout", self.timeout)))
        if name == "verify" and self.cond["oracle"]:
            g = call(TASKS, "grade", self.task, self.doc, "--form", self.cond["form"], "--timeout", self.timeout)
            return {"ok": g.get("ok", False), "passed": g.get("passed"), "checks": g.get("checks", []),
                    "run_ok": g.get("run_ok"), "diagnostics": g.get("diagnostics", [])}
        return {"ok": False, "error": f"no tool {name}"}

    @staticmethod
    def summary(run):
        keep = ("ok", "stage", "diagnostics", "scalars", "files", "file_stats", "error")
        return {k: run[k] for k in keep if k in run}

    def plain(self, res):
        """Condition B: what Python itself reports, without the harness's codes and statement ids."""
        if self.cond_name() != "B":
            return res
        res = dict(res)
        res["diagnostics"] = [{"line": d.get("line"), "error": f"{d.get('exception') or d.get('code')}: "
                                                               f"{d.get('message')}"}
                              for d in res.get("diagnostics", [])]
        return res

    def cond_name(self):
        return cond_key(self.cond)


# ---------------------------------------------------------------- the models
SYSTEM = """You repair a scientific computation. The working directory holds one {what} with one wrong \
statement, the data it reads, and TASK.md, which says what it is meant to compute. Use the tools to find \
and fix the wrong statement; change only what is needed. The data files must not be changed. When the \
{what} computes what TASK.md describes, call submit. You have at most {turns} turns."""


class Claude:
    def __init__(self, model, effort, fallbacks):
        import anthropic
        self.client = anthropic.Anthropic()
        self.model, self.effort, self.fallbacks = model, effort, fallbacks

    def step(self, system, messages, tools):
        kw = dict(model=self.model, max_tokens=32000, system=system, messages=messages, tools=tools,
                  output_config={"effort": self.effort})
        if self.fallbacks:
            with self.client.beta.messages.stream(betas=["server-side-fallback-2026-07-01"],
                                                  fallbacks="default", **kw) as s:
                return s.get_final_message()
        with self.client.messages.stream(**kw) as s:
            return s.get_final_message()


class Replay:
    """Tool calls read from a file, in place of a model."""

    model = "replay"

    def __init__(self, path):
        self.calls = json.loads(Path(path).read_text())
        self.k = 0

    def step(self, system, messages, tools):
        from types import SimpleNamespace as NS
        if self.k >= len(self.calls):
            content = [NS(type="text", text="(replay finished)")]
            return NS(content=content, stop_reason="end_turn", usage=None, model="replay")
        c = self.calls[self.k]
        self.k += 1
        content = [NS(type="tool_use", id=f"r{self.k}", name=c["name"], input=c.get("input", {}))]
        return NS(content=content, stop_reason="tool_use", usage=None, model="replay")


class Agent:
    """Claude through the Claude Agent SDK, by way of agentic-fabric's adapter.

    The SDK runs the tool loop itself, through the Claude Code CLI and its sign-in. The model sees
    the system prompt and the tools below and nothing else: no built-in tools (``tools=[]``), and
    no settings, CLAUDE.md or hooks from the machine (``setting_sources=[]``).
    """

    def __init__(self, model, effort):
        self.model, self.effort, self.seen = model, effort, None

    def run(self, work, system, prompt, specs, max_turns):
        import asyncio

        from agentic_fabric.adapters.claude_sdk import ClaudeSDKAgentClientAdapter
        from agentic_fabric.ports.agent_client import AgentSpec
        from claude_agent_sdk import AssistantMessage, ResultMessage, SystemMessage, TextBlock, ToolUseBlock, tool

        answers, state = [], {"submitted": False}

        def make(spec):
            name = spec["name"]

            @tool(name, spec["description"], spec["input_schema"])
            async def handler(inp):
                if state["submitted"]:
                    ans = {"ok": False, "error": "the repair was already submitted; the task is over"}
                elif name == "submit":
                    state["submitted"] = True
                    ans = {"ok": True, "submitted": True}
                else:
                    ans = await asyncio.to_thread(work.run_tool, name, inp)
                answers.append(ans)
                return {"content": [{"type": "text", "text": json.dumps(ans)[:30000]}],
                        **({"is_error": True} if ans.get("ok") is False else {})}
            return handler

        tools = [make({k: v for k, v in s.items() if k != "strict"}) for s in specs]
        spec = AgentSpec(name="repair", instructions=system, model_id=self.model, tools=tools,
                         default_options={"tools": [], "setting_sources": [], "strict_mcp_config": True,
                                          "max_turns": max_turns,
                                          "cwd": str(work.dest), "effort": self.effort})
        handle = ClaudeSDKAgentClientAdapter(mode="query").get_or_create_agent(spec)
        turns, result, t = [], None, [time.time()]

        async def go():
            nonlocal result
            async for m in await handle.run(prompt, stream=True):
                if isinstance(m, AssistantMessage):
                    turns.append({"model_seconds": round(time.time() - t[0], 3), "served_by": m.model,
                                  "stop_reason": m.stop_reason,
                                  "text": " ".join(b.text for b in m.content if isinstance(b, TextBlock))[:2000],
                                  "calls": [{"name": b.name.split("__")[-1], "input": b.input}
                                            for b in m.content if isinstance(b, ToolUseBlock)]})
                    t[0] = time.time()
                elif isinstance(m, ResultMessage):
                    result = m
                elif isinstance(m, SystemMessage) and m.subtype == "init":
                    self.seen = sorted(m.data.get("tools", []))

        asyncio.run(go())
        ours = {f"mcp__repair__{s['name']}" for s in specs}
        if self.seen is None:
            fail("the SDK did not report which tools the model was offered")
        if set(self.seen) != ours:
            fail(f"the model was offered other tools than the harness's: {sorted(set(self.seen) - ours)}")
        k = 0
        for turn in turns:
            for c in turn["calls"]:
                c["answer"] = answers[k] if k < len(answers) else None
                k += 1
        turns = [tr for tr in turns if tr["calls"] or tr["text"]]
        u = (result.usage if result else None) or {}
        usage = {"input": u.get("input_tokens", 0), "output": u.get("output_tokens", 0),
                 "cache_read": u.get("cache_read_input_tokens", 0),
                 "cache_write": u.get("cache_creation_input_tokens", 0)}
        if state["submitted"]:
            stop = "submitted"
        elif result is None:
            stop = "no result"
        elif result.subtype == "error_max_turns":
            stop = "turn budget"
        elif result.stop_reason == "refusal":
            stop = "refusal"
        else:
            stop = "no tool call" if result.subtype == "success" else result.subtype
        return turns, usage, state["submitted"], stop, (result.total_cost_usd if result else None)


def blocks(content):
    """The response content as plain dicts, to send back and to record."""
    res = []
    for b in content:
        if hasattr(b, "model_dump"):
            res.append(b.model_dump(exclude_none=True))
        elif b.type == "tool_use":
            res.append({"type": "tool_use", "id": b.id, "name": b.name, "input": b.input})
        else:
            res.append({"type": b.type, "text": getattr(b, "text", "")})
    return res


# ---------------------------------------------------------------- one trial
def trial(args):
    if args.condition not in CONDITIONS:
        fail(f"condition is one of {', '.join(CONDITIONS)}")
    cond = CONDITIONS[args.condition]
    if args.model.startswith("replay:"):
        model = Replay(args.model[len("replay:"):])
    elif args.model.startswith("agent:"):
        model = Agent(args.model[len("agent:"):], args.effort)
    else:
        model = Claude(args.model, args.effort, args.fallbacks)
    dest = Path(args.out) if args.out else Path(tempfile.mkdtemp(prefix="loop-"))
    if dest.exists() and any(dest.iterdir()):
        fail(f"{dest} is not empty")
    work = Work(args.task, cond, dest / "work", args.timeout)
    what = "LyX document" if cond["form"] == "document" else "Python program (xarray)"
    system = SYSTEM.format(what=what, turns=args.max_turns)
    tools = tool_specs(cond)
    messages = [{"role": "user", "content": work.statement +
                 f"\nThe {what} is `{work.doc.name}`. The tools act on it."}]
    turns, usage, t0, submitted, stop = [], {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}, \
        time.time(), False, None
    agent_cost = None
    if isinstance(model, Agent):
        turns, usage, submitted, stop, agent_cost = model.run(work, system, messages[0]["content"], tools,
                                                              args.max_turns)
    for _ in range(0 if isinstance(model, Agent) else args.max_turns):
        t1 = time.time()
        resp = model.step(system, messages, tools)
        u = getattr(resp, "usage", None)
        if u is not None:
            usage["input"] += u.input_tokens or 0
            usage["output"] += u.output_tokens or 0
            usage["cache_read"] += getattr(u, "cache_read_input_tokens", 0) or 0
            usage["cache_write"] += getattr(u, "cache_creation_input_tokens", 0) or 0
        content = blocks(resp.content)
        messages.append({"role": "assistant", "content": content})
        calls = [b for b in content if b["type"] == "tool_use"]
        turn = {"model_seconds": round(time.time() - t1, 3), "stop_reason": resp.stop_reason,
                "served_by": getattr(resp, "model", None),
                "text": " ".join(b.get("text", "") for b in content if b["type"] == "text")[:2000],
                "calls": []}
        turns.append(turn)
        if resp.stop_reason == "refusal":
            stop = "refusal"
            break
        if not calls:
            stop = "no tool call"
            break
        results = []
        for c in calls:
            ans = {"ok": True, "submitted": True} if c["name"] == "submit" else work.run_tool(c["name"], c["input"])
            turn["calls"].append({"name": c["name"], "input": c["input"], "answer": ans})
            results.append({"type": "tool_result", "tool_use_id": c["id"], "content": json.dumps(ans)[:30000],
                            **({"is_error": True} if ans.get("ok") is False else {})})
            submitted = submitted or c["name"] == "submit"
        messages.append({"role": "user", "content": results})
        if submitted:
            stop = "submitted"
            break
    else:
        if not isinstance(model, Agent):
            stop = "turn budget"
    grade = call(TASKS, "grade", args.task, work.doc, "--form", cond["form"], "--timeout", args.timeout)
    price = PRICES.get(getattr(model, "model", ""))
    cost = (None if price is None else round(
        (usage["input"] * price[0] + usage["cache_write"] * price[0] * 1.25 + usage["cache_read"] * price[0] * 0.1
         + usage["output"] * price[1]) / 1e6, 4))
    if agent_cost is not None:
        cost = round(agent_cost, 4)  # the CLI's estimate at API prices, whatever the sign-in is billed as
    res = {"ok": True, "task": args.task, "condition": args.condition, "model": getattr(model, "model", None),
           "effort": None if isinstance(model, Replay) else args.effort, "stop": stop, "submitted": submitted,
           "passed": bool(grade.get("passed")), "restores_base": grade.get("restores_base"),
           "differs_from_base": grade.get("differs_from_base"), "turns": len(turns),
           "tool_calls": sum(len(t["calls"]) for t in turns), "tokens": usage, "cost_usd": cost,
           "seconds": round(time.time() - t0, 3),
           **({"tools_offered": model.seen} if isinstance(model, Agent) else {}), "grade": grade, "trace": turns}
    (dest / "trial.json").write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n")
    out(res)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("task")
    r.add_argument("--condition", required=True, choices=sorted(CONDITIONS))
    r.add_argument("--model", default="claude-opus-5-5", help="a model id (the API), agent:MODEL (the Claude Agent SDK, through "
                        "agentic-fabric and Claude Code's sign-in), or replay:FILE")
    r.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    r.add_argument("--fallbacks", action="store_true",
                   help="let the API answer a refused request with another model (off: a trial is one model)")
    r.add_argument("--max-turns", type=int, default=30)
    r.add_argument("--timeout", default="600")
    r.add_argument("--out", help="the trial's directory (default: a new temporary one)")
    r.set_defaults(f=trial)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
