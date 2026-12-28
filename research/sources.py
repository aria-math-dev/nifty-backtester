"""Fetch the pinned data sources and record what was fetched.

Each source is a public git repository at a fixed commit, so two runs read the same bytes.
`latest=True` takes each repository's newest commit instead; git downloads only what changed.
"""
import datetime
import hashlib
import json
import logging
import subprocess
from pathlib import Path

log = logging.getLogger("research.sources")
SOURCES = Path(__file__).with_name("sources.json")


def git(folder, *args):
    result = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"git {args[0]} failed in {folder}: {result.stderr.strip()[-300:]}")
    return result.stdout.strip()


def digest(paths):
    """One hash over the named files and their contents."""
    total = hashlib.sha256()
    for path in sorted(paths):
        total.update(path.name.encode())
        total.update(path.read_bytes())
    return total.hexdigest()


def fetch(raw, latest=False, sources=SOURCES, only=None):
    """Bring every source up to date under `raw` and return the manifest it wrote."""
    raw = Path(raw)
    raw.mkdir(parents=True, exist_ok=True)
    wanted = json.loads(Path(sources).read_text())
    manifest_path = raw / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    for name, spec in wanted.items():
        if only and name not in only:
            continue
        folder = raw / name
        initialized = (folder / ".git").exists()
        if not initialized:
            folder.mkdir(exist_ok=True)
            git(folder, "init", "-q")
            git(folder, "remote", "add", "origin", spec["url"])
        commit = "HEAD" if latest else spec["commit"]
        have = manifest.get(name, {})
        cached = (initialized and not latest and have.get("commit") == spec["commit"]
                  and have.get("paths") == spec["paths"] and have.get("url") == spec["url"])
        if not cached or git(folder, "rev-parse", "HEAD") != spec["commit"]:
            log.info("fetching %s", name)
            git(folder, "sparse-checkout", "set", "--no-cone", *("/" + p for p in spec["paths"]))
            git(folder, "fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", commit)
            git(folder, "checkout", "-q", "--force", "FETCH_HEAD")
        actual = git(folder, "rev-parse", "HEAD")
        if not latest and actual != spec["commit"]:
            raise RuntimeError(f"{name}: expected pinned commit {spec['commit']}, got {actual}")
        files = [p for path in spec["paths"] for p in _files(folder / path)]
        if not files:
            raise RuntimeError(f"{name}: none of {spec['paths']} exists at {commit}")
        checksum = digest(files)
        if not latest:
            if git(folder, "status", "--porcelain", "--untracked-files=all", "--ignored", "--", *spec["paths"]):
                raise RuntimeError(f"{name}: pinned source files are modified or untracked; use a clean source cache")
            if cached and have.get("sha256") != checksum:
                raise RuntimeError(f"{name}: pinned source checksum mismatch; use a clean source cache")
        manifest[name] = {
            "url": spec["url"], "commit": actual, "paths": spec["paths"],
            "files": len(files),
            "sha256": checksum, "what": spec["what"], "terms": spec["terms"],
            "fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        }
        manifest_path.write_text(json.dumps(manifest, indent=1))
    return manifest


def _files(path):
    if path.is_dir():
        return [p for p in path.rglob("*") if p.is_file()]
    return [path] if path.exists() else []
