#!/usr/bin/env python3
"""STEP-FARM-08：多机渲染帧校验、任务分配、成片封装与 QA 拼图。

仅使用 Python 标准库及 film_spec.FFMPEG_BIN。所有帧号均为闭区间，
PNG 文件命名固定为 frame_%04d.png。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import stat
import struct
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Iterator, Optional, Sequence

# 禁止在 src/ 下生成 __pycache__，确保本工具只修改自身源码文件。
sys.dont_write_bytecode = True
SCRIPT_DIR = Path(__file__).resolve().parent
SRC_DIR = SCRIPT_DIR.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import film_spec  # noqa: E402


DEFAULT_MIN_BYTES = 50_000
PROGRESS_WIDTH = 36


class ToolError(RuntimeError):
    """可由 CLI 直接展示的运行时错误。"""


@dataclass
class CheckResult:
    total: int
    valid: int
    missing: list[int]
    bad: list[tuple[int, int, str]]

    @property
    def incomplete(self) -> int:
        return len(self.missing) + len(self.bad)


@dataclass
class MediaInfo:
    duration: Optional[float] = None
    width: Optional[int] = None
    height: Optional[int] = None
    fps: Optional[float] = None
    video_codec: Optional[str] = None
    audio_codec: Optional[str] = None
    sample_rate: Optional[int] = None
    channels: Optional[int] = None


def _validate_range(start: int, end: int) -> None:
    if start < 1 or end < start:
        raise ToolError(f"无效帧区间 [{start}, {end}]：必须满足 1 <= start <= end")


def _frame_path(frames_dir: Path, frame: int) -> Path:
    return frames_dir / f"frame_{frame:04d}.png"


def _inspect_frame(path: Path, min_bytes: int) -> tuple[Optional[str], Optional[str]]:
    """返回 (异常类型, 说明)；None 表示通过。异常类型为 missing 或 bad。"""
    try:
        info = path.stat()
    except FileNotFoundError:
        return "missing", "文件不存在"
    except OSError as exc:
        return "bad", f"无法读取文件状态: {exc}"

    if not stat.S_ISREG(info.st_mode):
        return "bad", "不是普通文件"
    if info.st_size < min_bytes:
        return "bad", f"{info.st_size} bytes < {min_bytes} bytes"
    return None, None


def _print_progress(done: int, total: int, result: CheckResult) -> None:
    filled = done * PROGRESS_WIDTH // total
    bar = "#" * filled + "-" * (PROGRESS_WIDTH - filled)
    print(
        f"\r[check] [{bar}] {done / total:6.1%} "
        f"({done}/{total}) ok={result.valid} "
        f"missing={len(result.missing)} bad={len(result.bad)}",
        end="",
        flush=True,
    )


def _contiguous_ranges(frames: Sequence[int]) -> list[tuple[int, int]]:
    if not frames:
        return []
    ranges: list[tuple[int, int]] = []
    first = previous = frames[0]
    for frame in frames[1:]:
        if frame != previous + 1:
            ranges.append((first, previous))
            first = frame
        previous = frame
    ranges.append((first, previous))
    return ranges


def _format_ranges(frames: Sequence[int]) -> str:
    return ", ".join(
        str(first) if first == last else f"{first}..{last}"
        for first, last in _contiguous_ranges(frames)
    ) or "none"


def check_frames(
    frames_dir: os.PathLike[str] | str,
    start: int = film_spec.FRAME_START,
    end: int = film_spec.FRAME_END,
    min_bytes: int = DEFAULT_MIN_BYTES,
    show_progress: bool = True,
) -> CheckResult:
    """扫描闭区间帧序列；缺失与小文件分别记录，互不混淆。"""
    _validate_range(start, end)
    if min_bytes < 0:
        raise ToolError("--min-bytes 必须 >= 0")
    directory = Path(frames_dir).expanduser()
    if not directory.is_dir():
        raise ToolError(f"帧目录不存在或不是目录: {directory}")

    total = end - start + 1
    missing: list[int] = []
    bad: list[tuple[int, int, str]] = []
    valid = 0
    result = CheckResult(total=total, valid=0, missing=missing, bad=bad)
    progress_step = max(1, total // 100)

    for done, frame in enumerate(range(start, end + 1), start=1):
        path = _frame_path(directory, frame)
        kind, detail = _inspect_frame(path, min_bytes)
        if kind == "missing":
            missing.append(frame)
        elif kind == "bad":
            try:
                size = path.stat().st_size
            except OSError:
                size = -1
            bad.append((frame, size, detail or "未知错误"))
        else:
            valid += 1
        result.valid = valid
        if show_progress and (done % progress_step == 0 or done == total):
            _print_progress(done, total, result)

    if show_progress:
        print()
    print(f"[check] range={start}..{end} total={total} min_bytes={min_bytes}")
    print(f"[check] MISSING_RANGES: {_format_ranges(missing)}")
    if bad:
        print("[check] BAD_FILES:")
        for frame, size, detail in bad:
            print(f"  frame_{frame:04d}.png: {size} bytes ({detail})")
    else:
        print("[check] BAD_FILES: none")
    print(
        f"[check] SUMMARY: valid={valid} missing={len(missing)} "
        f"bad={len(bad)} incomplete={result.incomplete}"
    )
    print(f"[check] MISSING_FRAME_COUNT={len(missing)}")
    return result


def _parse_weights(raw: str) -> list[tuple[str, Fraction]]:
    entries: list[tuple[str, Fraction]] = []
    seen: set[str] = set()
    for index, item in enumerate(raw.split(","), start=1):
        if ":" not in item:
            raise ToolError(f"权重项 #{index} 格式错误，应为 node:weight: {item!r}")
        name, value = (part.strip() for part in item.split(":", 1))
        if not name:
            raise ToolError(f"权重项 #{index} 的节点名为空")
        if name in seen:
            raise ToolError(f"节点名重复: {name}")
        seen.add(name)
        try:
            weight = Fraction(value)
        except (ValueError, ZeroDivisionError) as exc:
            raise ToolError(f"节点 {name} 的权重不是有效数字: {value!r}") from exc
        if weight < 0:
            raise ToolError(f"节点 {name} 的权重必须 >= 0")
        try:
            finite = math.isfinite(float(weight))
        except OverflowError:
            finite = False
        if not finite:
            raise ToolError(f"节点 {name} 的权重超出可表示范围: {value!r}")
        entries.append((name, weight))

    if not entries:
        raise ToolError("--weights 不能为空")
    if sum((weight for _, weight in entries), Fraction(0)) <= 0:
        raise ToolError("--weights 至少需要一个正权重")
    return entries


def _json_number(value: Fraction) -> int | float:
    return value.numerator if value.denominator == 1 else float(value)


def build_split_plan(start: int, end: int, raw_weights: str) -> dict:
    """用最大余数法分配整数帧，保证连续、零重叠且总数精确。"""
    _validate_range(start, end)
    entries = _parse_weights(raw_weights)
    total = end - start + 1
    weight_sum = sum((weight for _, weight in entries), Fraction(0))
    exact = [Fraction(total) * weight / weight_sum for _, weight in entries]
    counts = [value.numerator // value.denominator for value in exact]
    remaining = total - sum(counts)
    priority = sorted(
        range(len(entries)),
        key=lambda i: (exact[i] - counts[i], -i),
        reverse=True,
    )
    for index in priority[:remaining]:
        counts[index] += 1

    assignments = []
    cursor = start
    for (name, weight), count in zip(entries, counts):
        last = cursor + count - 1
        assignments.append(
            {
                "node": name,
                "weight": _json_number(weight),
                "frame_count": count,
                "start": cursor if count else None,
                "end": last if count else None,
            }
        )
        if count:
            cursor = last + 1

    if cursor != end + 1 or sum(counts) != total:
        raise ToolError("内部错误：帧分配总数或边界不一致")
    return {
        "start": start,
        "end": end,
        "total_frames": total,
        "fps": film_spec.FPS,
        "frame_pattern": "frame_%04d.png",
        "assignments": assignments,
    }


def _run_ffmpeg(command: Sequence[str], capture: bool = False) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            list(command),
            check=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.PIPE if capture else None,
            text=True,
        )
    except FileNotFoundError as exc:
        raise ToolError(f"找不到 FFmpeg: {film_spec.FFMPEG_BIN}") from exc
    except subprocess.CalledProcessError as exc:
        if capture and exc.stderr:
            print(exc.stderr.rstrip(), file=sys.stderr)
        raise ToolError(f"FFmpeg 执行失败（退出码 {exc.returncode}）") from exc


@contextmanager
def _atomic_output(path: os.PathLike[str] | str) -> Iterator[Path]:
    """先写同目录临时文件，成功后才替换正式产物。"""
    output = Path(path).expanduser().resolve()
    if output.exists() and output.is_dir():
        raise ToolError(f"输出路径是目录: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(
        prefix=f".{output.name}.", suffix=output.suffix or ".tmp", dir=str(output.parent)
    )
    os.close(fd)
    temp_path = Path(temporary)
    try:
        yield temp_path
        os.chmod(temp_path, 0o644)
        os.replace(temp_path, output)
    finally:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass


def _probe_media(path: Path) -> MediaInfo:
    """通过 FFmpeg 自身的输入探测读取元数据，不依赖 ffprobe。"""
    try:
        process = subprocess.run(
            [film_spec.FFMPEG_BIN, "-hide_banner", "-nostdin", "-i", str(path)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except FileNotFoundError as exc:
        raise ToolError(f"找不到 FFmpeg: {film_spec.FFMPEG_BIN}") from exc
    if process.returncode not in (0, 1):
        raise ToolError(f"FFmpeg 元数据探测失败（退出码 {process.returncode}）")

    text = process.stderr
    info = MediaInfo()
    duration = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if duration:
        hours, minutes, seconds = (float(part) for part in duration.groups())
        info.duration = hours * 3600 + minutes * 60 + seconds

    for line in text.splitlines():
        if "Video:" in line:
            codec = re.search(r"Video:\s*([^,\s]+)", line)
            size = re.search(r"\b(\d{2,5})x(\d{2,5})\b", line)
            fps = re.search(r"\b(\d+(?:\.\d+)?)\s+fps\b", line)
            if codec:
                info.video_codec = codec.group(1).lower()
            if size:
                info.width, info.height = (int(value) for value in size.groups())
            if fps:
                info.fps = float(fps.group(1))
        elif "Audio:" in line:
            codec = re.search(r"Audio:\s*([^,\s]+)", line)
            rate = re.search(r"\b(\d+)\s+Hz\b", line)
            channels = re.search(r"\b(\d+)\s+channels\b", line)
            if codec:
                info.audio_codec = codec.group(1).lower()
            if rate:
                info.sample_rate = int(rate.group(1))
            if channels:
                info.channels = int(channels.group(1))
            elif re.search(r"\bstereo\b", line):
                info.channels = 2
            elif re.search(r"\bmono\b", line):
                info.channels = 1

    if info.duration is None or info.width is None or info.height is None:
        raise ToolError("无法从 FFmpeg 输出读取时长或分辨率")
    return info


def mux_film(frames_dir: os.PathLike[str] | str, audio: os.PathLike[str] | str,
             out: os.PathLike[str] | str, fps: float = film_spec.FPS) -> int:
    if not math.isfinite(fps) or fps <= 0:
        raise ToolError("--fps 必须为有限正数")
    directory = Path(frames_dir).expanduser().resolve()
    audio_path = Path(audio).expanduser().resolve()

    result = check_frames(directory)
    if result.incomplete:
        print(
            f"[mux] 拒绝封装：仍有 {result.incomplete} 帧缺失或损坏",
            file=sys.stderr,
        )
        return 1
    if not audio_path.is_file():
        raise ToolError(f"音频文件不存在或不是普通文件: {audio_path}")

    expected_duration = result.total / fps
    print(
        f"[mux] 开始封装 {result.total} 帧 / {fps:g} fps / "
        f"{expected_duration:.3f}s -> {out}",
        flush=True,
    )
    pattern = directory / "frame_%04d.png"
    with _atomic_output(out) as temporary:
        command = [
            film_spec.FFMPEG_BIN,
            "-hide_banner",
            "-nostdin",
            "-y",
            "-framerate", str(fps),
            "-start_number", str(film_spec.FRAME_START),
            "-i", str(pattern),
            "-i", str(audio_path),
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c:v", "libx264",
            "-preset", "slow",
            "-crf", "19",
            "-maxrate", "16M",
            "-bufsize", "32M",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            "-c:a", "aac",
            "-b:a", "192k",
            "-ar", "48000",
            "-ac", "2",
            "-shortest",
            "-f", "mp4",
            str(temporary),
        ]
        _run_ffmpeg(command)
        output = Path(out).expanduser().resolve()
        info = _probe_media(temporary)
        size = temporary.stat().st_size

    resolution_ok = (
        info.width == film_spec.RENDER_CFG["res_x"]
        and info.height == film_spec.RENDER_CFG["res_y"]
    )
    duration_tolerance = max(0.1, 1.0 / fps)
    duration_ok = (
        info.duration is not None
        and abs(info.duration - expected_duration) <= duration_tolerance
    )
    video_ok = (
        info.video_codec == "h264"
        and info.fps is not None
        and abs(info.fps - fps) <= 0.01
    )
    audio_ok = (
        info.audio_codec == "aac"
        and info.sample_rate == 48000
        and info.channels == 2
    )

    print(f"[mux] OUTPUT: {output}")
    print(f"[mux] SIZE: {size} bytes ({size / (1024 * 1024):.2f} MiB)")
    print(
        f"[mux] DURATION: {info.duration:.3f}s / 预期 {expected_duration:.3f}s "
        f"-> {'PASS' if duration_ok else 'FAIL'}"
    )
    print(
        f"[mux] RESOLUTION: {info.width}x{info.height} / 预期 "
        f"{film_spec.RENDER_CFG['res_x']}x{film_spec.RENDER_CFG['res_y']} "
        f"-> {'PASS' if resolution_ok else 'FAIL'}"
    )
    print(
        f"[mux] VIDEO: codec={info.video_codec} "
        f"fps={format(info.fps, 'g') if info.fps is not None else 'unknown'} "
        f"-> {'PASS' if video_ok else 'FAIL'}"
    )
    print(
        f"[mux] AUDIO: codec={info.audio_codec} sample_rate={info.sample_rate} "
        f"channels={info.channels} -> {'PASS' if audio_ok else 'FAIL'}"
    )
    if not all((resolution_ok, duration_ok, video_ok, audio_ok)):
        print("[mux] QA 校验失败", file=sys.stderr)
        return 1
    print("[mux] QA PASS")
    return 0


def _png_dimensions(path: Path) -> tuple[int, int]:
    try:
        with path.open("rb") as handle:
            header = handle.read(24)
    except OSError as exc:
        raise ToolError(f"无法读取 PNG: {path}: {exc}") from exc
    if (
        len(header) != 24
        or header[:8] != b"\x89PNG\r\n\x1a\n"
        or header[12:16] != b"IHDR"
    ):
        raise ToolError(f"不是有效 PNG 文件: {path}")
    return struct.unpack(">II", header[16:24])


def qa_sheet(frames_dir: os.PathLike[str] | str,
             out: os.PathLike[str] | str) -> int:
    directory = Path(frames_dir).expanduser().resolve()
    if not directory.is_dir():
        raise ToolError(f"帧目录不存在或不是目录: {directory}")
    storyboard = list(film_spec.STORYBOARD_FRAMES)
    if len(storyboard) != 8:
        raise ToolError(f"STORYBOARD_FRAMES 必须恰好包含 8 帧，当前为 {len(storyboard)}")

    inputs: list[Path] = []
    expected_size = (film_spec.RENDER_CFG["res_x"], film_spec.RENDER_CFG["res_y"])
    print("[qa-sheet] 故事板帧:")
    for frame, label in storyboard:
        path = _frame_path(directory, int(frame))
        if not path.is_file():
            raise ToolError(f"缺少故事板帧: {path}")
        size = _png_dimensions(path)
        if size != expected_size:
            raise ToolError(
                f"{path.name} 分辨率为 {size[0]}x{size[1]}，"
                f"预期 {expected_size[0]}x{expected_size[1]}"
            )
        inputs.append(path)
        print(f"  frame_{int(frame):04d}.png  {label}  {size[0]}x{size[1]}")

    # 每格 640x360，4x2 无间隙拼为 2560x720；直接缩放避免超大中间帧。
    tile_width, tile_height = 640, 360
    filters = []
    for index in range(len(inputs)):
        filters.append(
            f"[{index}:v]scale={tile_width}:{tile_height}:flags=lanczos,"
            f"setsar=1,format=rgb24[v{index}]"
        )
    concat_inputs = "".join(f"[v{index}]" for index in range(len(inputs)))
    filters.append(f"{concat_inputs}concat=n={len(inputs)}:v=1:a=0[sequence]")
    filters.append("[sequence]tile=4x2:padding=0:margin=0[qa]")
    filter_complex = ";".join(filters)

    with _atomic_output(out) as temporary:
        command = [film_spec.FFMPEG_BIN, "-hide_banner", "-nostdin", "-y"]
        for path in inputs:
            command.extend(["-i", str(path)])
        command.extend(
            [
                "-filter_complex_threads", "1",
                "-filter_complex", filter_complex,
                "-map", "[qa]",
                "-an",
                "-frames:v", "1",
                "-c:v", "png",
                "-threads", "1",
                "-update", "1",
                "-f", "image2",
                str(temporary),
            ]
        )
        _run_ffmpeg(command)
        actual_size = _png_dimensions(temporary)
        file_size = temporary.stat().st_size
        output = Path(out).expanduser().resolve()

    expected_sheet_size = (tile_width * 4, tile_height * 2)
    ok = actual_size == expected_sheet_size
    print(f"[qa-sheet] OUTPUT: {output}")
    print(f"[qa-sheet] SIZE: {file_size} bytes ({file_size / (1024 * 1024):.2f} MiB)")
    print(
        f"[qa-sheet] RESOLUTION: {actual_size[0]}x{actual_size[1]} / 预期 "
        f"{expected_sheet_size[0]}x{expected_sheet_size[1]} "
        f"-> {'PASS' if ok else 'FAIL'}"
    )
    if not ok:
        print("[qa-sheet] QA 校验失败", file=sys.stderr)
        return 1
    print("[qa-sheet] QA PASS")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="STEP-FARM-08 分布式渲染帧校验、分配、封装与 QA 拼图"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    check_parser = subparsers.add_parser("check", help="检查帧序列缺失与小文件")
    check_parser.add_argument("--frames-dir", required=True, help="PNG 帧目录")
    check_parser.add_argument("--start", type=int, default=film_spec.FRAME_START)
    check_parser.add_argument("--end", type=int, default=film_spec.FRAME_END)
    check_parser.add_argument("--min-bytes", type=int, default=DEFAULT_MIN_BYTES)

    split_parser = subparsers.add_parser("split-plan", help="按权重输出精确帧段 JSON")
    split_parser.add_argument("--start", type=int, default=film_spec.FRAME_START)
    split_parser.add_argument("--end", type=int, default=film_spec.FRAME_END)
    split_parser.add_argument(
        "--weights", required=True, help="逗号分隔的 node:weight，例如 win5070ti:65,mac:20,colab:15"
    )

    mux_parser = subparsers.add_parser("mux", help="校验全部帧并封装 H.264/AAC 成片")
    mux_parser.add_argument("--frames-dir", required=True)
    mux_parser.add_argument("--audio", required=True)
    mux_parser.add_argument("--out", required=True)
    mux_parser.add_argument("--fps", type=float, default=film_spec.FPS)

    qa_parser = subparsers.add_parser("qa-sheet", help="用 8 个故事板帧生成 4x2 QA 拼图")
    qa_parser.add_argument("--frames-dir", required=True)
    qa_parser.add_argument("--out", required=True)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            result = check_frames(
                args.frames_dir, args.start, args.end, args.min_bytes
            )
            return 0 if result.incomplete == 0 else 1
        if args.command == "split-plan":
            plan = build_split_plan(args.start, args.end, args.weights)
            print(json.dumps(plan, ensure_ascii=False, indent=2))
            return 0
        if args.command == "mux":
            return mux_film(args.frames_dir, args.audio, args.out, args.fps)
        if args.command == "qa-sheet":
            return qa_sheet(args.frames_dir, args.out)
    except ToolError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n已中断", file=sys.stderr)
        return 130
    parser.error(f"未知子命令: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
