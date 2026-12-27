from explore import WORK, BASE, ThreadPoolExecutor, run_map
import json


def remap(group, i, cutoff):
    d = WORK / group

    def alt(row):
        c, a, t, key = row
        cost, area, delay = run_map(i, (d / (key + ".v")).read_text(), alternate=True)
        return round(c + cost, 6), a, t, area, delay, key

    choices = {}
    for line in (d / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        if r[1] < BASE[i][0] and r[2] < BASE[i][1] and r[0] < cutoff:
            choices.setdefault((r[1], r[2]), r)
    with ThreadPoolExecutor(6) as pool:
        rows = sorted(pool.map(alt, choices.values()))
    print(group, len(rows), rows[:4])
    (d / "pair.json").write_text(json.dumps(rows))
    return rows


if __name__ == "__main__":
    remap("compact_acc", 5, 0.74)
    remap("compact", 6, 0.53)
    remap("prefix", 2, 0.75)
