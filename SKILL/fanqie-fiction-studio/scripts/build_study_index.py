#!/usr/bin/env python3
"""Adapt a pinned external Oh Story indexer to Chinese Markdown chapter headings.

No source rewriting, fetching, semantic analysis, or reading-progress updates.
The external MIT-licensed source remains in its existing local checkout.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys

PINNED = {
    "build_chapter_index.py": "4b33096e669443f81dc7332a445d67f9d396ba1f5f9bdf0e61aa864a2a8f3f2b",
    "inspect_existing_assets.py": "43e8a322f7f3b98d75804460e53bf243c33d21417ce9de8e611a566dcbe22b0c",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tool-root", type=Path, required=True,
                        help="Existing story-long-analyze skill directory; no install")
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rebuild", action="store_true",
                        help="Explicitly rebuild after inspecting source/mapping changes")
    args = parser.parse_args()
    scripts = args.tool_root.resolve() / "scripts"
    for name, expected in PINNED.items():
        path = scripts / name
        # Git can check out the same source with Windows or Unix line endings.
        source = path.read_bytes().replace(b"\r\n", b"\n") if path.is_file() else b""
        if hashlib.sha256(source).hexdigest() != expected:
            print(json.dumps({"ok": False, "error": "external_tool_version_unverified",
                              "path": str(path)}, ensure_ascii=False))
            return 2
    if args.source.resolve() == args.output.resolve():
        print(json.dumps({"ok": False, "error": "output_must_not_be_source"}))
        return 2
    # Direct file loading and -B semantics: never mutate the external checkout.
    sys.dont_write_bytecode = True
    for filename, module_name in (("inspect_existing_assets.py", "inspect_existing_assets"),
                                  ("build_chapter_index.py", "study_upstream_index")):
        spec = importlib.util.spec_from_file_location(module_name, scripts / filename)
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
    upstream = sys.modules["study_upstream_index"]
    upstream.CHAPTER_RE = re.compile(
        rf"^\s*(?:#{{1,6}}\s+)?第(?P<number>[{upstream.NUMBER}]+)章(?P<title>.*)$")
    upstream.PARSER_VERSION = "3-project-markdown-v1"
    # The upstream locator is virtual (原文/<name>:Lx-Ly); document its actual
    # source path in the study report. Line bounds still refer to unchanged source.
    original_parse_args = upstream.parse_args
    upstream.parse_args = lambda: argparse.Namespace(
        source=args.source, output=args.output, locator_path=None,
        rebuild=args.rebuild, fold_prologue=False)
    try:
        return upstream.main()
    finally:
        upstream.parse_args = original_parse_args


if __name__ == "__main__":
    raise SystemExit(main())
