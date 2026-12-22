from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

MODELS = {
    "bge-m3": {
        "repo": "BAAI/bge-m3",
        "files": [
            "pytorch_model.bin", "config.json", "tokenizer.json", "tokenizer_config.json",
            "special_tokens_map.json", "sentencepiece.bpe.model", "modules.json",
            "sentence_bert_config.json", "config_sentence_transformers.json", "1_Pooling/config.json",
        ],
        "weight": ("pytorch_model.bin", 2_000_000_000),
    },
    "bge-reranker-v2-m3": {
        "repo": "BAAI/bge-reranker-v2-m3",
        "files": [
            "model.safetensors", "config.json", "tokenizer.json", "tokenizer_config.json",
            "special_tokens_map.json", "sentencepiece.bpe.model",
        ],
        "weight": ("model.safetensors", 2_000_000_000),
    },
}
NEED_BYTES = 6 * 1024**3


def check(dest: Path) -> bool:
    ok = True
    for name, spec in MODELS.items():
        folder = dest / name
        missing = [f for f in spec["files"] if not (folder / f).is_file()]
        big, min_size = spec["weight"]
        short = (folder / big).is_file() and (folder / big).stat().st_size < min_size
        if missing or short:
            ok = False
            print(f"  X {name}  ({folder})")
            for f in missing:
                print(f"      없음 : {f}")
            if short:
                print(f"      {big} 크기가 작습니다 — 받다가 끊겼습니다. 다시 실행하세요")
        else:
            total = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
            print(f"  OK {name}  ({folder} · {total / 1e9:.2f} GB)")
    return ok


def download(dest: Path) -> None:
    os.environ.pop("HF_HUB_OFFLINE", None)
    os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "60")
    os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "60")
    try:
        from huggingface_hub import snapshot_download
    except ImportError:
        sys.exit("huggingface-hub 가 없습니다 → pip install huggingface-hub")

    dest.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(dest).free
    if free < NEED_BYTES:
        sys.exit(f"디스크 여유가 {free / 1e9:.1f} GB 입니다. 6 GB 이상 비우고 다시 실행하세요.")

    for name, spec in MODELS.items():
        folder = dest / name
        print(f"\n[{name}] {spec['repo']} → {folder}")
        started = time.perf_counter()
        for attempt in range(1, 4):
            try:
                snapshot_download(repo_id=spec["repo"], local_dir=folder,
                                  allow_patterns=spec["files"])
                break
            except Exception as exc:
                print(f"  {attempt}회차 실패: {type(exc).__name__}: {exc}")
                if attempt == 3:
                    sys.exit("  세 번 실패했습니다. 잠시 뒤 같은 명령을 다시 실행하면 이어서 받습니다.")
                time.sleep(10)
        print(f"  {time.perf_counter() - started:.0f}초")


def main() -> int:
    parser = argparse.ArgumentParser(description="임베딩 · 리랭커 모델 받기")
    parser.add_argument("--dest", type=Path, help="models 폴더 경로 (기본: 프로젝트 한 칸 위 models)")
    parser.add_argument("--check", action="store_true", help="받지 않고 확인만")
    args = parser.parse_args()

    project = Path(__file__).resolve().parents[1]
    dest = (args.dest or project.parent / "models").resolve()
    print(f"모델 폴더: {dest}")

    if not args.check:
        download(dest)
    print("\n확인")
    return 0 if check(dest) else 1


if __name__ == "__main__":
    raise SystemExit(main())
