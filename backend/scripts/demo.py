"""Run the whole pipeline from the command line, without starting the API.

    python scripts/demo.py                                   # bundled sample
    python scripts/demo.py --repo ../path/to/repo --previous a.bpmn --updated b.bpmn
    python scripts/demo.py --out reports/result.json         # also save the full JSON
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.indexing.indexer import build_index  # noqa: E402
from app.services.analysis import run_analysis  # noqa: E402

SAMPLES = BACKEND / "samples"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=SAMPLES / "repos" / "ecommerce-management-system", type=Path)
    ap.add_argument("--previous", default=SAMPLES / "bpmn" / "order_process_v1.bpmn", type=Path)
    ap.add_argument("--updated", default=SAMPLES / "bpmn" / "order_process_v2.bpmn", type=Path)
    ap.add_argument("--embedding", default=None, help="auto | sbert | tfidf")
    ap.add_argument("--min-relevance", type=int, default=None)
    ap.add_argument("--out", type=Path, default=None, help="write the full analysis JSON here")
    args = ap.parse_args()

    index = build_index("cli", args.repo.name, args.repo.resolve(), embedding_backend=args.embedding)
    m = index.meta
    print(f"Indexed {m['name']}: {m['file_count']} files, {m['chunk_count']} chunks "
          f"({', '.join(m['languages'])}) with {m['embedder']}\n")

    result = run_analysis(index, args.previous.read_bytes(), args.updated.read_bytes(),
                          previous_name=args.previous.name, updated_name=args.updated.name,
                          min_relevance=args.min_relevance)

    s = result["summary"]
    print(f"BPMN changes: {s['total_changes']} ({s['added']} added, {s['modified']} modified, "
          f"{s['deleted']} deleted) + {s['structural_changes']} structural\n")
    for c in result["bpmn_changes"]:
        if not c["structural_only"]:
            print(f"  [{c['status']:8}] {c['type']:<16} {c['title']}")

    print(f"\nPotentially affected source code ({s['affected_files']} files):\n")
    print(f"  {'Score':>5}  {'File':<42} Top match")
    for f in result["affected_files"]:
        print(f"  {f['score']:>4}%  {f['path']:<42} {f['top_match']['qualified_name']}")

    print("\nRetrieval explanations (best match per file):\n")
    for f in result["affected_files"][:5]:
        best = result["matches"][f["id"]][0]
        print(f"- {f['name']}  [{best['relevance']}%]")
        print(f"  why : {best['explanation']}")
        print(f"  todo: {best['recommended_action']}\n")

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Full result written to {args.out}")


if __name__ == "__main__":
    main()
