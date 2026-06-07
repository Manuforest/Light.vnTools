# -*- coding: utf-8 -*-
"""
DEC 文件真实格式识别与分类工具
适用场景：一批解密后的 .dec 文件，真实内容可能是音频、图片、文本、脚本、压缩包、Godot 资源等。

运行方式：
1. 安装 Python 3.10+
2. 双击 run_dec_classifier.bat
   或在命令行运行：python dec_classifier_app.py

默认策略：
- 只复制文件到输出目录，不修改原始 .dec 文件
- 根据文件头 magic bytes 与文本内容特征识别真实扩展名
- 生成 report.csv
"""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import traceback
from datetime import datetime
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Tuple

import tkinter as tk
from tkinter import filedialog, messagebox, ttk


APP_NAME = "Light.vnTool_dec"
APP_VERSION = "1.1.0"
MAX_TEXT_READ = 256 * 1024


@dataclass
class DetectResult:
    ext: str
    category: str
    method: str
    confidence: str


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path

    stem = path.stem
    suffix = path.suffix
    parent = path.parent

    i = 1
    while True:
        candidate = parent / f"{stem}_{i}{suffix}"
        if not candidate.exists():
            return candidate
        i += 1


def read_header(path: Path, size: int = 1024) -> bytes:
    with path.open("rb") as f:
        return f.read(size)


def is_probably_text(text: str) -> bool:
    if not text:
        return False

    total = len(text)
    if total == 0:
        return False

    control_chars = sum(
        1 for c in text
        if ord(c) < 32 and c not in "\r\n\t\f\b"
    )

    # 替换字符过多，一般说明编码猜错或是二进制
    replacement_chars = text.count("\ufffd")

    bad_ratio = (control_chars + replacement_chars) / max(total, 1)
    return bad_ratio < 0.03


def decode_text_sample(data: bytes) -> Tuple[Optional[str], Optional[str]]:
    # 常见游戏/Windows/网页资源文本编码
    encodings = [
        "utf-8-sig",
        "utf-8",
        "utf-16",
        "utf-16-le",
        "utf-16-be",
        "gb18030",
        "big5",
        "latin1",
    ]

    for enc in encodings:
        try:
            text = data.decode(enc)
            if is_probably_text(text):
                return text, enc
        except Exception:
            continue

    return None, None


def detect_zip_like(header: bytes) -> Optional[DetectResult]:
    # ZIP 容器可能是 zip、jar、docx、xlsx、pptx、apk 等。
    # 这里只能从头部看出 zip，进一步区分需要打开内部文件。
    if header.startswith(b"PK\x03\x04") or header.startswith(b"PK\x05\x06") or header.startswith(b"PK\x07\x08"):
        return DetectResult(".zip", "archive", "magic:zip", "high")
    return None


def detect_by_magic(header: bytes) -> Optional[DetectResult]:
    # 图片
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return DetectResult(".png", "image", "magic:png", "high")
    if header.startswith(b"\xff\xd8\xff"):
        return DetectResult(".jpg", "image", "magic:jpg", "high")
    if header.startswith(b"GIF87a") or header.startswith(b"GIF89a"):
        return DetectResult(".gif", "image", "magic:gif", "high")
    if header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        return DetectResult(".webp", "image", "magic:webp", "high")
    if header.startswith(b"BM"):
        return DetectResult(".bmp", "image", "magic:bmp", "high")
    if header.startswith(b"\x00\x00\x01\x00"):
        return DetectResult(".ico", "image", "magic:ico", "high")
    if header.startswith(b"DDS "):
        return DetectResult(".dds", "image", "magic:dds", "high")
    if header.startswith(b"\xabKTX 11\xbb\r\n\x1a\n") or header.startswith(b"\xabKTX 20\xbb\r\n\x1a\n"):
        return DetectResult(".ktx", "image", "magic:ktx", "high")
    if header.startswith(b"TRUEVISION-XFILE"):
        return DetectResult(".tga", "image", "magic:tga-footer", "medium")

    # 音频
    if header.startswith(b"fLaC"):
        return DetectResult(".flac", "audio", "magic:flac", "high")
    if header.startswith(b"ID3") or header[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return DetectResult(".mp3", "audio", "magic:mp3", "high")
    if header.startswith(b"OggS"):
        return DetectResult(".ogg", "audio", "magic:ogg", "high")
    if header.startswith(b"RIFF") and header[8:12] == b"WAVE":
        return DetectResult(".wav", "audio", "magic:wav", "high")
    if header.startswith(b"MAC "):
        return DetectResult(".ape", "audio", "magic:ape", "high")
    if header.startswith(bytes.fromhex("3026B2758E66CF11A6D900AA0062CE6C")):
        return DetectResult(".wma", "audio", "magic:asf/wma", "high")

    # 视频 / 容器
    if len(header) >= 12 and header[4:8] == b"ftyp":
        brand = header[8:20]
        if b"M4A" in brand or b"M4B" in brand:
            return DetectResult(".m4a", "audio", "magic:mp4-audio", "medium")
        if b"qt" in brand:
            return DetectResult(".mov", "video", "magic:quicktime", "high")
        return DetectResult(".mp4", "video", "magic:mp4", "high")
    if header.startswith(b"\x1a\x45\xdf\xa3"):
        return DetectResult(".mkv", "video", "magic:matroska/webm", "high")
    if header.startswith(b"RIFF") and header[8:12] == b"AVI ":
        return DetectResult(".avi", "video", "magic:avi", "high")

    # 压缩包
    zip_like = detect_zip_like(header)
    if zip_like:
        return zip_like
    if header.startswith(b"Rar!\x1a\x07\x00") or header.startswith(b"Rar!\x1a\x07\x01\x00"):
        return DetectResult(".rar", "archive", "magic:rar", "high")
    if header.startswith(b"7z\xbc\xaf\x27\x1c"):
        return DetectResult(".7z", "archive", "magic:7z", "high")
    if header.startswith(b"\x1f\x8b"):
        return DetectResult(".gz", "archive", "magic:gzip", "high")
    if header.startswith(b"BZh"):
        return DetectResult(".bz2", "archive", "magic:bzip2", "high")
    if header.startswith(b"\xfd7zXZ\x00"):
        return DetectResult(".xz", "archive", "magic:xz", "high")

    # 文档
    if header.startswith(b"%PDF"):
        return DetectResult(".pdf", "document", "magic:pdf", "high")
    if header.startswith(b"{\\rtf"):
        return DetectResult(".rtf", "document", "magic:rtf", "high")

    # 字体
    if header.startswith(b"\x00\x01\x00\x00"):
        return DetectResult(".ttf", "font", "magic:ttf", "high")
    if header.startswith(b"OTTO"):
        return DetectResult(".otf", "font", "magic:otf", "high")
    if header.startswith(b"wOFF"):
        return DetectResult(".woff", "font", "magic:woff", "high")
    if header.startswith(b"wOF2"):
        return DetectResult(".woff2", "font", "magic:woff2", "high")

    # 可执行/库
    if header.startswith(b"MZ"):
        return DetectResult(".exe", "binary", "magic:pe/mz", "high")
    if header.startswith(b"\x7fELF"):
        return DetectResult(".elf", "binary", "magic:elf", "high")

    # SQLite
    if header.startswith(b"SQLite format 3\x00"):
        return DetectResult(".sqlite", "database", "magic:sqlite", "high")

    return None


def detect_text_type(text: str) -> DetectResult:
    s = text.lstrip()
    stripped = text.strip()

    # JSON
    if stripped:
        if (stripped.startswith("{") and stripped.endswith("}")) or (stripped.startswith("[") and stripped.endswith("]")):
            try:
                json.loads(stripped)
                return DetectResult(".json", "data", "text:json-parse", "high")
            except Exception:
                return DetectResult(".json", "data", "text:json-shape", "medium")

    # XML / HTML / SVG
    if s.startswith("<?xml"):
        if "<svg" in s[:1000].lower():
            return DetectResult(".svg", "image", "text:svg/xml", "high")
        return DetectResult(".xml", "data", "text:xml", "high")

    head = s[:2000].lower()
    if "<html" in head or "<!doctype html" in head:
        return DetectResult(".html", "text", "text:html", "high")
    if "<svg" in head:
        return DetectResult(".svg", "image", "text:svg", "high")

    # Godot
    if s.startswith("[gd_scene"):
        return DetectResult(".tscn", "godot", "text:godot-scene", "high")
    if s.startswith("[gd_resource"):
        return DetectResult(".tres", "godot", "text:godot-resource", "high")
    if re.search(r"(?m)^\s*extends\s+[A-Za-z_]\w*", text) or re.search(r"(?m)^\s*func\s+[A-Za-z_]\w*\s*\(", text):
        return DetectResult(".gd", "script", "text:gdscript", "medium")

    # Shebang
    if s.startswith("#!/"):
        first_line = s.splitlines()[0].lower()
        if "python" in first_line:
            return DetectResult(".py", "script", "text:shebang-python", "high")
        if "bash" in first_line or " sh" in first_line or first_line.endswith("/sh"):
            return DetectResult(".sh", "script", "text:shebang-shell", "high")
        if "node" in first_line:
            return DetectResult(".js", "script", "text:shebang-node", "high")
        return DetectResult(".sh", "script", "text:shebang", "medium")

    # Python
    if re.search(r"(?m)^\s*def\s+[A-Za-z_]\w*\s*\(", text) or re.search(r"(?m)^\s*class\s+[A-Za-z_]\w*\s*[:\(]", text):
        return DetectResult(".py", "script", "text:python", "medium")
    if re.search(r"(?m)^\s*from\s+[A-Za-z_][\w.]*\s+import\s+", text) or re.search(r"(?m)^\s*import\s+[A-Za-z_][\w.]*", text):
        return DetectResult(".py", "script", "text:python-import", "medium")

    # JavaScript / TypeScript
    if re.search(r"\bfunction\s+[A-Za-z_$][\w$]*\s*\(", text) or re.search(r"\b(const|let|var)\s+[A-Za-z_$][\w$]*\s*=", text):
        return DetectResult(".js", "script", "text:javascript", "medium")
    if re.search(r"\binterface\s+[A-Za-z_$][\w$]*\s*{", text) or re.search(r"\btype\s+[A-Za-z_$][\w$]*\s*=", text):
        return DetectResult(".ts", "script", "text:typescript", "medium")

    # Lua
    if re.search(r"(?m)^\s*local\s+[A-Za-z_]\w*", text) or re.search(r"(?m)^\s*function\s+[A-Za-z_]\w*", text):
        return DetectResult(".lua", "script", "text:lua", "medium")

    # Shell / Batch / PowerShell
    if re.search(r"(?m)^\s*@echo\s+off", text, re.IGNORECASE) or re.search(r"(?m)^\s*set\s+\w+=", text, re.IGNORECASE):
        return DetectResult(".bat", "script", "text:batch", "medium")
    if re.search(r"(?m)^\s*param\s*\(", text, re.IGNORECASE) or "powershell" in head:
        return DetectResult(".ps1", "script", "text:powershell", "medium")

    # CSS
    if re.search(r"[.#]?[A-Za-z0-9_-]+\s*{[^{}]*:[^{}]*}", text[:5000]):
        return DetectResult(".css", "text", "text:css", "low")

    # INI / CFG
    if re.search(r"(?m)^\s*\[[^\]]+\]\s*$", text) and re.search(r"(?m)^\s*[^#;=\s]+\s*=", text):
        return DetectResult(".ini", "text", "text:ini", "medium")

    # YAML
    yaml_like = re.findall(r"(?m)^\s*[\w.-]+\s*:\s+.+$", text[:5000])
    if len(yaml_like) >= 3:
        return DetectResult(".yaml", "text", "text:yaml-like", "low")

    # CSV / TSV
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) >= 3:
        comma_counts = [line.count(",") for line in lines[:10]]
        tab_counts = [line.count("\t") for line in lines[:10]]
        if max(comma_counts) >= 2 and len(set(comma_counts)) <= 3:
            return DetectResult(".csv", "text", "text:csv-like", "medium")
        if max(tab_counts) >= 2 and len(set(tab_counts)) <= 3:
            return DetectResult(".tsv", "text", "text:tsv-like", "medium")

    return DetectResult(".txt", "text", "text:plain", "low")


def detect_file(path: Path) -> DetectResult:
    header = read_header(path)

    magic_result = detect_by_magic(header)
    if magic_result:
        return magic_result

    # 读一段样本判断文本
    with path.open("rb") as f:
        sample = f.read(MAX_TEXT_READ)

    text, encoding = decode_text_sample(sample)

    if text is not None:
        result = detect_text_type(text)
        result.method += f":{encoding}"
        return result

    return DetectResult(".bin", "unknown", "unknown", "low")


def strip_dec_suffix(path: Path) -> str:
    name = path.name
    lower = name.lower()

    suffixes = [
        ".mcdat.dec",
        ".dec",
    ]

    for suffix in suffixes:
        if lower.endswith(suffix):
            return name[:-len(suffix)]

    return path.stem


def should_include(file: Path, pattern: str) -> bool:
    # Path.match 对 Windows 风格路径不太友好，这里只针对文件名判断
    from fnmatch import fnmatch
    return fnmatch(file.name, pattern)


def collect_files(input_dir: Path, pattern: str, recursive: bool) -> list[Path]:
    if recursive:
        files = [p for p in input_dir.rglob("*") if p.is_file() and should_include(p, pattern)]
    else:
        files = [p for p in input_dir.iterdir() if p.is_file() and should_include(p, pattern)]
    return sorted(files, key=lambda p: str(p).lower())


def app_base_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent


def find_lightvn_helper() -> Path:
    helper = app_base_dir() / "lightvn_helper" / "LightvnTools.exe"
    if helper.exists():
        return helper
    raise FileNotFoundError(f"未找到 Light.vn helper：{helper}")


def collect_lightvn_archives(input_dir: Path, recursive: bool) -> list[Path]:
    patterns = ("*.mcdat", "*.vndat")
    files: list[Path] = []
    for pattern in patterns:
        files.extend(collect_files(input_dir, pattern, recursive))
    return sorted(set(files), key=lambda p: str(p).lower())


def run_lightvn_helper(helper: Path, argument: Path, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(helper), str(argument)],
        cwd=str(cwd),
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform.startswith("win") else 0,
        timeout=600,
    )


def unpack_lightvn_archives(
    input_dir: Path,
    output_dir: Path,
    recursive: bool,
    preserve_structure: bool,
    log: Callable[[str], None],
    progress: Callable[[int, int], None],
) -> tuple[int, int, Path, Path, Path]:
    helper = find_lightvn_helper()
    archives = collect_lightvn_archives(input_dir, recursive)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    unpack_root = output_dir / f"lightvn_unpacked_{timestamp}"
    archive_copy_root = output_dir / f"lightvn_archive_copies_{timestamp}"
    unpack_root.mkdir(parents=True, exist_ok=True)
    archive_copy_root.mkdir(parents=True, exist_ok=True)

    report_rows = []
    total = len(archives)
    success = 0

    log(f"Light.vn helper：{helper}")
    log(f"解包工作目录：{unpack_root}")
    log(f"原始包保护副本：{archive_copy_root}")

    for index, archive in enumerate(archives, start=1):
        progress(index - 1, max(total, 1))

        try:
            try:
                rel_parent = archive.parent.relative_to(input_dir)
            except ValueError:
                rel_parent = Path()

            archive_workspace = unpack_root / (rel_parent if preserve_structure else Path()) / archive.stem
            archive_workspace = unique_path(archive_workspace)
            archive_workspace.mkdir(parents=True, exist_ok=True)

            if archive.suffix.lower() == ".mcdat":
                copied_archive = archive_copy_root / rel_parent / archive.name
                copied_archive.parent.mkdir(parents=True, exist_ok=True)
                copied_archive = unique_path(copied_archive)
                shutil.copy2(archive, copied_archive)
                command_arg = copied_archive
            else:
                command_arg = archive

            log(f"[Light.vn] 解包 {archive.name}")
            result = run_lightvn_helper(helper, command_arg, archive_workspace)

            if result.stdout.strip():
                for line in result.stdout.splitlines():
                    if line.strip():
                        log(f"  {line}")

            if result.returncode != 0:
                raise RuntimeError(f"Light.vn helper 退出码 {result.returncode}")

            if archive.suffix.lower() == ".mcdat":
                decrypted_path = Path(f"{copied_archive}.dec")
                if not decrypted_path.exists():
                    raise FileNotFoundError(f"Light.vn helper 未生成解密文件：{decrypted_path}")
                shutil.copy2(decrypted_path, archive_workspace / f"{archive.name}.dec")

            success += 1
            report_rows.append({
                "source": str(archive),
                "workspace": str(archive_workspace),
                "status": "ok",
                "message": "",
            })

        except Exception as e:
            err = f"{type(e).__name__}: {e}"
            log(f"[Light.vn ERROR] {archive}: {err}")
            report_rows.append({
                "source": str(archive),
                "workspace": "",
                "status": "error",
                "message": err,
            })

    report_path = output_dir / "lightvn_unpack_report.csv"
    with report_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["source", "workspace", "status", "message"]
        )
        writer.writeheader()
        writer.writerows(report_rows)

    progress(total, max(total, 1))
    return total, success, unpack_root, archive_copy_root, report_path


def cleanup_lightvn_temp_dirs(output_dir: Path, temp_dirs: list[Path], log: Callable[[str], None]) -> int:
    removed = 0
    allowed_prefixes = ("lightvn_unpacked_", "lightvn_archive_copies_")

    for temp_dir in temp_dirs:
        try:
            resolved_output = output_dir.resolve()
            resolved_temp = temp_dir.resolve()

            if resolved_temp.parent != resolved_output:
                log(f"[清理跳过] 临时目录不在输出目录下：{temp_dir}")
                continue
            if not temp_dir.name.startswith(allowed_prefixes):
                log(f"[清理跳过] 目录名不是 Light.vn 临时目录：{temp_dir}")
                continue
            if not temp_dir.exists():
                continue

            shutil.rmtree(temp_dir)
            removed += 1
            log(f"[清理] 已删除临时目录：{temp_dir}")
        except Exception as e:
            log(f"[清理失败] {temp_dir}: {type(e).__name__}: {e}")

    return removed


def process_files(
    input_dir: Path,
    output_dir: Path,
    pattern: str,
    recursive: bool,
    mode: str,
    preserve_structure: bool,
    log: Callable[[str], None],
    progress: Callable[[int, int], None],
    skip_files_inside_output: bool = True,
    exclude_extensions: Optional[set[str]] = None,
) -> tuple[int, int, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)

    files = collect_files(input_dir, pattern, recursive)
    if exclude_extensions:
        files = [file for file in files if file.suffix.lower() not in exclude_extensions]
    if skip_files_inside_output:
        files = [file for file in files if output_dir not in file.parents]
    report_rows = []

    total = len(files)
    success = 0

    for index, file in enumerate(files, start=1):
        progress(index - 1, total)

        try:
            result = detect_file(file)
            base_name = strip_dec_suffix(file)

            if preserve_structure:
                try:
                    rel_parent = file.parent.relative_to(input_dir)
                except ValueError:
                    rel_parent = Path()
                category_dir = output_dir / result.category / rel_parent
            else:
                category_dir = output_dir / result.category

            category_dir.mkdir(parents=True, exist_ok=True)

            target = unique_path(category_dir / f"{base_name}{result.ext}")

            if mode == "copy":
                shutil.copy2(file, target)
            elif mode == "move":
                shutil.move(str(file), str(target))
            else:
                raise ValueError(f"未知处理模式：{mode}")

            success += 1
            log(f"[{result.category}] {file.name} → {target.name}  ({result.method}, {result.confidence})")

            report_rows.append({
                "source": str(file),
                "target": str(target),
                "category": result.category,
                "extension": result.ext,
                "method": result.method,
                "confidence": result.confidence,
                "size_bytes": file.stat().st_size if file.exists() else target.stat().st_size,
            })

        except Exception as e:
            err = f"{type(e).__name__}: {e}"
            log(f"[ERROR] {file}: {err}")

            report_rows.append({
                "source": str(file),
                "target": "",
                "category": "error",
                "extension": "",
                "method": err,
                "confidence": "none",
                "size_bytes": file.stat().st_size if file.exists() else "",
            })

    report_path = output_dir / "report.csv"
    with report_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["source", "target", "category", "extension", "method", "confidence", "size_bytes"]
        )
        writer.writeheader()
        writer.writerows(report_rows)

    progress(total, total)
    return total, success, report_path


class DecClassifierApp(tk.Tk):
    def __init__(self):
        super().__init__()

        self.title(f"{APP_NAME} v{APP_VERSION}")
        self.geometry("880x620")
        self.minsize(780, 540)

        self.input_var = tk.StringVar()
        self.output_var = tk.StringVar()
        self.source_mode_var = tk.StringVar(value="dec")
        self.pattern_var = tk.StringVar(value="*.dec")
        self.recursive_var = tk.BooleanVar(value=True)
        self.preserve_structure_var = tk.BooleanVar(value=False)
        self.cleanup_lightvn_temp_var = tk.BooleanVar(value=True)
        self.mode_var = tk.StringVar(value="copy")

        self.worker: Optional[threading.Thread] = None

        self._build_ui()

    def _build_ui(self):
        root = ttk.Frame(self, padding=14)
        root.pack(fill=tk.BOTH, expand=True)

        title = ttk.Label(root, text="Light.vnTool_dec", font=("Microsoft YaHei UI", 16, "bold"))
        title.pack(anchor="w")

        subtitle = ttk.Label(
            root,
            text="light.vn解包工具",
            wraplength=820,
        )
        subtitle.pack(anchor="w", pady=(4, 14))

        form = ttk.Frame(root)
        form.pack(fill=tk.X)

        self._path_row(form, "输入目录", self.input_var, self.choose_input, 0)
        self._path_row(form, "输出目录", self.output_var, self.choose_output, 1)

        options = ttk.LabelFrame(root, text="处理选项", padding=10)
        options.pack(fill=tk.X, pady=(14, 10))

        source_row = ttk.Frame(options)
        source_row.pack(fill=tk.X)

        ttk.Label(source_row, text="输入类型：").pack(side=tk.LEFT)
        ttk.Radiobutton(
            source_row,
            text="已解密 .dec",
            variable=self.source_mode_var,
            value="dec",
            command=self.on_source_mode_change,
        ).pack(side=tk.LEFT, padx=(4, 18))
        ttk.Radiobutton(
            source_row,
            text="Light.vn 原始包（.mcdat / .vndat）",
            variable=self.source_mode_var,
            value="lightvn",
            command=self.on_source_mode_change,
        ).pack(side=tk.LEFT)

        pattern_row = ttk.Frame(options)
        pattern_row.pack(fill=tk.X, pady=(8, 0))

        ttk.Label(pattern_row, text="文件匹配：").pack(side=tk.LEFT)
        ttk.Entry(pattern_row, textvariable=self.pattern_var, width=18).pack(side=tk.LEFT, padx=(4, 18))

        ttk.Checkbutton(pattern_row, text="递归扫描子目录", variable=self.recursive_var).pack(side=tk.LEFT, padx=(0, 18))
        ttk.Checkbutton(pattern_row, text="保留原目录结构", variable=self.preserve_structure_var).pack(side=tk.LEFT)

        cleanup_row = ttk.Frame(options)
        cleanup_row.pack(fill=tk.X, pady=(8, 0))
        ttk.Checkbutton(
            cleanup_row,
            text="Light.vn 处理完成后清理临时解包目录",
            variable=self.cleanup_lightvn_temp_var,
        ).pack(side=tk.LEFT)

        mode_row = ttk.Frame(options)
        mode_row.pack(fill=tk.X, pady=(8, 0))

        ttk.Label(mode_row, text="处理方式：").pack(side=tk.LEFT)
        ttk.Radiobutton(mode_row, text="复制到输出目录（推荐）", variable=self.mode_var, value="copy").pack(side=tk.LEFT, padx=(4, 18))
        ttk.Radiobutton(mode_row, text="移动到输出目录", variable=self.mode_var, value="move").pack(side=tk.LEFT)

        action_row = ttk.Frame(root)
        action_row.pack(fill=tk.X, pady=(4, 10))

        self.start_button = ttk.Button(action_row, text="开始分拣", command=self.start)
        self.start_button.pack(side=tk.LEFT)

        self.open_output_button = ttk.Button(action_row, text="打开输出目录", command=self.open_output)
        self.open_output_button.pack(side=tk.LEFT, padx=(8, 0))

        self.progress_var = tk.DoubleVar(value=0)
        self.progress = ttk.Progressbar(root, variable=self.progress_var, maximum=100)
        self.progress.pack(fill=tk.X, pady=(4, 8))

        self.status_var = tk.StringVar(value="等待开始")
        ttk.Label(root, textvariable=self.status_var).pack(anchor="w")

        log_frame = ttk.LabelFrame(root, text="处理日志", padding=8)
        log_frame.pack(fill=tk.BOTH, expand=True, pady=(10, 0))

        self.log_text = tk.Text(log_frame, wrap="none", height=18)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        y_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        y_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.log_text.configure(yscrollcommand=y_scroll.set)

        self.log("准备就绪。建议先用“复制到输出目录”跑一遍。")
        self.log("Light.vn 模式会先解包到输出目录下的 lightvn_unpacked_时间戳 文件夹。")

    def _path_row(self, parent, label, var, command, row_index):
        row = ttk.Frame(parent)
        row.grid(row=row_index, column=0, sticky="ew", pady=4)
        parent.columnconfigure(0, weight=1)

        ttk.Label(row, text=label, width=10).pack(side=tk.LEFT)
        ttk.Entry(row, textvariable=var).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 8))
        ttk.Button(row, text="浏览…", command=command).pack(side=tk.LEFT)

    def on_source_mode_change(self):
        if self.source_mode_var.get() == "lightvn":
            if self.pattern_var.get().strip() in ("", "*.dec"):
                self.pattern_var.set("*")
            self.set_status("Light.vn 模式：先解包 .mcdat/.vndat，再分类解包结果")
        else:
            if self.pattern_var.get().strip() in ("", "*"):
                self.pattern_var.set("*.dec")
            self.set_status("DEC 模式：直接分类已解密文件")

    def choose_input(self):
        if self.source_mode_var.get() == "lightvn":
            title = "选择 .mcdat / .vndat 文件所在目录"
        else:
            title = "选择 .dec 文件所在目录"
        path = filedialog.askdirectory(title=title)
        if path:
            self.input_var.set(path)
            if not self.output_var.get():
                self.output_var.set(str(Path(path) / "classified_output"))

    def choose_output(self):
        path = filedialog.askdirectory(title="选择输出目录")
        if path:
            self.output_var.set(path)

    def open_output(self):
        output = self.output_var.get().strip()
        if not output:
            messagebox.showinfo(APP_NAME, "请先选择输出目录。")
            return
        path = Path(output)
        path.mkdir(parents=True, exist_ok=True)

        try:
            if sys.platform.startswith("win"):
                os.startfile(path)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                os.system(f'open "{path}"')
            else:
                os.system(f'xdg-open "{path}"')
        except Exception as e:
            messagebox.showerror(APP_NAME, f"无法打开输出目录：{e}")

    def log(self, message: str):
        def append():
            self.log_text.insert(tk.END, message + "\n")
            self.log_text.see(tk.END)
        self.after(0, append)

    def set_status(self, message: str):
        self.after(0, lambda: self.status_var.set(message))

    def set_progress(self, done: int, total: int):
        def update():
            if total <= 0:
                self.progress_var.set(0)
                self.status_var.set("没有找到匹配文件")
            else:
                percent = done / total * 100
                self.progress_var.set(percent)
                self.status_var.set(f"进度：{done}/{total}")
        self.after(0, update)

    def start(self):
        input_text = self.input_var.get().strip()
        output_text = self.output_var.get().strip()
        pattern = self.pattern_var.get().strip() or "*.dec"

        if not input_text:
            messagebox.showinfo(APP_NAME, "请先选择输入目录。")
            return

        input_dir = Path(input_text)
        if not input_dir.exists() or not input_dir.is_dir():
            messagebox.showerror(APP_NAME, "输入目录不存在。")
            return

        if not output_text:
            output_text = str(input_dir / "classified_output")
            self.output_var.set(output_text)

        output_dir = Path(output_text)

        self.start_button.configure(state="disabled")
        self.progress_var.set(0)
        self.log("")
        self.log("开始扫描。")

        def worker():
            try:
                if self.source_mode_var.get() == "lightvn":
                    self.log("输入类型：Light.vn 原始包")
                    archive_total, archive_success, unpack_root, archive_copy_root, unpack_report = unpack_lightvn_archives(
                        input_dir=input_dir,
                        output_dir=output_dir,
                        recursive=self.recursive_var.get(),
                        preserve_structure=self.preserve_structure_var.get(),
                        log=self.log,
                        progress=self.set_progress,
                    )

                    self.log("")
                    self.log(f"解包完成：{archive_success}/{archive_total}")
                    self.log(f"解包报告：{unpack_report}")
                    self.log("开始分类解包结果。")

                    total, success, report_path = process_files(
                        input_dir=unpack_root,
                        output_dir=output_dir,
                        pattern=pattern,
                        recursive=True,
                        mode=self.mode_var.get(),
                        preserve_structure=self.preserve_structure_var.get(),
                        log=self.log,
                        progress=self.set_progress,
                        skip_files_inside_output=False,
                    )
                else:
                    self.log("输入类型：已解密 .dec")
                    total, success, report_path = process_files(
                        input_dir=input_dir,
                        output_dir=output_dir,
                        pattern=pattern,
                        recursive=self.recursive_var.get(),
                        mode=self.mode_var.get(),
                        preserve_structure=self.preserve_structure_var.get(),
                        log=self.log,
                        progress=self.set_progress,
                    )

                    self.log("")
                    self.log(f"完成：扫描 {total} 个文件，成功处理 {success} 个。")
                    self.log(f"报告：{report_path}")
                    if self.source_mode_var.get() == "lightvn" and self.cleanup_lightvn_temp_var.get():
                        if archive_total == archive_success and total == success:
                            removed = cleanup_lightvn_temp_dirs(
                                output_dir=output_dir,
                                temp_dirs=[unpack_root, archive_copy_root],
                                log=self.log,
                            )
                            self.log(f"Light.vn 临时目录清理完成：{removed} 个。")
                        else:
                            self.log("存在解包或分类失败，已保留 Light.vn 临时目录方便排查。")
                    self.set_status(f"完成：{success}/{total}，报告已生成。")

                self.after(0, lambda: messagebox.showinfo(
                    APP_NAME,
                    f"处理完成。\n\n扫描：{total} 个\n成功：{success} 个\n报告：{report_path}"
                ))

            except Exception:
                err = traceback.format_exc()
                self.log("[FATAL]")
                self.log(err)
                self.set_status("处理失败，查看日志。")
                self.after(0, lambda: messagebox.showerror(APP_NAME, "处理失败，详情请查看日志。"))
            finally:
                self.after(0, lambda: self.start_button.configure(state="normal"))

        self.worker = threading.Thread(target=worker, daemon=True)
        self.worker.start()


def main():
    app = DecClassifierApp()
    app.mainloop()


if __name__ == "__main__":
    main()
