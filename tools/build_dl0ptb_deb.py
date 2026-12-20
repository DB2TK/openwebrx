#!/usr/bin/env python3
"""Build the exact DL0PTB Update 2 release from a validated upstream DEB and Git checkout.
No installation, no network, no live server access. Linux only.
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
M = json.loads((ROOT / "tools/dl0ptb/release-1.2.134+dl0ptb.2.json").read_text())
PAYLOAD = Path("usr/lib/python3/dist-packages")

def digest(path, algorithm="sha256"):
    h = hashlib.new(algorithm)
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def command(*args, **kwargs):
    return subprocess.run([str(x) for x in args], check=True, **kwargs)


def check_path(tree, rel):
    path = tree / rel
    # Refuse symlink components, including dangling links.
    for p in (path, *path.parents):
        if p == tree:
            break
        require(not p.is_symlink(), f"Symlink im Zielpfad: {p}")
    return path


def verify_files(tree, stage):
    for rel, hashes in M["files"].items():
        p = check_path(tree, rel)
        expected = hashes[stage]
        if expected is None:
            require(not p.exists(), f"Datei müsste neu sein: {rel}")
        else:
            require(p.is_file() and digest(p) == expected, f"Referenzabweichung ({stage}): {rel}")
    for rel, expected in M["unchanged_security_reference"].items():
        p = check_path(tree, rel)
        require(p.is_file() and digest(p) == expected, f"Upstream-Referenzabweichung: {rel}")


def build(deb, output):
    deb, output = deb.resolve(), output.resolve()
    require(deb.is_file() and digest(deb) == M["upstream"]["sha256"],
            "Nicht das abgeglichene Original-DEB (SHA256 stimmt nicht)")
    require(not output.exists() and output.parent.is_dir(), "Zieldatei existiert oder Zielordner fehlt")
    with tempfile.TemporaryDirectory(prefix="dl0ptb-build-", dir=output.parent) as tmp:
        env = {**os.environ, "TMPDIR": tmp}
        def field(name):
            return subprocess.check_output(["dpkg-deb", "-f", str(deb), name], text=True, env=env).strip()
        require([field(x) for x in ("Package","Version","Architecture")] ==
                [M["upstream"][x] for x in ("package","version","architecture")], "DEB-Metadaten weichen ab")
        tree = Path(tmp)/"pkg"
        command("dpkg-deb", "-R", deb, tree, env=env)
        verify_files(tree/PAYLOAD, "before")
        verify_files(ROOT, "after")
        # Validate all unchanged packaged program files against the checkout.
        for folder in ("owrx", "htdocs"):
            for p in (tree/PAYLOAD/folder).rglob("*"):
                if not p.is_file() or p.is_symlink():
                    continue
                rel = p.relative_to(tree/PAYLOAD).as_posix()
                q = check_path(ROOT, rel)
                if rel not in M["files"]:
                    require(q.is_file() and digest(p) == digest(q),
                            f"Untracked release change: {rel}")
            for q in (ROOT/folder).rglob("*"):
                if not q.is_file() or "__pycache__" in q.parts or q.suffix == ".pyc":
                    continue
                rel = q.relative_to(ROOT).as_posix()
                require((tree/PAYLOAD/rel).is_file() or rel in M["files"],
                        f"Additional source outside release manifest: {rel}")
        for rel in M["files"]:
            p = check_path(tree/PAYLOAD, rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(check_path(ROOT, rel), p)
        verify_files(tree/PAYLOAD, "after")
        control = tree/"DEBIAN/control"
        s = control.read_text()
        s = re.sub(r"^Version: .*?$", "Version: "+M["target_version"], s, flags=re.M)
        size = (sum(p.stat().st_size for p in tree.rglob("*")
                    if p.is_file() and "DEBIAN" not in p.relative_to(tree).parts)+1023)//1024
        s = re.sub(r"^Installed-Size: .*?$", f"Installed-Size: {size}", s, flags=re.M)
        s += " DL0PTB local integration build: Smart Receiver V5.5 Alpha 1, SDRplay Remote V3, APRS position overlay correction. Not an official upstream package.\n"
        control.write_text(s)
        conf = set(x.strip().lstrip("/") for x in (tree/"DEBIAN/conffiles").read_text().splitlines() if x.strip())
        lines = []
        for p in sorted(tree.rglob("*")):
            rel = p.relative_to(tree).as_posix()
            if p.is_file() and not p.is_symlink() and not rel.startswith("DEBIAN/") and rel not in conf:
                lines.append(f"{digest(p, 'md5')}  {rel}")
        (tree/"DEBIAN/md5sums").write_text("\n".join(lines)+"\n")
        for p in (tree/PAYLOAD/"owrx").rglob("*.py"):
            compile(p.read_bytes(), str(p), "exec")
        local = Path(tmp)/"local.deb"
        command("dpkg-deb", "--build", "--root-owner-group", tree, local,
                env={**os.environ, "TMPDIR": tmp})
        # Verify output before exposing it, against the same source manifest.
        extracted = Path(tmp)/"verify"
        command("dpkg-deb", "-x", local, extracted, env=env)
        verify_files(extracted/PAYLOAD, "after")
        require(not output.exists(), "Zieldatei ist inzwischen vorhanden")
        # Hard-link is non-overwriting and both paths are on the same filesystem.
        os.link(local, output)
    print(f"BUILD OK: {output}\nSHA256: {digest(output)}")



if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original_deb", type=Path)
    parser.add_argument("output_deb", type=Path)
    args = parser.parse_args()
    try:
        if os.name != "posix":
            raise RuntimeError("Run the Debian builder on Linux")
        build(args.original_deb, args.output_deb)
    except (RuntimeError, OSError, subprocess.CalledProcessError) as e:
        sys.exit(f"STOP: {e}")
