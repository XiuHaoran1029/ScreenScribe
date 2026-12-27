"""把 dist/ScreenScribe 整理为可直接交付的 zip（含说明与第三方声明）。"""
from __future__ import annotations

import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from screenscribe import __version__  # noqa: E402


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    src = ROOT / "dist" / "ScreenScribe"
    if not (src / "ScreenScribe.exe").is_file():
        print("未找到 dist/ScreenScribe/ScreenScribe.exe，请先运行 PyInstaller。")
        return 1
    rel = ROOT / "release"
    rel.mkdir(exist_ok=True)
    staging = rel / "ScreenScribe"
    if staging.exists():
        shutil.rmtree(staging)
    print("复制打包目录到 release/ScreenScribe …")
    shutil.copytree(src, staging)
    shutil.copy2(ROOT / "README.md", staging / "README.md")
    shutil.copy2(ROOT / "THIRD_PARTY_NOTICES.md", staging / "THIRD_PARTY_NOTICES.md")
    shots = ROOT / "docs" / "screenshots"
    if shots.is_dir():
        shutil.copytree(shots, staging / "docs" / "screenshots", dirs_exist_ok=True)
    # 清理可能的缓存文件，避免把无关内容带入交付包
    for pattern in ("**/__pycache__", "**/*.pyc", "**/.DS_Store"):
        for p in staging.glob(pattern):
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
            elif p.exists():
                p.unlink()

    files = sorted(p for p in staging.rglob("*") if p.is_file())
    total = sum(p.stat().st_size for p in files)
    zip_path = rel / f"ScreenScribe_v{__version__}_win64.zip"
    if zip_path.exists():
        zip_path.unlink()
    print(f"压缩 {len(files)} 个文件（{total / 1048576:.1f} MB 未压缩）…")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as zf:
        for i, p in enumerate(files, 1):
            arc = Path("ScreenScribe") / p.relative_to(staging)
            zf.write(p, arcname=arc.as_posix())
            if i % 150 == 0:
                print(f"  {i}/{len(files)} …", flush=True)
    exe = staging / "ScreenScribe.exe"
    lines = [
        f"ScreenScribe v{__version__} 交付校验",
        f"zip: {zip_path.name}  size={zip_path.stat().st_size} bytes ({zip_path.stat().st_size / 1048576:.1f} MB)",
        f"zip sha256: {sha256_file(zip_path)}",
        f"exe: ScreenScribe.exe  size={exe.stat().st_size} bytes",
        f"exe sha256: {sha256_file(exe)}",
        f"files: {len(files)}  uncompressed={total} bytes",
    ]
    (rel / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
