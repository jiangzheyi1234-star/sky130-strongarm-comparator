"""Prepare a pinned SKY130A model pack and the portable Windows ngspice console."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen


PROJECT = Path(__file__).resolve().parents[1]
LOCK = PROJECT / "toolchain.lock.json"


def file_digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def verified_archive(tools: Path, record: dict, check: bool) -> Path:
    archive = tools / record["archive"]
    if archive.exists():
        require(archive.is_file(), f"Archive must be a file: {archive}")
        if archive.stat().st_size == record["bytes"] and file_digest(archive) == record["sha256"]:
            return archive
        require(not check, f"Archive failed SHA-256/size verification: {archive}")
    require(not check, f"Archive missing: {archive}")
    with TemporaryDirectory(prefix=".fetch-", dir=tools) as temp:
        staging = Path(temp) / archive.name
        print(f"Downloading {archive.name}", flush=True)
        request = Request(record["download"], headers={"User-Agent": "Analog-comparator-lab"})
        with urlopen(request, timeout=90) as response, staging.open("wb") as stream:
            require(response.status == 200, f"Unexpected download response: HTTP {response.status}")
            shutil.copyfileobj(response, stream)
        require(staging.stat().st_size == record["bytes"] and file_digest(staging) == record["sha256"],
                f"Downloaded archive failed SHA-256/size verification: {archive.name}")
        staging.replace(archive)
    return archive


def read_pdk_archive(archive: Path, tools: Path, package: str, *, extract: bool) -> int:
    """Process only regular files under the sole expected directory in a pinned archive."""
    count = 0
    with tarfile.open(archive, "r|gz") as bundle:
        for member in bundle:
            name = PurePosixPath(member.name)
            require(not name.is_absolute() and name.parts and name.parts[0] == package
                    and ".." not in name.parts and "\\" not in member.name and ":" not in member.name,
                    f"Unexpected model archive path: {member.name}")
            if member.isdir():
                continue
            require(member.isfile(), f"Unexpected model archive entry: {member.name}")
            path = tools.joinpath(*name.parts)
            with bundle.extractfile(member) as source:
                if extract:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with path.open("xb") as target:
                        shutil.copyfileobj(source, target)
                else:
                    require(path.is_file() and path.stat().st_size == member.size and
                            file_digest(path) == hashlib.file_digest(source, "sha256").hexdigest(),
                            f"Installed model file differs from the pinned bundle: {name.as_posix()}")
            count += 1
    require(count > 0, "Model archive contains no files")
    return count


def comparator_selector(tools: Path, record: dict) -> bytes:
    model_path = tools / record["directory"] / "libs.tech/ngspice"
    prefixes = tuple(device + "__" for device in record["devices"])
    sections = [
        "* Local corner selector for SKY130A low-voltage comparator devices.\n"
        "* Uses unmodified model/card includes from the pinned source package.\n"
    ]
    for section in record["sections"]:
        mismatch = section == record["mismatch_section"]
        corner = "tt" if mismatch else section
        source = model_path / "corners" / f"{corner}.spice"
        declarations = []
        for line in source.read_text(encoding="utf-8").splitlines():
            if line.startswith(".include "):
                included = (source.parent / line.split('"')[1]).resolve()
                if included.name.startswith(prefixes):
                    require(included.is_file(), f"Model card missing: {included}")
                    declarations.append(f'.include "{included.relative_to(tools).as_posix()}"')
        require(len(declarations) == 2 * len(prefixes), f"Unexpected model include count in {source}")
        all_models = (model_path / "all.spice").relative_to(tools).as_posix()
        sections.append(f"\n.lib {section}\n.param {record['mismatch_parameter']}={int(mismatch)}\n"
                        f".param {record['global_process_parameter']}=0\n" + "\n".join(declarations)
                        + f'\n.include "{all_models}"\n.endl {section}\n')
    # Preserve the line endings of the selector used in the measured Windows flow.
    return "".join(sections).replace("\n", "\r\n").encode("ascii")


def prepare_models(tools: Path, record: dict, check: bool) -> Path:
    archive = verified_archive(tools, record, check)
    package = tools / record["directory"]
    if not package.exists():
        require(not check, f"Model directory missing: {package}")
        with TemporaryDirectory(prefix=".models-", dir=tools) as temp:
            stage = Path(temp)
            read_pdk_archive(archive, stage, package.name, extract=True)
            (stage / package.name).rename(package)
    count = read_pdk_archive(archive, tools, package.name, extract=False)
    require(file_digest(package / record["full_selector"]) == record["full_selector_sha256"],
            "Upstream SKY130A corner selector SHA-256 mismatch")
    selector = tools / record["comparator_selector"]
    content = comparator_selector(tools, record)
    require(hashlib.sha256(content).hexdigest() == record["comparator_selector_sha256"],
            "Generated comparator selector SHA-256 mismatch")
    if not selector.is_file() or selector.read_bytes() != content:
        require(not check, f"Comparator selector missing or changed: {selector}")
        with TemporaryDirectory(prefix=".selector-", dir=tools) as temp:
            staged = Path(temp) / selector.name
            staged.write_bytes(content)
            staged.replace(selector)
    print(f"SKY130A SHA-256 checked ({count} source files): {selector}")
    return selector


def find_extractor(seven_zip: Path | None) -> Path:
    if seven_zip is not None:
        require(seven_zip.is_file(), f"7-Zip console missing: {seven_zip}")
        return seven_zip.resolve()
    for executable in ("7z", "7za", "7zr"):
        installed = shutil.which(executable)
        if installed:
            return Path(installed)
    for bundled in ("C:/Program Files/7-Zip/7z.exe", "C:/Program Files/Docker/Docker/7zr.exe"):
        executable = Path(bundled)
        if executable.is_file():
            return executable
    raise ValueError("7-Zip console required for first Windows extraction. Supply --seven-zip PATH.")


def prepare_simulator(tools: Path, record: dict, check: bool, seven_zip: Path | None) -> Path:
    archive = verified_archive(tools, record, check)
    target = tools / record["executable"]
    folder = Path(record["executable"]).parts[0]
    if not target.exists():
        require(not check, f"Ngspice console missing: {target}")
        require(not (tools / folder).exists(), f"Incomplete simulator installation at {tools / folder}")
        with TemporaryDirectory(prefix=".simulator-", dir=tools) as temp:
            stage = Path(temp)
            tool = find_extractor(seven_zip)
            subprocess.run([str(tool), "x", str(archive), f"-o{stage}", "-y", "-bb0"],
                           check=True, timeout=120)
            staged = stage / record["executable"]
            require(file_digest(staged) == record["executable_sha256"], "Extracted ngspice SHA-256 mismatch")
            (stage / folder).rename(tools / folder)
    require(file_digest(target) == record["executable_sha256"], f"Installed ngspice hash mismatch: {target}")
    version = subprocess.run([str(target), "--version"], check=True, timeout=10,
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
    require(f'ngspice-{record["version"]} ' in version.stdout, "Unexpected ngspice executable version")
    print(f'ngspice {record["version"]} SHA-256 checked: {target}')
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools-dir", type=Path, default=PROJECT / ".tools")
    parser.add_argument("--check", action="store_true", help="verify installed assets offline")
    parser.add_argument("--pdk-only", action="store_true", help="keep the simulator already installed on PATH")
    parser.add_argument("--seven-zip", type=Path, help="path to a 7-Zip console executable")
    args = parser.parse_args()
    try:
        config = json.loads(LOCK.read_text(encoding="utf-8"))
        require(config["schema_version"] == 1, "Unsupported toolchain lock format")
        require(args.pdk_only or sys.platform == "win32", "Use --pdk-only and a local ngspice on this OS")
        tools = args.tools_dir.resolve()
        if not args.check:
            tools.mkdir(parents=True, exist_ok=True)
        prepare_models(tools, config["sky130"], args.check)
        if not args.pdk_only:
            prepare_simulator(tools, config["ngspice"], args.check, args.seven_zip)
    except (OSError, ValueError, tarfile.TarError, subprocess.SubprocessError) as error:
        print(f"BOOTSTRAP_ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
