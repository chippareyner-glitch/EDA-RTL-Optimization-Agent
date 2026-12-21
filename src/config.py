"""Global Configuration for EDA RTL Optimization Agent System.

Shared between Antigravity and Codex.
"""

from dataclasses import dataclass
import os
from pathlib import Path


# Base Paths
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
if (WORKSPACE_ROOT / ".env").is_file():
    from dotenv import load_dotenv
    load_dotenv(WORKSPACE_ROOT / ".env", override=False)
SRC_DIR = WORKSPACE_ROOT / "src"
BENCHMARKS_DIR = WORKSPACE_ROOT / "benchmarks"
PUBLIC_BENCHMARKS_DIR = BENCHMARKS_DIR / "public"
YOSYS_DIR = WORKSPACE_ROOT / "yosys"
OUTPUT_DIR = WORKSPACE_ROOT / "output"
DOCS_DIR = WORKSPACE_ROOT / "docs"

# Ensure output directory exists
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


@dataclass(frozen=True)
class LLMConfig:
    """DeepSeek LLM Configuration."""

    api_key: str = os.getenv("DEEPSEEK_API_KEY", "")
    base_url: str = os.getenv(
        "DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1"
    )
    model: str = os.getenv("DEEPSEEK_MODEL", "deepseek-flash")
    fallback_models: str = ""
    reasoning_effort: str = ""
    temperature: float = 0.2  # Low temperature for stable Verilog generation
    max_tokens: int = 4096
    timeout_seconds: int = 60


@dataclass(frozen=True)
class YosysConfig:
    """Yosys & ABC Toolchain Configuration."""

    yosys_bin: str = os.getenv("YOSYS_BIN", "yosys")
    timeout_synth: int = 120  # Timeout for synthesis and ABC mapping (seconds)
    timeout_equiv: int = 60  # Timeout for formal equivalence checking (seconds)
    default_synth_script: Path = YOSYS_DIR / "synth.ys"
    default_equiv_script: Path = YOSYS_DIR / "equiv.ys"


@dataclass(frozen=True)
class ScoringWeights:
    """Evaluation score weights as defined in the course assignment.

    S_opt = 0.5 * S_area + 0.3 * S_delay + 0.1 * S_token + 0.1 * S_runtime
    """

    weight_area: float = 0.5
    weight_delay: float = 0.3
    weight_token: float = 0.1
    weight_runtime: float = 0.1


@dataclass(frozen=True)
class OptimizationConfig:
    """Optimization Flow Control."""

    max_iterations: int = 5  # Maximum optimization rounds per case
    max_reflection_retries: int = (
        3  # Max retries if equivalence check fails in a single round
    )
    save_all_intermediate_rtl: bool = (
        True  # Save intermediate Verilog for analysis
    )
    # Default False: emit single flat `<top>` module keeping original parameter header so
    # non-flattening evaluators (e.g. run_demo.sh) read real area/depth instead of 0.0/d=1.
    # Set env WRAP_PARAM_SPECIALIZATION=1 to restore `<top>__mapped` / `generic_design` wrapper
    # if the course grader flattens and sweeps non-default parameter values.
    wrap_param_specialization: bool = os.getenv("WRAP_PARAM_SPECIALIZATION", "0") == "1"


# Instantiate global configurations
llm_config = LLMConfig(
    fallback_models=os.getenv("DEEPSEEK_FALLBACK_MODELS", ""),
    reasoning_effort=os.getenv("DEEPSEEK_REASONING_EFFORT", ""),
    max_tokens=int(os.getenv("DEEPSEEK_MAX_TOKENS", "4096")),
    timeout_seconds=int(os.getenv("DEEPSEEK_TIMEOUT_SECONDS", "60")),
)
yosys_config = YosysConfig()
scoring_weights = ScoringWeights()
opt_config = OptimizationConfig()
