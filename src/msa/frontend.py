"""判斷畫面需不需要重新編譯，需要時才編譯。"""

import shutil
import subprocess
from pathlib import Path

SOURCES = ("src", "public", "index.html", "package.json", "package-lock.json", "vite.config.ts")


class FrontendError(RuntimeError):
    """畫面無法編譯，訊息直接顯示給使用者。"""


def _newest(paths: list[Path]) -> float:
    return max((p.stat().st_mtime for p in paths if p.is_file()), default=0.0)


def needs_build(frontend: Path) -> bool:
    built = frontend / "dist" / "index.html"
    if not built.is_file():
        return True
    files: list[Path] = []
    for name in SOURCES:
        path = frontend / name
        files.extend(path.rglob("*") if path.is_dir() else [path])
    return _newest(files) > built.stat().st_mtime


def needs_install(frontend: Path) -> bool:
    marker = frontend / "node_modules" / ".package-lock.json"
    lock = frontend / "package-lock.json"
    return not marker.is_file() or lock.stat().st_mtime > marker.stat().st_mtime


def ensure_built(frontend: Path) -> Path:
    if needs_build(frontend):
        npm = shutil.which("npm")
        if npm is None:
            raise FrontendError("找不到 npm。請先安裝 Node.js 20.19 以上版本。")
        steps = [[npm, "run", "build"]]
        if needs_install(frontend):
            steps.insert(0, [npm, "ci", "--no-audit", "--no-fund"])
        for step in steps:
            if subprocess.run(step, cwd=frontend, check=False).returncode != 0:
                raise FrontendError(f"畫面編譯失敗：npm {' '.join(step[1:])}")
    return frontend / "dist"
