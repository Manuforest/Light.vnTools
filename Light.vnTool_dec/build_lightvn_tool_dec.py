from __future__ import annotations

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
HELPER_DIR = ROOT / "lightvn_helper"


def first_existing(paths: list[Path]) -> Path | None:
    for path in paths:
        if path.exists():
            return path
    return None


def tkinter_extra_args() -> list[str]:
    try:
        import tkinter

        prefixes = [Path(sys.prefix), Path(sys.base_prefix)]
        bin_dirs = []
        for prefix in prefixes:
            bin_dirs.extend([
                prefix / "Library" / "bin",
                prefix / "DLLs",
                prefix,
            ])

        tcl_dll = first_existing([directory / "tcl86t.dll" for directory in bin_dirs])
        tk_dll = first_existing([directory / "tk86t.dll" for directory in bin_dirs])

        interp = tkinter.Tcl()
        tcl_library = Path(interp.eval("info library"))
        tk_library = first_existing([
            tcl_library.parent / "tk8.6",
            Path(sys.base_prefix) / "Library" / "lib" / "tk8.6",
            Path(sys.base_prefix) / "tcl" / "tk8.6",
            Path(sys.prefix) / "Library" / "lib" / "tk8.6",
            Path(sys.prefix) / "tcl" / "tk8.6",
        ])

        args: list[str] = []
        if tcl_dll and tk_dll:
            args.extend(["--add-binary", f"{tcl_dll};."])
            args.extend(["--add-binary", f"{tk_dll};."])
        if tcl_library.exists():
            args.extend(["--add-data", f"{tcl_library};_tcl_data"])
        if tk_library and tk_library.exists():
            args.extend(["--add-data", f"{tk_library};_tk_data"])
        return args
    except Exception as exc:
        print(f"[WARN] Could not auto-detect Tcl/Tk bundle paths: {exc}")
        return []


def main() -> int:
    if not (HELPER_DIR / "LightvnTools.exe").exists():
        print(f"Missing helper: {HELPER_DIR / 'LightvnTools.exe'}")
        return 1

    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--windowed",
        "--noconfirm",
        "--clean",
        "--name",
        "Light.vnTool_dec",
        *tkinter_extra_args(),
        "--add-data",
        f"{HELPER_DIR};lightvn_helper",
        "dec_classifier_app.py",
    ]

    print("Running:")
    print(" ".join(f'"{part}"' if " " in part else part for part in command))
    return subprocess.call(command, cwd=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
