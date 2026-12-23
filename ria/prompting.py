"""Versions: resolve a version name, load its manifest, build the system prompt for a lead.

versions/aliases.yaml maps names like `baseline` and `final` to a version folder.
versions/<vid>/manifest.yaml:
  prompt: prompt.md                 # the prompt text (for v1: starter_prompt.md, byte-identical)
  knowledge: [data/price_guide.md]  # files appended under "Package information"; version-local or repo-relative
  opening_cue: "..."                # text sent to the model when the call connects, so Ria speaks first
  thinking_budget: null             # optional int, Live thinking budget
  voice: null                       # optional prebuilt voice name
  temperature: null                 # optional
"""
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .config import ROOT, VERSIONS_DIR

DEFAULT_OPENING_CUE = "[The call has connected. The customer has picked up the phone.]"


@dataclass
class Version:
    vid: str
    dir: Path
    prompt: str
    knowledge_files: list[Path]
    opening_cue: str = DEFAULT_OPENING_CUE
    thinking_budget: int | None = None
    voice: str | None = None
    temperature: float | None = None
    extra: dict = field(default_factory=dict)

    @property
    def prompt_sha256(self) -> str:
        return hashlib.sha256(self.prompt.encode()).hexdigest()


def resolve(name: str) -> Version:
    aliases = yaml.safe_load((VERSIONS_DIR / "aliases.yaml").read_text()) or {}
    vid = aliases.get(name, name)
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", vid) or not (VERSIONS_DIR / vid / "manifest.yaml").exists():
        raise SystemExit(f"unknown version {name!r} (resolved to {vid!r})")
    vdir = VERSIONS_DIR / vid
    m = yaml.safe_load((vdir / "manifest.yaml").read_text()) or {}
    knowledge = []
    for k in m.get("knowledge") or []:
        p = vdir / k if (vdir / k).exists() else ROOT / k
        if not p.exists():
            raise SystemExit(f"version {vid}: knowledge file {k!r} not found")
        knowledge.append(p)
    v = Version(
        vid=vid, dir=vdir, prompt=(vdir / m.get("prompt", "prompt.md")).read_text(),
        knowledge_files=knowledge,
        opening_cue=m.get("opening_cue") or DEFAULT_OPENING_CUE,
        thinking_budget=m.get("thinking_budget"), voice=m.get("voice"), temperature=m.get("temperature"),
        extra={k: v for k, v in m.items() if k not in {"prompt", "knowledge", "opening_cue", "thinking_budget", "voice", "temperature"}},
    )
    if m.get("must_equal"):  # baseline guard: prompt must be byte-identical to the starter prompt
        if v.prompt != (ROOT / m["must_equal"]).read_text():
            raise SystemExit(f"version {vid}: prompt.md differs from {m['must_equal']}")
    return v


_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def render_lead(lead: dict) -> str:
    """Lead is caller-supplied data: flatten, strip control chars, cap sizes."""
    lines = []
    for k, val in list(lead.items())[:40]:
        if isinstance(val, (dict, list)):
            val = yaml.safe_dump(val, allow_unicode=True, default_flow_style=True).strip()
        k, val = _CTRL.sub(" ", str(k))[:80], _CTRL.sub(" ", str(val))[:2000]
        lines.append(f"- {k}: {val}")
    return "\n".join(lines)


def system_prompt(v: Version, lead: dict) -> str:
    parts = [v.prompt.strip(), "## Customer details\n" + render_lead(lead)]
    if v.knowledge_files:
        parts.append("## Package information\n\n" + "\n\n".join(p.read_text().strip() for p in v.knowledge_files))
    return "\n\n".join(parts) + "\n"
