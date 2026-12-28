"""Optional independent replay against a checkout containing NativeStaEvaluator."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from statistics import mean
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parents[2]
PROFILE = "l10_best"


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def replay(checkout, jobs):
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(checkout.resolve()))
    from src.tools import sta_evaluator as sta

    data = json.loads((HERE / "results/l10_sta.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        sta.OUTPUT_DIR = root
        agent = sta.NativeStaEvaluator()
        mapper = subprocess.check_output([agent.yosys_bin, "-V"], text=True).strip()
        if (
            mapper != data["mapper"]
            or digest(agent.liberty) != data["liberty_sha256"]
            or list(agent.flows) != data["flow_order"]
        ):
            raise ValueError("Changed synthesis protocol")

        def measure(row):
            i = row["case"]
            paths = {
                "original": HERE.parents[1] / f"opti_demo_repo/opti_demo-main/case/case{i}/rtl.v",
                PROFILE: HERE / f"sta/{PROFILE}/case{i}.v",
            }
            trials = {}
            for key, path in paths.items():
                out = root / f"case{i}" / key
                if digest(path) != row[key]["sha256"]:
                    raise ValueError(f"Changed file {path}")
                agent.evaluate(path, row["top"], out)
                measured = json.loads((out / "timing_summary.json").read_text())
                flows = [measured["flows"][f] for f in agent.flows]
                if flows != [f[:2] for f in row[key]["flows"]]:
                    raise ValueError(f"Mismatch on {path}: {flows}")
                trials[key] = flows
            a, t = zip(*trials["original"])
            x, y = zip(*trials[PROFILE])
            pp = 50 * (1 - sum(x) / sum(a)) + 30 * (1 - sum(y) / sum(t))
            return dict(case=i, flows=trials, pp=round(pp, 9))

        with ThreadPoolExecutor(jobs) as pool:
            rows = list(pool.map(measure, data["rows"]))
        return dict(
            evaluator_sha256=digest(sta.__file__),
            mapper=mapper,
            liberty_sha256=digest(agent.liberty),
            specify_sha256=digest(agent.spec_file),
            flow_order=list(agent.flows),
            report_sha256=digest(HERE / "results/l10_sta.json"),
            rows=rows,
            mean_pp=round(mean(r["pp"] for r in rows), 8),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("checkout", type=Path)
    p.add_argument("--jobs", type=int, default=5)
    p.add_argument("--save", type=Path)
    args = p.parse_args()
    result = replay(args.checkout, args.jobs)
    if args.save:
        args.save.write_text(json.dumps(result, indent=2) + "\n")
    print(result["mean_pp"])
