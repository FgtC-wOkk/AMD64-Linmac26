# SPDX-License-Identifier: GPL-3.0-or-later
"""Module entry point: python3 -m amd64_linmac26_py [options]."""
import sys

from .app import main

if __name__ == "__main__":
    sys.exit(main())
