"""Compare two document sizes without claiming an agent billing measurement."""
import json
import os
import subprocess
from pathlib import Path

import catalog


ENCODER = """
import json, sys, tiktoken
codec = tiktoken.get_encoding("o200k_base")
docs = json.loads(sys.stdin.buffer.read())
print(json.dumps([len(codec.encode_ordinary(doc)) for doc in docs]))
"""


def count(docs):
    """Use an optional, isolated tokenizer. No documents go to a model."""
    python = os.environ.get("CITYCUE_TOKEN_PYTHON")
    if not python:
        return None
    try:
        cp = subprocess.run([python, "-I", "-c", ENCODER], timeout=25, check=True,
                            input=json.dumps(docs, ensure_ascii=False).encode(),
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        values = json.loads(cp.stdout)
        if isinstance(values, list) and len(values) == len(docs) and all(
                type(n) is int and 0 < n <= len(doc.encode()) for n, doc in zip(values, docs)):
            return values
    except (ValueError, OSError, subprocess.SubprocessError):
        pass
    return None


def compare(folder, base, catalog_text):
    """Only measure the committed brief matching the actual input catalogue."""
    try:
        folder = Path(folder)
        saved = (folder / "queue.json").read_text("utf8").strip()
        if catalog.parse(saved.encode()).get("base") != base:
            return None
        guide = (folder / "EDITOR.txt").read_text("utf8").strip() + "\n"
    except (OSError, AttributeError, ValueError):
        return None
    docs = [guide + saved, guide + catalog_text]
    tokens = count(docs)
    return dict(brief_bytes=len(docs[0].encode()), full_bytes=len(docs[1].encode()),
                brief_tokens=tokens[0] if tokens else None, full_tokens=tokens[1] if tokens else None,
                encoding="o200k_base" if tokens else None)
