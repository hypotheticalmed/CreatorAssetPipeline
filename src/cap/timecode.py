from __future__ import annotations


def hms_to_sec(tc: str) -> int:
    parts = [int(x) for x in tc.replace(";", ":").split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def sec_to_hms(s: float) -> str:
    s = int(round(s))
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"


def sec_to_srt(s: float) -> str:
    ms = int(round((s - int(s)) * 1000))
    s = int(s)
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d},{ms:03d}"


def frames_to_tc(frames: int, fps: int) -> str:
    s, f = divmod(int(frames), fps)
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}:{f:02d}"


def tc_to_frames(tc: str, fps: int) -> int:
    h, m, s, f = (int(x) for x in tc.replace(";", ":").split(":"))
    return ((h * 3600 + m * 60 + s) * fps) + f
