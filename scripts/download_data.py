"""Download, clean and store market data. See ``--help``.

Thin wrapper so the pipeline can be run without installing the console script.
"""

import sys

from powertrade.data.pipeline import main

if __name__ == "__main__":
    sys.exit(main())
