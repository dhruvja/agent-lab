"""Experiment 4: shared types for task repos (see edit_tasks.py for the stressor definitions)."""
from dataclasses import dataclass, field


@dataclass
class Repo:
    name: str
    files: dict  # {path: text}
    public_base: str  # existing public tests; each task adds its own example


@dataclass
class Task:
    id: str
    repo: str
    prompt: str
    stressors: list
    reference: list  # [(path, old, new)] exact replacements applied in order to the original files
    public: str  # extra public test(s) showing the new behavior
    hidden: str
    regression: str
    dup_snippet: str = ""  # dup: the 5+ line block that occurs at least twice (the reference changes one copy)
    near_pair: tuple = ("", "")  # near: (edited snippet, its near-twin that must not change)
    trial: bool = False  # Phase 01 trial tasks; left out of the pilot and the full run
    edited: list = field(default_factory=list)  # filled in by the self-check
