"""Acquire verified public FlyWire v783 annotations (pinned v2.1.0) and Zenodo 10676866 data."""

from __future__ import annotations

import json
from pathlib import Path

from flywire_agent.datasets.acquire import acquire_v783_core


def main(dest_dir: Path = Path("data/flywire_v783"), include_connectivity: bool = True) -> None:
    manifest = acquire_v783_core(dest_dir, include_connectivity=include_connectivity)
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
