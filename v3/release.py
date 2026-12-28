"""Run python -m v3.release OUTSIDE_EMPTY_DIRECTORY on the local release branch."""

import sys, subprocess, zipfile, shutil, tempfile, hashlib
from pathlib import Path
from .verify import digest, run, kernels, proof, ROOT
from v2.host import raw, read, write, check


def preflight():
    check(
        run(["git", "branch", "--show-current"]).strip() == b"feat/v3-overnight-engine"
    )
    run(
        [
            "git",
            "diff",
            "--exit-code",
            "468f69d",
            "--",
            "docs",
            "frontend",
            "03b",
            "NOL_TASK",
            "src/grader",
        ]
    )
    check(
        digest((ROOT / "src/grader/grader_worker.mjs").read_bytes())
        == "16bfda027a3ddbf27634c1bc19e044d8105df149a62517d4d360f9c9c5b21208"
    )

    def receipts(x):
        if isinstance(x, dict):
            if "languages" in x:
                langs = x["languages"]
                check(
                    set(langs) == {"python", "js", "rust", "cpp"}
                    and x["gate"]["verified"] == 4
                    and x["gate"]["status"] == "PASS"
                )
                check(
                    {item["output_sha256"] for item in langs.values()}
                    == {x["gate"]["output_sha256"]}
                )
                return 1
            return sum(map(receipts, x.values()))
        return 0

    counts = {}
    for i in range(1, 20):
        row = read(proof / f"p{i}.json")
        counts[str(i)] = receipts(row)
        check(counts[str(i)] > 0 and row["status"] == "PASS")
    rec, rows = kernels([dict(op="lock", manifest=counts)])
    return dict(rec, receipt_counts=counts)


def build(out):
    check(not out.is_relative_to(ROOT))
    check(not run(["git", "status", "--porcelain"]))
    preflight()
    out.mkdir(parents=True, exist_ok=False)
    bundle = out / "v3.0-alpha.bundle"
    source = out / "v3.0-alpha-source.zip"
    run(["git", "bundle", "create", bundle, "refs/heads/feat/v3-overnight-engine"])
    run(["git", "bundle", "verify", bundle])
    run(["git", "archive", "--format=zip", "-o", source, "HEAD"])
    with zipfile.ZipFile(source) as z:
        check(z.testzip() is None)
        with tempfile.TemporaryDirectory() as d:
            z.extractall(d)
            command = [
                sys.executable,
                "nol_v2.py",
                "diff",
                "verification/v3/p4.json",
                "verification/v3/p4.json",
            ]
            check(
                subprocess.check_output(command, cwd=d)
                == raw(dict(byte=-1, first=None, nodes=[]))
            )
    for name in [
        "bench.csv",
        "bench.json",
        "invalid-input.json",
        "feedback.md",
        "p17.json",
        "p18.json",
        "p20.json",
    ]:
        shutil.copyfile(proof / name, out / name)
    shutil.copyfile(ROOT / "PROGRESS_V3_ENGINE.md", out / "PROGRESS_V3_ENGINE.md")
    (out / "SHA256SUMS.txt").write_text(
        "".join(
            digest(p.read_bytes()) + "  " + p.name + "\n" for p in sorted(out.iterdir())
        ),
        encoding="ascii",
        newline="\n",
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
