"""Install CI's pinned legacy Kai artifacts while the package registry is unavailable."""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = ROOT / "packages/engine/src/dotrix_engine/runtimes/fx_host"
# GitHub Actions artifacts from the original Kai publish runs. The archive digest
# authenticates all members, including licenses. npm also checks its lockfile.
SDK = (15160244338, "ba61aef4fdbd5f2ae1b0f1c2c9bd5b1520d0dc28b91ba022367a9f6a2f0c1859")
CLI = (15964393594, "ad1cf25ccf5e1d53479562906d3e52c35af53604282f2e4d9ce1e6bca4a80c07")


def fetch(artifact: tuple[int, str], destination: Path) -> None:
    artifact_id, expected = artifact
    with destination.open("xb") as output:
        subprocess.run(
            ["gh", "api", f"repos/adeyemiadekunle/kai-runtime/actions/artifacts/{artifact_id}/zip"],
            stdout=output,
            check=True,
            timeout=120,
        )
    digest = hashlib.sha256()
    with destination.open("rb") as archive:
        for chunk in iter(lambda: archive.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError(f"Kai Actions artifact {artifact_id} did not match its pinned SHA-256")


def copy_member(archive: zipfile.ZipFile, name: str, destination: Path) -> None:
    with archive.open(name) as source, destination.open("xb") as output:
        shutil.copyfileobj(source, output)


def install_sdk(archive: zipfile.ZipFile, scratch: Path) -> None:
    # The embedded SDK only runs in the Linux x64 Python and Playwright jobs.
    native = "native/kunemi-group-kai-linux-x64-gnu-0.0.18-kai.2.tgz"
    packages = ("kunemi-group-kai-0.0.18-kai.2.tgz", native)
    cache = ["--cache", str(scratch / "npm-cache")]
    env = {key: value for key, value in os.environ.items() if key not in {"GH_TOKEN", "GITHUB_TOKEN"}}
    # .npmrc interpolates this value even in offline mode.
    env["NODE_AUTH_TOKEN"] = "offline"
    for name in packages:
        package = scratch / Path(name).name
        copy_member(archive, name, package)
        subprocess.run(
            ["npm", "cache", "add", "--offline", "--ignore-scripts", *cache, str(package)],
            cwd=scratch,
            env=env,
            check=True,
        )
    subprocess.run(
        ["npm", "ci", "--offline", "--ignore-scripts", *cache],
        cwd=HOST,
        env=env,
        check=True,
    )
    if not (HOST / "node_modules/@libfx/libfx-linux-x64-gnu/package.json").is_file():
        raise RuntimeError("The pinned Linux x64 libfx addon did not install")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("sdk")
    cli = subcommands.add_parser("cli")
    cli.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if os.environ.get("GITHUB_ACTIONS") == "true" and not os.environ.get("GH_TOKEN"):
        raise SystemExit("Configure KAI_ARTIFACTS_TOKEN with Actions read access to adeyemiadekunle/kai-runtime")
    with tempfile.TemporaryDirectory(prefix="kunl-kai-ci-") as directory:
        scratch = Path(directory)
        path = scratch / "publish.zip"
        if args.command == "sdk" and (platform.system(), platform.machine()) != ("Linux", "x86_64"):
            raise SystemExit("The CI SDK installer requires Linux x64")
        fetch(SDK if args.command == "sdk" else CLI, path)
        with zipfile.ZipFile(path) as archive:
            if args.command == "sdk":
                install_sdk(archive, scratch)
            else:
                system = {"Linux": "linux", "Darwin": "darwin"}[platform.system()]
                machine = {"x86_64": "x64", "aarch64": "arm64", "arm64": "arm64"}[platform.machine()]
                copy_member(archive, f"cli/kunemi-group-kai-cli-{system}-{machine}-0.0.19-kai.1.tgz", args.out)


if __name__ == "__main__":
    main()
