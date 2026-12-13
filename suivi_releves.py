"""Journal des collectes et verrou partagé entre leurs points d’entrée."""

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile


JOURNAL = "suivi-releves.js"
PREFIX = "window.UchiSuiviReleves = "


@contextmanager
def collecte_exclusive(directory):
    with (directory / ".actualisation.lock").open("a") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


def atomic_write(path, data):
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def lire_journal(directory):
    try:
        contents = (directory / JOURNAL).read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return {}
    if not contents.startswith(PREFIX) or not contents.endswith(";"):
        raise ValueError("Format du suivi des relevés inattendu.")
    journal = json.loads(contents[len(PREFIX):-1])
    if not isinstance(journal, dict):
        raise ValueError("Journal des relevés illisible.")
    return journal


def consigner(directory, source, error=None, warning=None):
    at = datetime.now(timezone.utc).isoformat()
    try:
        journal = lire_journal(directory)
        if error is None:
            journal[source] = {"successAt": at}
            if warning:
                journal[source]["warning"] = " ".join(str(warning).split())[:300]
        else:
            detail = " ".join(str(error).split())[:300]
            journal.setdefault(source, {})["failure"] = {"at": at, "detail": detail}
        contents = PREFIX + json.dumps(journal, ensure_ascii=True) + ";\n"
        atomic_write(directory / JOURNAL, contents.encode())
        return True
    except (OSError, ValueError, TypeError) as journal_error:
        print(f"Suivi du relevé {source} indisponible. {journal_error}", file=sys.stderr)
        return False
