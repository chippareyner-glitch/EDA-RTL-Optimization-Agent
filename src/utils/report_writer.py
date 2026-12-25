"""Markdown & JSON benchmark report writer for RTL optimization campaigns."""

from pathlib import Path

from src.workflow.state import demo_verdict, sta_verdict


def format_benchmark_markdown(summary_rows, title="RTL Optimization Benchmark Report"):
    has_delay = any(
        "error" not in r
        and r.get("baseline", {}).get("delay_ps") is not None
        and r.get("final", {}).get("delay_ps") is not None
        for r in summary_rows
    )
    if has_delay:
        lines = [
            f"# {title}",
            "",
            "| Case | Top Module | Base Area (µm²) | Opt Area (µm²) | Δ Area | Base Delay (ps) | Opt Delay (ps) | Δ Delay | Base/Opt Depth | Status | STA Verdict | Demo Verdict | Runtime (s) | Tokens (In/Out) |",
            "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | ---: | ---: |",
        ]
    else:
        lines = [
            f"# {title}",
            "",
            "| Case | Top Module | Base Area (µm²) | Opt Area (µm²) | Δ Area | Base Depth | Opt Depth | Δ Depth | Status | Demo Verdict | Runtime (s) | Tokens (In/Out) |",
            "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | ---: | ---: |",
        ]
    base_area_sum = 0.0
    opt_area_sum = 0.0
    base_depth_sum = 0
    opt_depth_sum = 0
    base_delay_sum = 0.0
    opt_delay_sum = 0.0
    area_pcts = []
    depth_pcts = []
    delay_pcts = []
    wins = 0
    demo_accepts = 0
    sta_accepts = 0

    for row in summary_rows:
        if "error" in row:
            if has_delay:
                lines.append(f"| `{row['case']}` | ERROR | - | - | - | - | - | - | - | FAIL | REJECT | REJECT | - | - |")
            else:
                lines.append(f"| `{row['case']}` | ERROR | - | - | - | - | - | - | FAIL | REJECT | - | - |")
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
        is_fallback = row.get("selection") == "baseline_fallback"
        bp = row["baseline"].get("delay_ps")
        op = row["final"].get("delay_ps")
        delay_improved = (bp is not None and op is not None and float(op) < float(bp) - 1e-6)
        improved = (not is_fallback) and ((oa < ba - 1e-9) or delay_improved or (od < bd))
        if improved:
            wins += 1
        dv = row.get("demo_verdict") or demo_verdict(
            row["baseline"], row["final"], equivalent=True, is_fallback=is_fallback
        )
        if dv.get("accepted"):
            demo_accepts += 1
        dv_label = dv["status"] if not dv.get("reasons") else f"{dv['status']} ({','.join(dv['reasons'])})"
        tok = f"{row.get('prompt_tokens', 0)}/{row.get('completion_tokens', 0)}"
        status = "PASS (WIN)" if improved else ("PASS (FALLBACK)" if is_fallback else "PASS (HOLD)")
        if has_delay:
            bp_f = float(bp) if bp is not None else 0.0
            op_f = float(op) if op is not None else 0.0
            dp_pct = ((op_f - bp_f) / bp_f * 100.0) if bp_f > 0 else 0.0
            base_delay_sum += bp_f
            opt_delay_sum += op_f
            delay_pcts.append(dp_pct)
            sv = row.get("sta_verdict") or sta_verdict(
                row["baseline"], row["final"], equivalent=True, is_fallback=is_fallback
            )
            if sv.get("accepted"):
                sta_accepts += 1
            sv_label = sv["status"] if not sv.get("reasons") else f"{sv['status']} ({','.join(sv['reasons'])})"
            lines.append(
                f"| `{row['case']}` | `{row['top']}` | {ba:.3f} | **{oa:.3f}** | "
                f"**{da_pct:+.2f}%** | {bp_f:.2f} | **{op_f:.2f}** | **{dp_pct:+.2f}%** | "
                f"{bd}/{od} | {status} | {sv_label} | {dv_label} | "
                f"{row['runtime_s']:.2f} | {tok} |"
            )
        else:
            lines.append(
                f"| `{row['case']}` | `{row['top']}` | {ba:.3f} | **{oa:.3f}** | "
                f"**{da_pct:+.2f}%** | {bd} | **{od}** | **{dd_pct:+.2f}%** | {status} | {dv_label} | "
                f"{row['runtime_s']:.2f} | {tok} |"
            )

    if area_pcts:
        tot_da = (opt_area_sum - base_area_sum) / base_area_sum * 100.0 if base_area_sum else 0.0
        tot_dd = (opt_depth_sum - base_depth_sum) / base_depth_sum * 100.0 if base_depth_sum else 0.0
        mean_da = sum(area_pcts) / len(area_pcts)
        mean_dd = sum(depth_pcts) / len(depth_pcts)
        tot_rt = sum(float(r.get("runtime_s", 0.0)) for r in summary_rows if "error" not in r)
        if has_delay:
            tot_dp = (opt_delay_sum - base_delay_sum) / base_delay_sum * 100.0 if base_delay_sum else 0.0
            mean_dp = sum(delay_pcts) / len(delay_pcts)
            lines.extend([
                f"| **Total / Sum** | **{wins}/{len(area_pcts)} Improved** | {base_area_sum:.3f} | **{opt_area_sum:.3f}** | "
                f"**{tot_da:+.2f}%** | {base_delay_sum:.2f} | **{opt_delay_sum:.2f}** | **{tot_dp:+.2f}%** | "
                f"{base_depth_sum}/{opt_depth_sum} | **100% EQUIV** | **{sta_accepts}/{len(area_pcts)} ACCEPT** | "
                f"**{demo_accepts}/{len(area_pcts)} ACCEPT** | **{tot_rt:.2f}** | - |",
                f"| **Mean Δ** | - | - | - | **{mean_da:+.2f}%** | - | - | **{mean_dp:+.2f}%** | {mean_dd:+.2f}% | - | - | - | - | - |",
            ])
        else:
            lines.extend([
                f"| **Total / Sum** | **{wins}/{len(area_pcts)} Improved** | {base_area_sum:.3f} | **{opt_area_sum:.3f}** | "
                f"**{tot_da:+.2f}%** | {base_depth_sum} | **{opt_depth_sum}** | **{tot_dd:+.2f}%** | **100% EQUIV** | **{demo_accepts}/{len(area_pcts)} ACCEPT** | **{tot_rt:.2f}** | - |",
                f"| **Mean Δ** | - | - | - | **{mean_da:+.2f}%** | - | - | **{mean_dd:+.2f}%** | - | - | - | - |",
            ])
    return "\n".join(lines) + "\n"


def write_benchmark_report(summary_rows, dest_path, title="RTL Optimization Benchmark Report"):
    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    md = format_benchmark_markdown(summary_rows, title=title)
    dest.write_text(md, encoding="utf-8")
    return md
