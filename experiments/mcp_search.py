"""Compare bounded recipe policies through the same MCP service. Run from repo root."""
import argparse
import asyncio
from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import sys
import time

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from experiments.menu import first_pair, options, menu_prompt, select_pair, prior_pair
from src.config import llm_config, WORKSPACE_ROOT
from src.optimizer.llm_client import DeepSeekClient, ModelUnavailable
from src.workflow.state import ppa_cost, sta_verdict


def fixed(info, batch, history):
    first = next(iter(info["source"]), "sklansky-level-opt")
    if batch == 0:
        return [["gold", first], ["prev", "xsafe-simple-gates"]]
    seed = history[0].get("id", "gold")
    return [[seed, "xsafe-gates-bal"], [seed, "xsafe-aig-rw-rf-bal"]]


def prompt(info, history):
    # No HDL, file paths, identifiers or raw tool diagnostics go to the provider.
    obs = {k: info[k] for k in ("cells", "gold", "source", "hints", "recipes")}
    obs["history"] = [{k: r[k] for k in ("id", "parent", "recipe", "metrics", "status")
                       if k in r} for r in history]
    return ("Choose TWO hardware optimization actions. Answer ONLY JSON "
            '[["parent","recipe"],["parent","recipe"]]. '
            "Parent is gold, a measured id, or prev for result of first action in this batch. "
            "Use listed recipes. Source recipes only on gold. Avoid repeats. "
            "Goal: strictly reduce area without increasing delay_ps vs gold. Minimize "
            "0.5*area_ratio+0.3*delay_ratio. Depth is diagnostic only. "
            "Source rewrites match this RTL. Try those before arithmetic or gate recipes. "
            "If a carry chain is deep try prefix arithmetic. xsafe-* are gate passes, "
            "balance can recover lost timing. "
            + ("Final batch. Use measured results. " if history else "One more batch follows. ")
            + json.dumps(obs, separators=(",", ":")))


def parse_actions(raw):
    actions = json.loads(raw.strip().removeprefix("```json").removesuffix("```"))
    if not isinstance(actions, list) or len(actions) != 2 or not all(
        isinstance(a, list) and len(a) == 2 and all(isinstance(x, str) for x in a)
        for a in actions
    ):
        raise ValueError("Expected two pairs")
    return actions


async def search(case, policy, output):
    folder = output / policy / f"case{case}"
    folder.mkdir(parents=True, exist_ok=False)
    start = time.monotonic()
    model = None
    if policy in ("ai", "guided"):
        config = replace(llm_config, max_tokens=512, reasoning_effort=llm_config.reasoning_effort or "none", timeout_seconds=25, fallback_models="")
        model = DeepSeekClient(config=config, token_limit=3500)
    server = StdioServerParameters(command=sys.executable, args=[
        "-m", "experiments.rtl_server", "--case", str(case), "--out", str(folder / "run")],
        env={k: os.environ[k] for k in ("PATH", "HOME", "PYTHONPATH", "LANG") if k in os.environ})
    history = []
    report = dict(case=case, policy=policy, history=history, checks=[], errors=[])
    async with stdio_client(server) as (reader, writer), ClientSession(reader, writer) as client:
        await client.initialize()
        available = {tool.name for tool in (await client.list_tools()).tools}

        async def call(name, **args):
            if name not in available:
                raise RuntimeError("Missing MCP tool " + name)
            result = await client.call_tool(name, args)
            if result.isError:
                raise ValueError(result.content[0].text[:200])
            return result.structuredContent or json.loads(result.content[0].text)

        info = await call("inspect_design")
        baseline = info["gold"]
        report.update(design=info, final=baseline, selected="gold")
        for batch in range(2):
            if policy == "prior":
                actions = prior_pair(info, batch, history)
            elif policy == "guided":
                if batch == 0:
                    actions = first_pair(info)
                else:
                    choices = options(info, history)
                    report["options"] = choices
                    try:
                        answer = await asyncio.to_thread(model.generate, menu_prompt(info, history, choices))
                        actions = select_pair(answer, choices)
                        report["chosen"] = choices.index(actions)
                    except (ModelUnavailable, ValueError) as exc:
                        report["errors"].append(str(exc))
                        break
            elif model:
                try:
                    raw = await asyncio.to_thread(model.generate, prompt(info, history))
                    actions = parse_actions(raw)
                except (ModelUnavailable, ValueError) as exc:
                    report["errors"].append(str(exc))
                    break
            else:
                actions = fixed(info, batch, history)
            prev = "gold"
            for parent, recipe in actions:
                parent = prev if parent == "prev" else parent
                try:
                    if (parent, recipe) in [(r["parent"], r["recipe"]) for r in history]:
                        raise ValueError("Duplicate")
                    result = await call("try_recipe", parent=parent, recipe=recipe)
                except ValueError as exc:
                    result = dict(parent=parent, recipe=recipe, status="failed", error=str(exc))
                prev = result.get("id", "gold")
                result["elapsed"] = round(time.monotonic() - start, 2)
                history.append(result)
                print(case, policy, result, flush=True)
        viable = [r for r in history if "metrics" in r and
                  sta_verdict(baseline, r["metrics"])["accepted"]]
        for row in sorted(viable, key=lambda r: ppa_cost(r["metrics"], baseline)):
            check = await call("verify_candidate", candidate=row["id"])
            report["checks"].append(check)
            if check["accepted"]:
                report.update(selected=row["id"], final=row["metrics"])
                break
    selected = report["selected"]
    path = (WORKSPACE_ROOT / f"opti_demo_repo/opti_demo-main/case/case{case}/rtl.v"
            if selected == "gold" else folder / "run" / selected / "candidate.v")
    shutil.copyfile(path, folder / "optimized.v")
    report.update(runtime_s=round(time.monotonic()-start, 2), tokens=0, attempts=0)
    if model:
        report.update(model=model.active_model, tokens=model.prompt_tokens + model.completion_tokens,
                      attempts=model.attempts, usage_unknown=model.usage_unknown)
    (folder / "result.json").write_text(json.dumps(report, indent=2) + "\n")
    print(case, policy, selected, report["runtime_s"], report["tokens"], report["errors"], flush=True)
    return report


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", nargs="+", type=int, choices=range(1, 9), required=True)
    parser.add_argument("--policy", choices=["fixed", "ai", "guided", "prior"], required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    for case in args.cases:
        result = await search(case, args.policy, args.out.resolve())
        if result["errors"]:
            raise SystemExit("Policy failed; see result.json")


if __name__ == "__main__":
    asyncio.run(main())
