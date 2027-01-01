"""Prepare pinned CodeLLDB and attest the operator-provided setup-node runtime."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import sys
import urllib.parse
import urllib.request
import zipfile

BASE = "https://github.com/vadimcn/codelldb/releases/download/v1.12.3/"
PINS = {
    "darwin-arm64": (45390048, "2f114a990e1b368dd1dbd33c80c0e719767af2d228391ec0df0571c957f9ac91"),
    "darwin-x64": (47735596, "e25cc716b94c62c07fec268ff2785d2b797245b160502baef8b9c970a0c4d8e8"),
    "linux-arm64": (54544514, "0887f67d440554617894266f80706b700907c36b95e6e49d23b95a0e05318101"),
    "linux-x64": (55571094, "1cd7f386598022b51a5b93b9ffa23e812b23f519cfe1833384ec4bef4bfd1be1"),
    "win32-x64": (50943475, "a916e509308dac817732f63ca604a8b93ed29cd16f38a2fa9f0b64ed58e8f51a"),
}
NODE = "v24.23.0"
HOSTS = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}


class Hold(ValueError):
    pass


def require(ok, reason):
    if not ok:
        raise Hold(reason)


def host():
    machine = platform.machine().lower()
    arch = {"amd64": "x64", "x86_64": "x64", "aarch64": "arm64"}.get(machine, machine)
    key = f"{sys.platform}-{arch}"
    require(key in PINS, "unsupported host")
    return key


class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urllib.parse.urlsplit(newurl)
        require(url.scheme == "https" and url.netloc in HOSTS, "unsafe redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def verified(key, archive):
    size, digest = PINS[key]
    name = f"codelldb-{key}.vsix"
    if archive is not None:
        require(archive.name == name and archive.is_file(), "wrong asset")
        source = archive.open("rb")
    else:
        source = urllib.request.build_opener(Redirect()).open(BASE + name, timeout=60)
    with source:
        data = source.read(size + 1)
    require(len(data) == size and hashlib.sha256(data).hexdigest() == digest,
            "archive mismatch")
    return io.BytesIO(data)


def extract(source, root):
    require(not root.is_symlink(), "destination link")
    root.mkdir(parents=True, exist_ok=True)
    require(not any(root.iterdir()), "destination occupied")
    with zipfile.ZipFile(source) as z:
        entries = z.infolist()
        require(len(entries) <= 10000 and sum(i.file_size for i in entries) <= 512 << 20,
                "archive limits")
        paths, links, files = {}, {}, []
        for info in entries:
            name = info.orig_filename
            parts = name.removesuffix("/").split("/")
            require(name == info.filename and not any(c in name for c in "\\:\0")
                    and all(p and not p.endswith((" ", ".")) for p in parts), "unsafe path")
            mode = info.external_attr >> 16
            kind = stat.S_IFMT(mode)
            path = root.joinpath(*parts)
            if os.name == "nt":
                reserved = getattr(os.path, "isreserved", lambda p: Path(p).is_reserved())
                require(not any(map(reserved, parts)), "reserved path")
            # Reserve implicit directories too, including their original spelling.
            for n in range(1, len(parts) + 1):
                spelling = "/".join(parts[:n])
                key = spelling.casefold()
                old = paths.get(key)
                require(old is None or (old[0] == spelling and old[1]), "ancestor conflict")
                if n == len(parts):
                    require(old is None or (info.is_dir() and not old[2]), "duplicate")
                    paths[key] = (spelling, info.is_dir(), True)
                elif old is None:
                    paths[key] = (spelling, True, False)
            if kind == stat.S_IFLNK:
                require(os.name == "posix" and not info.is_dir() and info.file_size <= 4096,
                        "unsupported link")
                target = z.read(info).decode()
                require(target and not target.startswith("/") and
                        not any(c in target for c in "\\:\0"), "unsafe link")
                links[path] = target
            else:
                require(kind in (0, stat.S_IFDIR if info.is_dir() else stat.S_IFREG)
                        and not info.external_attr & 0x400, "unsupported type")
                files.append((path, info, mode))
        for path, info, mode in files:
            if info.is_dir():
                path.mkdir(parents=True, exist_ok=True)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, path.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            if mode & 0o111:
                path.chmod(0o755)
        # Check each component against already installed links. Recheck the
        # complete graph after forward references become available.
        base = root.resolve()
        def check(path, target):
            cursor = path.parent.resolve()
            for part in target.split("/"):
                cursor = (cursor / part).resolve()
                require(cursor.is_relative_to(base), "link escape")

        created = []
        try:
            for path, target in links.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                check(path, target)
                path.symlink_to(target)
                created.append(path)
            for path, target in links.items():
                check(path, target)
                path.resolve(strict=True)
        except Exception:
            for path in reversed(created):
                path.unlink()
            raise


def sha(path):
    require(path.is_file() and os.access(path, os.X_OK), "missing executable")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def node_runtime():
    def query(*args):
        return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL,
                                       timeout=15).rstrip("\r\n")
    node = Path(query("node", "-p", "process.execPath")).resolve(strict=True)
    require(query(str(node), "--version") == NODE, "wrong Node version")
    return node, sha(node)


def prepare(dest, archive, github_env):
    key = host()
    node, node_hash = node_runtime()
    extract(verified(key, archive), dest)
    adapter = dest / "extension/adapter" / ("codelldb.exe" if os.name == "nt" else "codelldb")
    require(not adapter.is_symlink(), "adapter link")
    adapter = adapter.resolve(strict=True)
    env = {
        "NOL_DAP_NODE_EXE": str(node),
        "NOL_DAP_NODE_SHA256": node_hash,
        "NOL_DAP_EXTERNAL_TRANSPORT": "codelldb-reverse",
        "NOL_DAP_EXTERNAL_ADAPTER": str(adapter),
        "NOL_DAP_EXTERNAL_ADAPTER_SHA256": sha(adapter),
    }
    if github_env:
        require(all(len(v.splitlines()) == 1 and v == v.splitlines()[0] for v in env.values()),
                "invalid environment value")
        with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as out:
            out.write("".join(f"{k}={v}\n" for k, v in env.items()))
    return {"asset": f"codelldb-{key}.vsix", "sha256": PINS[key][1], "node": NODE,
            "node_sha256": node_hash, "adapter_sha256": env["NOL_DAP_EXTERNAL_ADAPTER_SHA256"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, required=True)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--github-env", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(prepare(**vars(args))))
    except Exception as error:
        # Network exceptions can contain signed release URLs.
        reason = str(error) if isinstance(error, Hold) else type(error).__name__
        print("HOLD", reason, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
