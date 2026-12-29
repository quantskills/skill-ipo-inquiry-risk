"""Verify the published subset against the exact tested source and six workbench receipts."""
from pathlib import Path
import csv
import hashlib
import json
import math
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PROOF = ROOT / "platform_evidence"
TAG = "v2.0.0"


def check(value, reason):
    if not value:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def main():
    manifest = None
    count = checked = 0
    for run in ("verify", "daily", "signal", "case", "u", "avoid"):
        folder = PROOF / "quantstudio" / run
        rec = json.loads((folder / "receipt.json").read_bytes())
        check(rec["ok"] and rec["execution"]["exitCode"] == 0, run)
        data = (folder / "session-excerpt.jsonl").read_bytes()
        check(sha(data) == rec["stored"]["excerpt_sha256"], run)
        session, binding = map(json.loads, data.splitlines())
        check(
            session["id"] == rec["session"]["sessionId"]
            and binding["data"] == rec["session"]["binding"],
            run,
        )
        check(binding["data"]["treeDigest"] == rec["installed"]["treeDigest"], run)
        check(rec["installed"]["assetId"] == "skill-ipo-inquiry-risk", run)
        manifest = manifest or rec["source_sha256"]
        check(rec["source_sha256"] == manifest, run)
        check(
            rec["output_sha256"]
            == {x["file"]: x["sha256"] for x in rec["web"]["results"] if x["httpStatus"] == 200},
            run,
        )
        examples = ROOT / "examples" / ("sample_out" if run == "verify" else run)
        for file in examples.iterdir():
            check(sha(file.read_bytes()) == rec["output_sha256"][file.name], str(file))
            checked += 1
        count += len(rec["output_sha256"])
    paths = git("ls-tree", "-r", "--name-only", TAG).decode().splitlines()
    check(len(paths) == 31 and set(paths) == set(manifest), TAG)
    for name in paths:
        data = git("show", TAG + ":" + name)
        check(sha(data) == manifest[name], name)
        live = (ROOT / name).read_bytes()
        if name == "SKILL.md":
            check(
                live.split(b"```json qsh-form", 1)[1].split(b"```", 1)[0]
                == data.split(b"```json qsh-form", 1)[1].split(b"```", 1)[0],
                name,
            )
        elif name not in ("README.md", "README.en.md"):
            check(data == live, name)
    with (ROOT / "examples/sample_out/swing_groups.csv").open(encoding="utf-8-sig") as f:
        g = next(
            t
            for t in csv.DictReader(f)
            if t["period"] == "test" and t["group"] == "all" and t["policy"] == "either"
        )
    check(
        int(g["wins20"]) == 53
        and int(g["n20"]) == 137
        and math.isclose(float(g["mean20"]), -0.00261450115, abs_tol=1e-9),
        "cohort",
    )
    check(count == 75 and checked == 16, "coverage")
    print(
        f"Verified {len(paths)} files in {TAG}, 6 sessions, {count} result hashes and {checked} example files."
    )


if __name__ == "__main__":
    main()
