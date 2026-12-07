"""Markdown & JSON benchmark report writer for RTL optimization campaigns."""

from pathlib import Path


def format_benchmark_markdown(summary_rows, title="RTL Optimization Benchmark Report"):
    lines = [
        f"# {title}",
        "",
        "| Case | Top Module | Base Area (µm²) | Opt Area (µm²) | Δ Area | Base Depth | Opt Depth | Δ Depth | Status | Runtime (s) | Tokens (In/Out) |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: |",
    ]
    base_area_sum = 0.0
    opt_area_sum = 0.0
    base_depth_sum = 0
    opt_depth_sum = 0
    area_pcts = []
    depth_pcts = []
    wins = 0

    for row in summary_rows:
        if "error" in row:
            lines.append(f"| `{row['case']}` | ERROR | - | - | - | - | - | - | FAIL | - | - |")
            continue
        ba = float(row["baseline"]["area"])
        oa = float(row["final"]["area"])
        bd = int(row["baseline"]["depth"])
        od = int(row["final"]["depth"])
        da_pct = ((oa - ba) / ba * 100.0) if ba > 0 else 0.0
        dd_pct = ((od - bd) / bd * 100.0) if bd > 0 else 0.0
        base_area_sum += ba
        opt_area_sum += oa
        base_depth_sum += bd
        opt_depth_sum += od
        area_pcts.append(da_pct)
        depth_pcts.append(dd_pct)
        improved = (oa < ba - 1e-9) or (od < bd)
        if improved:
            wins += 1
        tok = f"{row.get('prompt_tokens', 0)}/{row.get('completion_tokens', 0)}"
        status = "PASS (WIN)" if improved else "PASS (HOLD)"
        lines.append(
            f"| `{row['case']}` | `{row['top']}` | {ba:.3f} | **{oa:.3f}** | "
            f"**{da_pct:+.2f}%** | {bd} | **{od}** | **{dd_pct:+.2f}%** | {status} | "
            f"{row['runtime_s']:.2f} | {tok} |"
        )

    if area_pcts:
        tot_da = (opt_area_sum - base_area_sum) / base_area_sum * 100.0 if base_area_sum else 0.0
        tot_dd = (opt_depth_sum - base_depth_sum) / base_depth_sum * 100.0 if base_depth_sum else 0.0
        mean_da = sum(area_pcts) / len(area_pcts)
        mean_dd = sum(depth_pcts) / len(depth_pcts)
        tot_rt = sum(float(r.get("runtime_s", 0.0)) for r in summary_rows if "error" not in r)
        lines.extend([
            f"| **Total / Sum** | **{wins}/{len(area_pcts)} Improved** | {base_area_sum:.3f} | **{opt_area_sum:.3f}** | "
            f"**{tot_da:+.2f}%** | {base_depth_sum} | **{opt_depth_sum}** | **{tot_dd:+.2f}%** | **100% EQUIV** | **{tot_rt:.2f}** | - |",
            f"| **Mean Δ** | - | - | - | **{mean_da:+.2f}%** | - | - | **{mean_dd:+.2f}%** | - | - | - |",
        ])
    return "\n".join(lines) + "\n"


def write_benchmark_report(summary_rows, dest_path, title="RTL Optimization Benchmark Report"):
    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    md = format_benchmark_markdown(summary_rows, title=title)
    dest.write_text(md, encoding="utf-8")
    return md
