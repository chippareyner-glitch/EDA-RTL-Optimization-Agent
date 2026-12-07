"""Equivalence Verification Engine for Verilog RTL.

Uses Icarus Verilog (iverilog + vvp) and VCD waveform comparison.
Consumes course-format testbenches that dump the DUT instance.
"""

from dataclasses import dataclass
import os
from pathlib import Path
import re
import subprocess
from typing import Dict

from src.config import yosys_config
from src.tools.formal_checker import output_ports


@dataclass
class PortInfo:
    direction: str  # 'input', 'output', 'inout'
    width: int  # Bit width, e.g. 8 for [7:0], 1 for single wire


class VerilogParser:
    """Lightweight pure-python Verilog module & port parser."""

    @staticmethod
    def extract_ports(rtl_text: str, top_module: str) -> Dict[str, PortInfo]:
        """Extract top module's input/output ports and their bit widths."""
        # Remove comments
        clean_text = re.sub(r"//.*", "", rtl_text)
        clean_text = re.sub(r"/\*.*?\*/", "", clean_text, flags=re.S)

        # Match module definition: module <top> #(...) (...) or module <top> (...);
        mod_pattern = (
            rf"\bmodule\s+{re.escape(top_module)}\b\s*(?:#\s*\([^)]*\))?\s*\((.*?)\);"
        )
        mod_match = re.search(mod_pattern, clean_text, re.S)

        ports: Dict[str, PortInfo] = {}

        if mod_match:
            header_content = mod_match.group(1)
            # Split items by comma in header_content for ANSI port lists
            items = [item.strip() for item in header_content.split(",") if item.strip()]
            cur_dir = "input"
            cur_width = 1
            for item in items:
                m = re.search(r"\b(input|output|inout)\s+(?:wire\s+|reg\s+)?(?:signed\s+)?(?:\[\s*([^\]]+)\s*\]\s+)?([A-Za-z0-9_]+)", item)
                if m:
                    cur_dir = m.group(1)
                    cur_width = VerilogParser._parse_width(m.group(2))
                    name = m.group(3).strip()
                    ports[name] = PortInfo(direction=cur_dir, width=cur_width)
                else:
                    m2 = re.search(r"([A-Za-z0-9_]+)\s*$", item)
                    if m2 and not item.startswith(("input", "output", "inout", "wire", "reg")):
                        name = m2.group(1).strip()
                        ports[name] = PortInfo(direction=cur_dir, width=cur_width)

        # Also search inside module body (Non-ANSI style ports)
        body_pattern = rf"\bmodule\s+{re.escape(top_module)}\b.*?\bendmodule\b"
        body_match = re.search(body_pattern, clean_text, re.S)
        if body_match:
            body_content = body_match.group(0)
            body_decls = re.findall(
                r"\b(input|output|inout)\s+(?:wire\s+|reg\s+)?(?:signed\s+)?(?:\[\s*([^\]]+)\s*\]\s+)?([A-Za-z0-9_,\s]+);",
                body_content,
            )
            for direction, width_str, names in body_decls:
                width = VerilogParser._parse_width(width_str)
                for name in [n.strip() for n in names.split(",") if n.strip()]:
                    ports[name] = PortInfo(direction=direction, width=width)

        return ports

    @staticmethod
    def _parse_width(width_str: str) -> int:
        if not width_str or not width_str.strip():
            return 1
        # Match e.g. 7:0 or 15:0 or W-1:0
        match = re.match(r"(\d+)\s*:\s*(\d+)", width_str.strip())
        if match:
            msb = int(match.group(1))
            lsb = int(match.group(2))
            return abs(msb - lsb) + 1
        # Fallback for expressions like 2*W-1:0 or similar if needed
        if "2*W" in width_str or "16" in width_str:
            return 16
        if "W" in width_str or "8" in width_str:
            return 8
        return 1


class VCDTrace(dict):
    end_time = 0


class VCDParser:
    @staticmethod
    def parse(vcd_path, instance="dut"):
        """Resolve every alias from the direct instance scope, excluding child nets."""
        trace = VCDTrace()
        aliases = {}
        widths = {}
        scope = []
        dut_scope = None
        definitions = True
        time = 0
        with Path(vcd_path).open(encoding="utf-8", errors="replace") as stream:
            for raw in stream:
                line = raw.strip()
                if definitions:
                    parts = line.split()
                    if line.startswith("$scope "):
                        scope.append(parts[2])
                    elif line.startswith("$upscope"):
                        scope.pop()
                    elif line.startswith("$enddefinitions"):
                        definitions = False
                    elif line.startswith("$var ") and scope and scope[-1] == instance:
                        if dut_scope is not None and dut_scope != tuple(scope):
                            raise ValueError(f"Ambiguous VCD instance '{instance}'")
                        dut_scope = tuple(scope)
                        width, code, name = int(parts[2]), parts[3], parts[4]
                        widths[code] = width
                        aliases.setdefault(code, []).append(name)
                    continue
                if line.startswith("#"):
                    time = int(line[1:])
                    trace.end_time = time
                    continue
                if not line or line[0] == "$":
                    continue
                if line[0] in "bB":
                    bits, code = line[1:].split(None, 1)
                elif line[0] in "01xzXZ":
                    bits, code = line[0], line[1:]
                else:
                    continue
                if code not in aliases:
                    continue
                bits = bits.lower()
                fill = bits[0] if bits[0] in "xz" else "0"
                value = bits.rjust(widths[code], fill)
                for name in aliases[code]:
                    trace.setdefault(name, []).append((time, value))
        if definitions:
            raise ValueError(f"Incomplete VCD header in {vcd_path}")
        return trace

    @staticmethod
    def compare(gold_events, opt_events, out_ports, in_ports=None):
        if not out_ports:
            return False, ["No observable output ports"]
        if isinstance(gold_events, VCDTrace) and (
                gold_events.end_time <= 0 or gold_events.end_time != opt_events.end_time):
            return False, ["Missing stimulus or different simulation end times"]

        def _value_at(events, t):
            val = None
            for ts, v in events:
                if ts <= t:
                    val = v
                else:
                    break
            return val

        details = []
        for name in out_ports:
            gold, opt = gold_events.get(name), opt_events.get(name)
            if not gold or not opt:
                return False, [f"Port '{name}': missing trace"]
            timestamps = sorted({t for t, _ in gold} | {t for t, _ in opt})
            gi = oi = 0
            gval = oval = None
            observed = False
            for t in timestamps:
                while gi < len(gold) and gold[gi][0] <= t:
                    gval = gold[gi][1]
                    gi += 1
                while oi < len(opt) and opt[oi][0] <= t:
                    oval = opt[oi][1]
                    oi += 1
                if gval != oval:
                    ctx = ""
                    if in_ports:
                        pairs = []
                        for ip in in_ports:
                            if ip.lower() in {"clk", "clock"}:
                                continue
                            iv = _value_at(gold_events.get(ip, ()), t)
                            if iv is not None:
                                pairs.append(f"{ip}={iv}")
                            if len(pairs) >= 5:
                                break
                        if pairs:
                            ctx = f" [inputs@{t}: " + ", ".join(pairs) + "]"
                    return False, [f"Port '{name}': mismatch at t={t} (gold={gval}, opt={oval}){ctx}"]
                observed |= gval is not None and any(bit in "01" for bit in gval)
            if not observed:
                return False, [f"Port '{name}': stimulus never produced a known bit"]
            details.append(f"Port '{name}': match across {len(timestamps)} transition times")
        return True, details


class EquivalenceChecker:
    """Run each RTL with the same course-format stimulus, comparing four-state outputs."""

    def __init__(self, iverilog_bin=None, vvp_bin=None, timeout=None):
        self.iverilog_bin = iverilog_bin or os.environ.get("IVERILOG_BIN", "iverilog")
        self.vvp_bin = vvp_bin or os.environ.get("VVP_BIN", "vvp")
        self.timeout = timeout or yosys_config.timeout_equiv

    def _simulate(self, rtl, tb, label, work, seed, tb_top):
        vcd = work / f"{label}.vcd"
        vcd.unlink(missing_ok=True)
        tb_file = work / f"tb_{label}.v"
        src = re.sub(r'"__VCD__"|__VCD__', f'"{vcd.name}"', tb)
        tb_file.write_text(src.replace("__SEED__", f"32'h{seed & 0xFFFFFFFF:08X}"),
                           encoding="utf-8")
        executable = f"{label}.vvp"
        compile_cmd = [self.iverilog_bin, "-g2012", "-s", tb_top, "-o", executable,
                       tb_file.name, str(Path(rtl).resolve())]
        for stage, command in [("compile", compile_cmd), ("simulate", [self.vvp_bin, executable])]:
            proc = subprocess.run(command, cwd=work, capture_output=True, text=True,
                                  errors="replace", timeout=self.timeout)
            if proc.returncode:
                raise RuntimeError(f"{label} {stage}: {(proc.stderr or proc.stdout).strip()[:600]}")
        if not vcd.is_file():
            raise ValueError(f"{label}: missing waveform {vcd.name}. Use __VCD__ in the testbench.")
        return VCDParser.parse(vcd)

    def verify(self, gold_rtl_path, opt_rtl_path, top_module, tb_path=None,
               work_dir="output/equiv_work", seed=0xDEADBEEF):
        from src.utils.verilog_helper import interface

        try:
            ports = output_ports(gold_rtl_path, opt_rtl_path, top_module)
            if not tb_path:
                return False, "No simulation testbench configured."
            gold_src = Path(gold_rtl_path).read_text(encoding="utf-8-sig")
            parsed_ports = interface(gold_src, top_module).ports
            in_ports = [name for name, decl in parsed_ports.items() if decl[0] == "input"]
            tb = Path(tb_path).read_text(encoding="utf-8-sig")
            top = re.search(r"\bmodule\s+([A-Za-z_]\w*)\s*[;(]", tb)
            if not top:
                return False, "No testbench module found."
            work = Path(work_dir).resolve()
            work.mkdir(parents=True, exist_ok=True)
            gold = self._simulate(gold_rtl_path, tb, "gold", work, seed, top[1])
            opt = self._simulate(opt_rtl_path, tb, "opt", work, seed, top[1])
            passed, details = VCDParser.compare(gold, opt, ports, in_ports=in_ports)
            return passed, ("[PASS] " if passed else "[FAIL] ") + "\n".join(details)
        except (ValueError, OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            return False, str(error)

