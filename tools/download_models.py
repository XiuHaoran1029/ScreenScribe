#!/usr/bin/env python3
"""下载并校验 ScreenScribe 运行所需的本地模型。

用法（在仓库根目录）：
    python tools/download_models.py            # 下载全部模型（约 229 MiB）
    python tools/download_models.py --check    # 只校验已有文件，不联网
    python tools/download_models.py --only vad # 只下载指定文件：vad / tokens / model

默认使用 hf-mirror.com（国内可访问），可用环境变量 HF_ENDPOINT 覆盖，例如：
    set HF_ENDPOINT=https://huggingface.co
仓库已自带较小的 Silero VAD 与 SenseVoice 词表；在全新克隆的仓库中通常只需下载
约 228 MiB 的 model.int8.onnx。脚本会自动跳过已存在且校验通过的文件。
下载支持断点续传（.part 文件，每轮最多尝试 3 次），完成后严格校验文件大小与 SHA-256。
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REV = "2365baeacb507f821a0c8120fcee3d484dba7a07"
HF_REPO = "csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17"
HF_ENDPOINT = os.environ.get("HF_ENDPOINT", "https://hf-mirror.com").strip().rstrip("/") or "https://hf-mirror.com"


def _hf_urls(filename: str) -> list[str]:
    suffix = f"{HF_REPO}/resolve/{REV}/{filename}"
    urls = [f"{HF_ENDPOINT}/{suffix}"]
    for fallback in ("https://huggingface.co", "https://hf-mirror.com"):
        u = f"{fallback}/{suffix}"
        if all(not x.startswith(fallback + "/") for x in urls):
            urls.append(u)
    return urls


MODELS: dict[str, dict] = {
    "vad": {
        "label": "Silero VAD",
        "dest": "models/vad/silero_vad.onnx",
        "size": 643854,
        "sha256": "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6",
        "urls": ["https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx"],
    },
    "tokens": {
        "label": "SenseVoice 词表",
        "dest": "models/sense-voice/tokens.txt",
        "size": 315894,
        "sha256": "f449eb28dc567533d7fa59be34e2abca8784f771850c78a47fb731a31429a1dc",
        "urls": _hf_urls("tokens.txt"),
    },
    "model": {
        "label": "SenseVoice Small int8",
        "dest": "models/sense-voice/model.int8.onnx",
        "size": 239233841,
        "sha256": "c71f0ce00bec95b07744e116345e33d8cbbe08cef896382cf907bf4b51a2cd51",
        "urls": _hf_urls("model.int8.onnx"),
    },
}
ORDER = ["vad", "tokens", "model"]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(path: Path, item: dict) -> tuple[bool, str]:
    if not path.is_file():
        return False, "文件不存在"
    size = path.stat().st_size
    if size != item["size"]:
        return False, f"大小不符：期望 {item['size']} 字节，实际 {size} 字节"
    digest = sha256_file(path)
    if digest.lower() != item["sha256"].lower():
        return False, f"SHA-256 不符：{digest}"
    return True, "ok"


def _fmt_mb(n: float) -> str:
    return f"{n / 1048576:.1f} MB"


def _download_to_part(url: str, part: Path, expected_size: int) -> None:
    offset = part.stat().st_size if part.exists() else 0
    if offset > expected_size:
        part.unlink()
        offset = 0
    headers = {"User-Agent": "ScreenScribe-ModelDownloader/1.1"}
    if offset > 0:
        headers["Range"] = f"bytes={offset}-"
    req = urllib.request.Request(url, headers=headers)
    # 单次读取超时设短一些：连接卡住时尽快失败，由上层重试并通过 Range 续传
    with urllib.request.urlopen(req, timeout=30) as resp:
        status = int(getattr(resp, "status", 200) or 200)
        if offset > 0 and status != 206:
            # 服务端不支持 Range：从头下载
            offset = 0
            mode = "wb"
        else:
            mode = "ab" if offset > 0 else "wb"
        length = int(resp.headers.get("Content-Length", "0") or 0)
        total = offset + length if length > 0 else expected_size
        done = offset
        t0 = time.monotonic()
        last = 0.0
        if offset > 0:
            print(f"  从 {_fmt_mb(offset)} 处续传…", flush=True)
        with part.open(mode) as f:
            while True:
                chunk = resp.read(512 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                now = time.monotonic()
                if now - last >= 1.0 or done >= expected_size:
                    last = now
                    speed = (done - offset) / max(0.001, now - t0) / 1048576
                    pct = (done / expected_size * 100.0) if expected_size else 0.0
                    sys.stdout.write(f"\r  {_fmt_mb(done)} / {_fmt_mb(expected_size)} ({pct:5.1f}%)  {speed:5.1f} MB/s   ")
                    sys.stdout.flush()
        sys.stdout.write("\n")
        sys.stdout.flush()
    got = part.stat().st_size if part.exists() else 0
    if got > expected_size:
        part.unlink()
        raise IOError(f"下载结果超过预期大小（{got} > {expected_size}）")
    if got < expected_size:
        raise IOError(f"下载未完成（{got} / {expected_size} 字节），可重新运行以续传")


def fetch(item: dict, dest_root: Path) -> bool:
    dest = dest_root / item["dest"]
    part = dest.with_name(dest.name + ".part")
    print(f"== {item['label']} -> {item['dest']} ({_fmt_mb(item['size'])}，sha256 {item['sha256'][:12]}…) ==", flush=True)
    if dest.exists():
        ok, reason = verify(dest, item)
        if ok:
            print("  已存在且校验通过，跳过下载。", flush=True)
            return True
        print(f"  已有文件校验失败（{reason}），将重新下载。", flush=True)
        try:
            dest.unlink()
        except OSError:
            pass
    dest.parent.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    for attempt in range(1, 4):
        for url in item["urls"]:
            try:
                print(f"  地址（第 {attempt} 轮）：{url}", flush=True)
                _download_to_part(url, part, item["size"])
                ok, reason = verify(part, item)
                if ok:
                    os.replace(part, dest)
                    print(f"  完成并校验通过：{item['dest']}", flush=True)
                    return True
                errors.append(f"{url}: {reason}")
                print(f"  校验失败：{reason}", flush=True)
                # 大小不足且可能是 Range 误判时保留 .part 以便续传；否则删除
                got = part.stat().st_size if part.exists() else 0
                if got >= item["size"] or got == 0:
                    try:
                        part.unlink()
                    except OSError:
                        pass
            except urllib.error.HTTPError as e:
                errors.append(f"{url}: HTTP {e.code}")
                print(f"  该地址失败：HTTP {e.code}", flush=True)
                if e.code == 416 and part.exists():
                    # Range 超出范围：文件可能已完整但未通过校验，删除后重试
                    try:
                        part.unlink()
                    except OSError:
                        pass
            except Exception as e:
                errors.append(f"{url}: {e}")
                print(f"  该地址失败：{e}（已下载部分会保留，下一轮/下一个地址可续传）", flush=True)
        if part.exists() and part.stat().st_size >= item["size"]:
            try:
                part.unlink()
            except OSError:
                pass
    print(f"  下载失败：{item['dest']}", flush=True)
    for e in errors[-6:]:
        print(f"    - {e}", flush=True)
    return False


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="下载并校验 ScreenScribe 所需的本地模型")
    parser.add_argument("--check", action="store_true", help="只校验已有模型文件，不下载")
    parser.add_argument("--only", default="", help="只处理指定项，逗号分隔：vad,tokens,model")
    parser.add_argument("--dest-root", default=str(ROOT), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    dest_root = Path(args.dest_root).resolve()

    keys = ORDER
    if args.only.strip():
        keys = [k.strip().lower() for k in args.only.split(",") if k.strip()]
        unknown = [k for k in keys if k not in MODELS]
        if unknown:
            print(f"未知的 --only 项：{', '.join(unknown)}；可选值：{', '.join(ORDER)}")
            return 2
        if not keys:
            keys = ORDER

    all_ok = True
    for key in keys:
        item = MODELS[key]
        dest = dest_root / item["dest"]
        if args.check:
            ok, reason = verify(dest, item)
            print(f"[{'OK' if ok else 'FAIL'}] {item['dest']}  {reason if not ok else '大小与 SHA-256 校验通过'}")
            all_ok = all_ok and ok
        else:
            all_ok = fetch(item, dest_root) and all_ok

    if args.check:
        print("模型校验：" + ("全部通过" if all_ok else "存在缺失或不一致的文件，请运行 python tools/download_models.py"))
    elif all_ok:
        print("\n全部模型就绪。下一步：python main.py")
    else:
        print("\n部分模型未就绪。可检查网络后重新运行本脚本（支持断点续传），或参考 README 手动下载。")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
