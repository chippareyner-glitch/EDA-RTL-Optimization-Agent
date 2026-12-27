"""Screen extra designs under the same two frozen Yosys flows as the archives."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "l4"))
from run4 import explore3, STA, REFERENCE, ROOT

OUT = ROOT / "l5"

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("modules", nargs="+")
    parser.add_argument("--jobs", type=int, default=10)
    args = parser.parse_args()
    explore3.OUT = OUT
    for module in args.modules:
        explore3.screen(module, args.jobs)
