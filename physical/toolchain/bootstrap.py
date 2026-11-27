#!/usr/bin/env python3
"""Install checksum-pinned SKY130A physical tools in the project cache."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from urllib.request import Request, urlopen


SCRIPT = Path(__file__).resolve().parent
CACHE = SCRIPT.parents[1] / ".tools" / "physical"
WINDOWS = os.name == "nt"

WRAPPERS = {
    "magic": '''export PDK_ROOT="${PDK_ROOT:-$root/pdk}"
export MAGIC_ULIMIT_NOFILE=""
export MAGIC_VERBOSE=0
exec "$root/squashfs-root/AppRun" "$@"''',
    "netgen": '''export NETGEN_PREFIX="$root/deb-root/usr/lib"
exec tclsh "$root/netgen-relocatable.tcl" "$@"''',
    "ngspice": '''exec "$root/deb-root/usr/bin/ngspice" "$@"''',
}
WRAPPER_PREFIX = '''#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
export LD_LIBRARY_PATH="$root/deb-root/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
'''
NETGEN_STARTUP = '''# Rebase the Debian Tcl startup script's compiled package path.
set netgen_dir [file join $env(NETGEN_PREFIX) netgen tcl]
set startup [open [file join $netgen_dir netgen.tcl] r]
set script [read $startup]
close $startup
eval [string map [list "/usr/lib/netgen/tcl/tclnetgen.so" [list [file join $netgen_dir tclnetgen.so]]] $script]
'''


def load_lock():
    return json.loads((SCRIPT / "artifacts.json").read_text(encoding="utf-8"))


def archives(lock):
    yield lock["magic"]["source"], lock["magic"]["sha256"]
    for key in ("pdk", "ubuntu"):
        for name, digest in lock[f"{key}_assets"].items():
            yield lock[f"{key}_base"] + name, digest


def fetch(url_and_hash, *, offline):
    url, expected = url_and_hash
    target = CACHE / url.rsplit("/", 1)[-1]
    if target.exists():
        data = target.read_bytes()
    elif offline:
        raise FileNotFoundError(target)
    else:
        request = Request(url, headers={"User-Agent": "sky130-strongarm-comparator-toolchain"})
        with urlopen(request, timeout=90) as response:
            data = response.read()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch: {target.name}")
    if not target.exists():
        temporary = target.with_suffix(target.suffix + ".download")
        temporary.write_bytes(data)
        temporary.replace(target)


def linux_runner(distro):
    if WINDOWS:
        return ["wsl.exe", "-d", distro, "--cd", CACHE.as_posix(), "--exec"]
    return []


def run_linux(prefix, args, **kwargs):
    return subprocess.run([*prefix, *args], cwd=CACHE, check=True, **kwargs)


def unpack(lock, prefix):
    image = lock["magic"]["source"].rsplit("/", 1)[-1]
    if not (CACHE / "squashfs-root/AppRun").is_file():
        run_linux(prefix, ["chmod", "+x", image])
        with (CACHE / "magic-extract.log").open("w", encoding="utf-8") as log:
            run_linux(prefix, [f"./{image}", "--appimage-extract"], stdout=log)

    (CACHE / "deb-root").mkdir(exist_ok=True)
    for path in lock["ubuntu_assets"]:
        run_linux(prefix, ["dpkg-deb", "--extract", path.rsplit("/", 1)[-1], "deb-root"])
    (CACHE / "pdk").mkdir(exist_ok=True)
    for archive in lock["pdk_assets"]:
        if WINDOWS:
            subprocess.run(["tar.exe", "-xf", archive, "-C", "pdk", "--include", "sky130A/*"],
                           cwd=CACHE, check=True)
        else:
            run_linux(prefix, ["tar", "--zstd", "-xf", archive, "-C", "pdk", "--wildcards", "sky130A/*"])

    (CACHE / "bin").mkdir(exist_ok=True)
    for name, body in WRAPPERS.items():
        (CACHE / "bin" / name).write_text(WRAPPER_PREFIX + body + "\n", encoding="utf-8", newline="\n")
    (CACHE / "netgen-relocatable.tcl").write_text(NETGEN_STARTUP, encoding="utf-8", newline="\n")
    run_linux(prefix, ["chmod", "+x", *[f"bin/{name}" for name in WRAPPERS]])


def confirm(prefix):
    magic = run_linux(prefix, ["./bin/magic", "-dnull", "-noconsole", "-rcfile",
                               "pdk/sky130A/libs.tech/magic/sky130A.magicrc"],
                      input='puts "PROBE_TECH=[tech name]"\nquit -noprompt\n',
                      text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout
    if "PROBE_TECH=sky130A" not in magic or "Magic 8.3 revision 708" not in magic:
        raise ValueError(magic)
    print("Magic 8.3.708 loads the SKY130A b344c97e technology")
    netgen = run_linux(prefix, ["./bin/netgen", "-batch", "puts", "NETGEN_OK"],
                       text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout
    if "Netgen 1.5.133" not in netgen or "NETGEN_OK" not in netgen:
        raise ValueError(netgen)
    print("Netgen 1.5.133 loads its Tcl commands")
    spice = run_linux(prefix, ["./bin/ngspice", "--version"],
                      text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout
    if "ngspice-42" not in spice:
        raise ValueError(spice)
    print("ngspice 42 starts")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distro", default="Ubuntu", help="WSL distribution name (Windows only)")
    parser.add_argument("--check", action="store_true", help="verify cached downloads and local tools without networking")
    args = parser.parse_args()
    lock = load_lock()
    CACHE.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(lambda item: fetch(item, offline=args.check), archives(lock)))
    prefix = linux_runner(args.distro)
    if not args.check:
        unpack(lock, prefix)
    confirm(prefix)


if __name__ == "__main__":
    main()
