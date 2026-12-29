"""Read a small, fail-closed .dev.yml without running project code."""

from pathlib import Path
import re


def local_only(path):
    root = Path(path).resolve()
    for directory in (root, *root.parents):
        if directory in (Path.home(), Path.home() / "Code", Path("/")):
            break
        config = directory / ".dev.yml"
        try:
            if config.is_symlink():
                return True
            stat = config.stat()
            if not config.is_file() or stat.st_size > 4096:
                return True
            lines = [
                line.partition("#")[0].strip()
                for line in config.read_text(encoding="utf-8-sig").splitlines()
            ]
        except FileNotFoundError:
            continue
        except (OSError, UnicodeError):
            return True
        values = [line for line in lines if line and line not in ("---", "...")]
        if len(values) != 1 or not re.fullmatch(
            r"local_only\s*:\s*false", values[0], re.I
        ):
            return True
    return False
