"""Immutable per-episode JSON files with atomic publication."""

import os
import tempfile
from pathlib import Path
from zephylo.contracts.telemetry import EpisodeTrace


class TraceStore:
    """Publish immutable episode records atomically."""

    def __init__(self, directory: str | Path) -> "None":
        """Initialize the instance and its local resources."""
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    def append(self, trace: EpisodeTrace) -> "None":
        """Atomically publish a trace without overwriting an existing episode."""
        # Hard-link publication is atomic and never overwrites an existing episode.
        fd, name = tempfile.mkstemp(dir=self.directory, prefix=".episode-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(trace.model_dump_json(indent=2))
                stream.flush()
                os.fsync(stream.fileno())
            os.link(name, self.directory / (trace.episode_id + ".json"))
        finally:
            os.unlink(name)

    def read_all(self) -> list[EpisodeTrace]:
        """Load episode records in deterministic filename order."""
        return [
            EpisodeTrace.model_validate_json(path.read_text())
            for path in sorted(self.directory.glob("*.json"))
        ]
