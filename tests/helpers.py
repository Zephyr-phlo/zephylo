from pathlib import Path
from zephylo.narrative.parser import load_narrative

def sample():
    return load_narrative(Path(__file__).resolve().parents[1]/"examples/imaging_study.json")
