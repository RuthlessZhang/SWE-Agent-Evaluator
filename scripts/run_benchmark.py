from __future__ import annotations

import sys

from swe_eval.cli import main


if __name__ == "__main__":
    main(["run-benchmark", *sys.argv[1:]])
