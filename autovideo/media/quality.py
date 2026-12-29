"""Optional FFmpeg diagnostics for black and frozen video intervals.

These checks are intentionally report-only: a static scene or fade to black can
be editorially intentional, so they must never block a publish by themselves.
"""
import re
import shutil
import subprocess


_BLACK = re.compile(
    r"black_start:(?P<start>[\d.]+)\s+black_end:(?P<end>[\d.]+)"
)
_FREEZE = re.compile(
    r"freeze_start:(?P<start>[\d.]+)\s+freeze_end:(?P<end>[\d.]+)"
)


def _segments(stderr, pattern, kind):
    out = []
    for match in pattern.finditer(stderr or ""):
        try:
            start = float(match.group("start"))
            end = float(match.group("end"))
        except (TypeError, ValueError):
            continue
        if start >= 0 and end >= start:
            out.append({"kind": kind, "start": start, "end": end,
                        "duration": end - start})
    return out


def parse_diagnostics(stderr):
    """Parse FFmpeg blackdetect/freezedetect metadata into sorted intervals."""
    items = _segments(stderr, _BLACK, "black")
    items += _segments(stderr, _FREEZE, "freeze")
    return sorted(items, key=lambda item: (item["start"], item["kind"]))


def analyze_video(path, timeout=600):
    """Run non-blocking black/freeze diagnostics; never changes the media file."""
    if not shutil.which("ffmpeg"):
        return {"ok": False, "error": "ffmpeg is not installed",
                "black_segments": [], "freeze_segments": []}
    command = [
        "ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-v", "info",
        "-i", str(path), "-vf",
        "blackdetect=d=1:pix_th=0.10,freezedetect=n=-50dB:d=2",
        "-an", "-f", "null", "-",
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True,
                                timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "diagnostic timed out",
                "black_segments": [], "freeze_segments": []}
    except OSError as exc:
        return {"ok": False, "error": str(exc)[:180],
                "black_segments": [], "freeze_segments": []}
    if result.returncode:
        return {"ok": False,
                "error": (result.stderr or "ffmpeg failed")[-500:],
                "black_segments": [], "freeze_segments": []}
    items = parse_diagnostics(result.stderr)
    return {
        "ok": True,
        "black_segments": [item for item in items if item["kind"] == "black"],
        "freeze_segments": [item for item in items if item["kind"] == "freeze"],
    }
