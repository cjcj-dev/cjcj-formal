#!/usr/bin/env python3
"""Wave 30 suite 4. Read-only replay, independent of the working directory."""
import os
import sys
os.environ.setdefault("TMPDIR", __import__("tempfile").gettempdir())
sys.dont_write_bytecode=True

from core import run
import dispatch
import runtime_models
import stdx_models
import tools_models
import lsp
import parsers

if __name__=='__main__':
    run()

