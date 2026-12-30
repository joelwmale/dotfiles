"""Choose a preview database and leave failures where the hooks can report them."""

import json
import re
import subprocess as sp
from pathlib import Path
from xml.etree import ElementTree

SOCKET = "/var/run/mysqld/mysqld.sock"


def tests_on_mysql(root):
    for name in ("phpunit.xml", "phpunit.xml.dist"):
        if (root / name).is_file():
            try:
                rows = ElementTree.parse(root / name).iterfind("./php/*")
            except ElementTree.ParseError:
                return False
            return any(
                r.get("name") == "DB_CONNECTION" and r.get("value") == "mysql"
                for r in rows
            )
    return False


def schema(project, name):
    return re.sub("[^a-z0-9]", "_", project)[:32] + "_preview_" + name[-12:]


def create(name, user):
    """Return an error message, or None once the schema exists."""
    if not re.fullmatch("[a-z0-9_]{1,64}", name):
        return "Invalid schema name"
    made = sp.run(
        ["mysql", "-u" + user, "-e"]
        + [f"CREATE DATABASE IF NOT EXISTS `{name}` CHARACTER SET utf8mb4"],
        capture_output=True,
        text=True,
    )
    return made.stderr.strip() or "mysql failed" if made.returncode else None


def mysql_lines(name, user):
    return (
        f"DB_CONNECTION=mysql\nDB_HOST=localhost\nDB_SOCKET={SOCKET}\n"
        f"DB_USERNAME={user}\nDB_DATABASE={name}"
    )


def to_mysql(env, name, user):
    """Swap the generated SQLite settings for MySQL and keep every other line."""
    kept = [x for x in env.splitlines() if not x.startswith("DB_")]
    return "\n".join([*kept, mysql_lines(name, user), ""])


def record_problem(file, root, message, log):
    tail = log.read_text(errors="replace")[-20000:] if log.is_file() else ""
    lines = [
        x.rstrip()
        for x in re.sub(r"\x1b\[[0-9;]*m", "", tail).splitlines()
        if x.strip()
    ]
    common = sp.run(
        ["git", "-C", root, "rev-parse", "--path-format=absolute", "--git-common-dir"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    wrong = [x for x in lines if re.search(r"exception|error|fail|denied", x, re.I)]
    data = dict(
        root=str(root),
        common=common,
        message=message,
        lines=[x.strip()[:300] for x in (wrong or lines)[-6:]],
    )
    temporary = Path(str(file) + ".tmp")
    temporary.write_text(json.dumps(data))
    temporary.replace(file)
