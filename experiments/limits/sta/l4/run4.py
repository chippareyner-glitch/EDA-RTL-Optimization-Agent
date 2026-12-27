"""Use exactly the L2 mapper and L3 screening protocol with an independent cache."""

import sys, argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "l3"))
import explore3
from explore3 import STA, ROOT, REFERENCE

OUT = ROOT / "l4"

if __name__ == "__main__":
    explore3.OUT = OUT
    p = argparse.ArgumentParser()
    p.add_argument("modules", nargs="+")
    p.add_argument("--jobs", type=int, default=8)
    args = p.parse_args()
    for name in args.modules:
        explore3.screen(name, args.jobs)
