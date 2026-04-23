import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "analysis_config.json"
MANIFEST_PATH = ROOT / "data" / "input_sha256_manifest.json"


def load_config(config_path: Path | None = None) -> dict:
    path = config_path or CONFIG_PATH
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def resolve_config_paths(config: dict, root: Path | None = None) -> dict[str, Path]:
    base = root or ROOT
    resolved = {}
    for key, rel_path in config["paths"].items():
        resolved[key] = (base / rel_path).resolve()
    return resolved


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_input_manifest(root: Path | None = None, manifest_path: Path | None = None) -> list[str]:
    """
    Returns a list of mismatch/error messages. Empty list means manifest is valid.
    """
    base = root or ROOT
    mf = manifest_path or MANIFEST_PATH
    with mf.open("r", encoding="utf-8") as handle:
        manifest = json.load(handle)

    errors: list[str] = []
    for rel_path, expected_hash in manifest.items():
        target = (base / rel_path).resolve()
        if not target.exists():
            errors.append(f"missing file: {rel_path}")
            continue
        actual = sha256_file(target)
        if actual != expected_hash:
            errors.append(f"hash mismatch: {rel_path} expected={expected_hash} actual={actual}")
    return errors
