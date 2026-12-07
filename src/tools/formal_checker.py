"""Unbounded output-miter proof at the design's default parameter values.

Supports fast FRAIG-swept combinational equivalence for pure 2-state logic,
exact 4-state miter checking when 'x'/'z' literals are present, and two-stage
sequential verification (clk2fflogic bounded check + async2sync k-induction).
"""

from collections import defaultdict
from itertools import count
import json
from pathlib import Path
import re
from time import monotonic

from src.config import YOSYS_DIR, yosys_config
from src.tools.yosys_runner import check_top, run_yosys, yosys_path
from src.utils.verilog_helper import interface


SEQ_CELL_RE = re.compile(r"\$(?:a?ldff|[as]?dff|dlatch|ff|sr)\w*")
RESET_FF_RE = re.compile(r"\$(?:adff|sdff|aldff|dffsr)\w*")


def output_ports(gold_path, opt_path, top):
    gold = interface(Path(gold_path).read_text(encoding="utf-8-sig"), top)
    opt = interface(Path(opt_path).read_text(encoding="utf-8-sig"), top)
    if gold.signature() != opt.signature():
        raise ValueError("Port or parameter signature mismatch (including order and ranges).")
    ports = [name for name, decl in gold.ports.items() if decl[0] in {"output", "inout"}]
    if not ports:
        raise ValueError("Top module has no observable outputs.")
    return ports


def _module_traits(module):
    """Return (has_sequential_cells, has_undef_bits) for an elaborated RTLIL module."""
    has_seq = False
    has_undef = False
    for port in module.get("ports", {}).values():
        if any(b in ("x", "z") for b in port.get("bits", [])):
            has_undef = True
    for cell in module.get("cells", {}).values():
        if SEQ_CELL_RE.fullmatch(cell["type"]):
            has_seq = True
        for bits in cell.get("connections", {}).values():
            if any(b in ("x", "z") for b in bits):
                has_undef = True
        for val in cell.get("parameters", {}).values():
            if isinstance(val, str) and any(ch in val.lower() for ch in ("x", "z")):
                has_undef = True
    return has_seq, has_undef


def add_pipeline_observers(reference, candidate):
    """A register after A+B may match the sum of two registered operands.

    Build read-only observations for such aligned stages. They become miter
    outputs subject to the same base and induction obligations as the real ports.
    """
    def register_chains(module):
        chains = {}
        for cell in module["cells"].values():
            if cell["type"] in {"$dff", "$adff", "$sdff", "$dffe", "$adffe", "$sdffe"}:
                pins = cell["connections"]
                if "D" in pins and "Q" in pins:
                    chains[tuple(pins["D"])] = tuple(pins["Q"])
        return chains

    gold_reg = register_chains(reference)
    gate_reg = register_chains(candidate)
    if not gold_reg or not gate_reg:
        return False
    input_map = {bit: bit for bit in "01xz"}
    for port, iface in reference["ports"].items():
        if iface["direction"] == "input":
            input_map.update(zip(candidate["ports"][port]["bits"], iface["bits"]))
    buses = [signal["bits"] for group in ("netnames", "ports") for signal in reference[group].values()]
    buses.extend(bus for cell in reference["cells"].values() for bus in cell["connections"].values())
    bit_id = count(1 + max((b for bus in buses for b in bus if isinstance(b, int)), default=1))
    used_names = set(reference["netnames"]) | set(candidate["netnames"])
    used_names.update(reference["cells"])
    used_names.update(candidate["cells"])
    index = count()
    changed = False
    for cell in candidate["cells"].values():
        if cell["type"] != "$add":
            continue
        pins = cell["connections"]
        if any(bit not in input_map for bit in pins["A"] + pins["B"]):
            continue
        left, right = (tuple(input_map[b] for b in pins[p]) for p in ("A", "B"))
        summed = tuple(pins["Y"])
        seen = set()
        while left in gold_reg and right in gold_reg and summed in gate_reg:
            left, right, summed = gold_reg[left], gold_reg[right], gate_reg[summed]
            if (left, right, summed) in seen:
                break
            seen.add((left, right, summed))
            name = next(n for i in index if (n := f"__eda_observe_sum_{i}") not in used_names
                        and n + "_add" not in used_names)
            result = [next(bit_id) for _ in summed]
            reference["cells"][name + "_add"] = {
                **cell, "attributes": {},
                "connections": {"A": list(left), "B": list(right), "Y": result},
            }
            for module, bits in ((reference, result), (candidate, list(summed))):
                module["ports"][name] = {"direction": "output", "bits": bits}
                module["netnames"][name] = {"hide_name": 0, "bits": bits, "attributes": {}}
            changed = True
    return changed


def _extract_state_Analysis(modules):
    """Collect state nets and identify which state bits have reset or init values."""
    states = []
    init_backed = []
    for name in ("reference", "candidate"):
        module = modules[name]
        state_bits = set()
        reset_bits = set()
        for net_info in module["netnames"].values():
            if "init" in net_info.get("attributes", {}):
                reset_bits.update(b for b in net_info["bits"] if isinstance(b, int))
        for cell in module["cells"].values():
            if SEQ_CELL_RE.fullmatch(cell["type"]):
                q_bits = [b for b in cell["connections"].get("Q", []) if isinstance(b, int)]
                state_bits.update(q_bits)
                if RESET_FF_RE.fullmatch(cell["type"]):
                    reset_bits.update(q_bits)
        net_widths = {}
        net_reset = set()
        for net, signal in module["netnames"].items():
            if (net not in module["ports"]
                    and re.fullmatch(r"[a-zA-Z_][\w.]*(?:\[\d+\])*", net)
                    and signal["bits"]
                    and all(bit in state_bits for bit in signal["bits"])):
                net_widths[net] = len(signal["bits"])
                if all(bit in reset_bits for bit in signal["bits"]):
                    net_reset.add(net)
        states.append(net_widths)
        init_backed.append(net_reset)
    return states, init_backed


def state_invariant_commands(work):
    """Strengthen induction with common state names, proved as extra outputs."""
    full_cmds, _, _ = _build_invariant_commands(work)
    return full_cmds


def _parse_sat_counterexample(text):
    """Parse the final SAT counterexample table when FAIL! occurred (not maxsteps induction noise)."""
    if not text or "Reached maximum number of time steps" in text:
        return None
    matches = list(re.finditer(r"^\s*(?P<timed>Time\s+)?Signal Name\b", text, re.M))
    if not matches:
        return None
    block = text[matches[-1].end():]
    timed = bool(matches[-1].group("timed"))
    steps = {}
    trigger_steps = []
    for raw in block.splitlines():
        line = raw.strip()
        if not line or line.startswith("---"):
            continue
        if line.startswith(("ERROR:", "End of script", "** ")):
            break
        parts = line.split()
        if timed:
            if len(parts) < 5:
                continue
            step_tok, sig, dec_tok, _, bin_tok = parts[0], parts[1], parts[2], parts[3], parts[-1]
            if step_tok == "init":
                step = 0
            elif step_tok.isdigit():
                step = int(step_tok)
            else:
                continue
        else:
            if len(parts) < 4:
                continue
            step = 1
            sig, dec_tok, _, bin_tok = parts[0], parts[1], parts[2], parts[-1]
        clean_sig = sig.lstrip("\\")
        steps.setdefault(step, {})[clean_sig] = (dec_tok, bin_tok)
        if clean_sig == "trigger" and "1" in bin_tok and step >= 1:
            trigger_steps.append(step)
    if not steps:
        return None
    fail_step = min(trigger_steps) if trigger_steps else max(steps)
    return fail_step, steps


def _query_comb_outputs(work, inputs_step1, yosys_bin=None):
    """Best-effort fast evaluation of gold vs gate output values at a failing SAT input vector."""
    if not inputs_step1 or not (work / "pair.il").is_file():
        return []
    set_args = []
    for name, (_, bin_val) in list(inputs_step1.items())[:16]:
        if re.fullmatch(r"[01]+", bin_val):
            set_args.append(f"-set \\in_{name} {len(bin_val)}'b{bin_val}")
    if not set_args:
        return []
    script = (
        "read_rtlil pair.il\n"
        "miter -equiv -flatten -make_outputs reference candidate cmp_w\n"
        "hierarchy -top cmp_w\n"
        "opt_expr -keepdc\n"
        f"sat -set-def-inputs {' '.join(set_args)} -show-ports cmp_w\n"
    )
    try:
        out = run_yosys(script, work, name="witness", timeout=3.0, yosys_bin=yosys_bin)
        parsed = _parse_sat_counterexample(out)
        if not parsed:
            return []
        _, steps = parsed
        sigs = steps.get(1, {})
        diffs = []
        for sname, (g_dec, g_bin) in sigs.items():
            if sname.startswith("gold_"):
                port = sname[5:]
                cand_pair = sigs.get("gate_" + port)
                if cand_pair and cand_pair[1] != g_bin:
                    gv = g_dec if g_dec != "--" else f"{len(g_bin)}'b{g_bin}"
                    cv = cand_pair[0] if cand_pair[0] != "--" else f"{len(cand_pair[1])}'b{cand_pair[1]}"
                    diffs.append((port, gv, cv))
        return diffs
    except (RuntimeError, ValueError, OSError):
        return []


def _format_sat_witness(work, text, *, state_map=None, yosys_bin=None, is_comb=False):
    parsed = _parse_sat_counterexample(text)
    if not parsed:
        return ""
    fail_step, steps = parsed
    sigs = steps.get(fail_step, {})
    inputs = {k[3:]: v for k, v in sigs.items() if k.startswith("in_") and k[3:].lower() not in {"clk", "clock"}}
    in_parts = []
    for name, (dec_tok, bin_tok) in list(inputs.items())[:5]:
        val = dec_tok if (dec_tok != "--" and len(bin_tok) > 1) else f"{len(bin_tok)}'b{bin_tok}"
        in_parts.append(f"{name}={val}")

    diffs = _query_comb_outputs(work, inputs, yosys_bin=yosys_bin) if is_comb else []
    diff_parts = [f"{p}: gold={gv} vs opt={cv}" for p, gv, cv in diffs[:3]]
    if state_map and 0 in steps:
        init_sigs = steps[0]
        for sname, (_, g_bin) in init_sigs.items():
            if sname.startswith("gold.__eda_proof_state_"):
                short = sname[5:]
                c_pair = init_sigs.get("gate." + short)
                if c_pair and c_pair[1] != g_bin:
                    diff_parts.append(f"state {state_map.get(short, short)} diverged")
                    break

    bits = []
    if in_parts:
        prefix = f"t={fail_step}: " if not is_comb else ""
        bits.append(prefix + ", ".join(in_parts))
    if diff_parts:
        bits.append("outputs: " + "; ".join(diff_parts))
    return (" (witness " + " | ".join(bits) + ")")[:240] if bits else ""


def _build_invariant_commands(work):
    """Return (full_invariant_cmds, observer_only_cmds) for sequential proofs."""
    modules = {}
    for name in ("reference", "candidate"):
        doc = json.loads((work / (name + ".json")).read_text(encoding="utf-8"))
        modules[name] = doc["modules"][name]
    states, init_backed = _extract_state_Analysis(modules)
    candidates = defaultdict(list)
    for name, width in states[1].items():
        candidates[(name.rsplit(".", 1)[-1], width)].append(name)
    all_pairs = []
    reset_pairs = []
    for name, width in sorted(states[0].items()):
        options = candidates[(name.rsplit(".", 1)[-1], width)]
        target = None
        if states[1].get(name) == width:
            target = name
        elif len(options) == 1:
            target = options[0]
        if target is not None:
            all_pairs.append((name, target))
            if name in init_backed[0] and target in init_backed[1]:
                reset_pairs.append((name, target))

    if add_pipeline_observers(modules["reference"], modules["candidate"]):
        (work / "observed.json").write_text(json.dumps({"modules": modules}), encoding="utf-8")
        observer_cmds = ["design -reset", "read_json observed.json"]
    else:
        observer_cmds = []

    def format_expose(pairs):
        cmds = list(observer_cmds)
        if pairs:
            for i, side in enumerate(("reference", "candidate")):
                cmds.append(f"cd {side}")
                for index, pair in enumerate(pairs):
                    cmds.append(f"rename -output {pair[i]} __eda_proof_state_{index}")
                cmds.append("cd ..")
        return "\n".join(cmds)

    # Prefer reset-backed pairs if some unreset scratch FFs exist, while keeping
    # all_pairs as a secondary attempt if needed.
    primary_pairs = reset_pairs if reset_pairs else all_pairs
    state_map = {f"__eda_proof_state_{idx}": pair[0] for idx, pair in enumerate(primary_pairs)}
    return format_expose(primary_pairs), "\n".join(observer_cmds), state_map


class FormalChecker:
    def __init__(self, yosys_bin=None, timeout=None):
        self.yosys_bin = yosys_bin
        self.timeout = timeout or yosys_config.timeout_equiv

    def verify(self, gold_rtl_path, opt_rtl_path, top_module, work_dir):
        work = Path(work_dir)
        deadline = monotonic() + self.timeout
        try:
            ports = output_ports(gold_rtl_path, opt_rtl_path, top_module)
            template = (YOSYS_DIR / "equiv.ys").read_text(encoding="utf-8")
            template = template.replace("@TOP@", check_top(top_module)).replace(
                "@GOLD@", yosys_path(gold_rtl_path)).replace("@CANDIDATE@", yosys_path(opt_rtl_path))
            prep, proof_template = template.split("# PROOF")
            run_yosys(prep, work, name="elaborate", timeout=self.timeout, yosys_bin=self.yosys_bin)

            ref_mod = json.loads((work / "reference.json").read_text(encoding="utf-8"))["modules"]["reference"]
            cand_mod = json.loads((work / "candidate.json").read_text(encoding="utf-8"))["modules"]["candidate"]
            ref_seq, ref_undef = _module_traits(ref_mod)
            cand_seq, cand_undef = _module_traits(cand_mod)
            has_seq = ref_seq or cand_seq
            has_undef = ref_undef or cand_undef

            if not has_seq:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    return False, f"Formal verification exceeded {self.timeout}s; see {work}"
                proof = work / "formal_proof.txt"
                proof.unlink(missing_ok=True)
                fraig = ('techmap\nopt -fast\nabc -script "+&get -n; &fraig -y; &put"\n'
                         'opt_expr\nopt_merge\nopt_clean' if not has_undef else "")
                script = (proof_template
                          .replace("@BMC@", "")
                          .replace("@EXPOSE@", "")
                          .replace("@SEQ_PREP@", "")
                          .replace("@FRAIG@", fraig)
                          .replace("@SAT_MODE@", "")
                          .replace("@INIT_MODE@", "")
                          .replace("@MAXSTEPS@", "")
                          .replace("proof.txt", proof.name))
                try:
                    run_yosys(script, work, name="formal", timeout=remaining, yosys_bin=self.yosys_bin)
                    result = proof.read_text(encoding="utf-8", errors="replace")
                    if "SUCCESS!" in result:
                        return True, f"Yosys SAT proved {', '.join(ports)} (default parameters)."
                except RuntimeError as error:
                    result = proof.read_text(encoding="utf-8", errors="replace") if proof.exists() else ""
                    if "FAIL!" in result:
                        witness = _format_sat_witness(work, result, yosys_bin=self.yosys_bin, is_comb=True)
                        return False, f"Output mismatch in combinational SAT proof{witness}; see {proof}"
                    raise error
                return False, f"Unproven combinational equivalence; see {proof}"

            # Sequential design:
            # 1) 4-step clk2fflogic BMC catches async/sync reset and clock-edge polarity bugs.
            # 2) async2sync + k-induction proves unbounded sequential equivalence without
            #    spurious unreachable clk2fflogic latch states.
            bmc_block = (
                "read_rtlil pair.il\n"
                "miter -equiv -flatten reference candidate comparison_bmc\n"
                "hierarchy -top comparison_bmc\n"
                "clk2fflogic\nopt_expr -keepdc\nopt_merge\nopt_clean\n"
                "sat -verify -seq 4 -set-def-inputs -set-init-undef -prove trigger 0 -show-ports comparison_bmc\n"
                "design -reset"
            )
            full_inv, obs_only, state_map = _build_invariant_commands(work)
            attempts = []
            if full_inv and full_inv != obs_only:
                attempts.append(("formal_state", full_inv))
            attempts.append(("formal", obs_only))

            for idx, (name, expose) in enumerate(attempts):
                proof = work / (name + "_proof.txt")
                proof.unlink(missing_ok=True)
                max_steps = 18
                script = (proof_template
                          .replace("@BMC@", bmc_block if idx == 0 else "")
                          .replace("@EXPOSE@", expose)
                          .replace("@SEQ_PREP@", "async2sync")
                          .replace("@FRAIG@", "")
                          .replace("@SAT_MODE@", "-tempinduct")
                          .replace("@INIT_MODE@", "-set-init-undef")
                          .replace("@MAXSTEPS@", f"-maxsteps {max_steps}")
                          .replace("proof.txt", proof.name))
                remaining = deadline - monotonic()
                if remaining <= 0:
                    return False, f"Formal verification exceeded {self.timeout}s; see {work}"
                budget = min(remaining * 0.75, 35.0) if (idx == 0 and len(attempts) > 1) else min(remaining, 35.0)
                try:
                    run_yosys(script, work, name=name, timeout=budget, yosys_bin=self.yosys_bin)
                    result = proof.read_text(encoding="utf-8", errors="replace")
                    if "Induction step proven: SUCCESS!" in result:
                        return True, f"Yosys SAT induction proved {', '.join(ports)} (default parameters)."
                except RuntimeError as error:
                    log_txt = (work / f"{name}.log").read_text(encoding="utf-8", errors="replace") if (work / f"{name}.log").exists() else ""
                    if "comparison_bmc" in log_txt and "FAIL!" in log_txt and not proof.exists():
                        witness = _format_sat_witness(work, log_txt, state_map=state_map)
                        return False, f"Sequential BMC mismatch (reset/clock/initial cycle){witness}; see {work / f'{name}.log'}"
                    if idx == len(attempts) - 1:
                        result = proof.read_text(encoding="utf-8", errors="replace") if proof.exists() else ""
                        if "Reached maximum number of time steps" in result:
                            return False, f"Induction did not converge within {max_steps} steps; see {proof}"
                        if "base case" in result.lower() and "fail!" in result.lower():
                            witness = _format_sat_witness(work, result, state_map=state_map)
                            return False, f"Output mismatch in the SAT base case{witness}; see {proof}"
                        raise error
            return False, f"Unproven equivalence; see {proof}"
        except (ValueError, RuntimeError, OSError) as error:
            return False, str(error)
