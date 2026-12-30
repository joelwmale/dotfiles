"""Read a small, fail-closed .dev.yml without running project code."""

from pathlib import Path
import re


def permits_child(values, directory, root):
    """An explicit projects list only permits direct, real Git checkouts."""
    if not values or values[0] != "projects:" or len(values) < 2:
        return False
    children = []
    for item in values[1:]:
        match = re.fullmatch(r"- +([A-Za-z0-9_][A-Za-z0-9_.-]*)", item)
        if not match:
            return False
        children.append(match[1])
    relative = root.relative_to(directory)
    if not relative.parts or relative.parts[0] not in children:
        return False
    checkout = directory / relative.parts[0]
    return not checkout.is_symlink() and (checkout / ".git").exists()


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
        if permits_child(values, directory, root):
            continue
        if len(values) != 1 or not re.fullmatch(
            r"local_only\s*:\s*false", values[0], re.I
        ):
            return True
    return False
