"""Download raw datasets from Hugging Face at the revision pinned in data/MANIFEST.yaml.

  python -m captionguard.data.download lpmc            # -> data/raw/lpmc/{train,test}.parquet
  python -m captionguard.data.download msd conceptcaps song_describer

Gated sets (msd) need a Hugging Face login that accepted the terms: `HF_TOKEN` in the environment.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from huggingface_hub import hf_hub_download
from huggingface_hub.errors import GatedRepoError

from captionguard.config import RAW_DIR, load_manifest


def download(name: str, manifest: dict, raw_dir: Path = RAW_DIR) -> list[Path]:
    entry = manifest["datasets"][name]
    out_dir = raw_dir / name
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for split, remote_path in entry["files"].items():
        cached = hf_hub_download(entry["hf_id"], remote_path, repo_type="dataset", revision=entry["revision"])
        target = out_dir / f"{split}.parquet"
        shutil.copyfile(cached, target)  # a real file, not a symlink into the HF cache, so DVC caches the bytes
        written.append(target)
        print(f"{name}/{split}: {entry['hf_id']}@{entry['revision'][:7]}:{remote_path} -> {target}")
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("names", nargs="+", help="dataset keys from data/MANIFEST.yaml")
    args = parser.parse_args()
    manifest = load_manifest()
    failed = []
    for name in args.names:
        try:
            download(name, manifest)
        except GatedRepoError:
            url = manifest["datasets"][name]["url"]
            print(f"{name}: gated. Open {url} while logged in and accept the terms; a fine-grained token also "
                  "needs 'Read access to contents of all public gated repos you can access'.", file=sys.stderr)
            if (RAW_DIR / name).is_dir() and not any((RAW_DIR / name).iterdir()):
                (RAW_DIR / name).rmdir()
            failed.append(name)
    if failed:
        sys.exit(f"not downloaded: {', '.join(failed)}")


if __name__ == "__main__":
    main()
