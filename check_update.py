import re
import requests

patch_url = "https://github.com/alex00153/opti_demo/commit/f6380d59.patch"
headers = {"User-Agent": "Mozilla/5.0"}
resp = requests.get(patch_url, headers=headers, timeout=10)

# Extract diff for run_demo.sh, llm_agent.py, equiv_agent.py, README.md
diffs = resp.text.split("diff --git ")
for d in diffs:
    header = d.split("\n")[0] if d else ""
    for target in [
        "run_demo.sh",
        "llm_agent.py",
        "equiv_agent.py",
        "README.md",
    ]:
        if target in header:
            print(f"=== Diff for {target} ===")
            lines = d.split("\n")
            # print first 40 lines
            print("\n".join(lines[:45]))
            print("...")
