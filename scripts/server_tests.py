#!/usr/bin/env python3
"""The server's tests in several processes at once, each with a part of the files and a database of its own.

    server_tests.py [pytest arguments]     from server/, in its environment; TEST_PROCESSES=3 by default

Most tests wait for something, so three processes are busy where one is idle most of the time. On SQLite every
process has its own file anyway. With ``THINGPRISM_TEST_DATABASE_URL`` each gets a database next to that one,
``<name>_1`` and so on, made anew. What a process prints is shown when it has ended, all of it when a test
failed. The others go on until they are done, then this fails, too.
"""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from sqlalchemy import create_engine, make_url, text

SERVER = Path(__file__).resolve().parent.parent / "server"
URL = "THINGPRISM_TEST_DATABASE_URL"


def own_database(url: str, number: int) -> str:
    name = f"{make_url(url).database}_{number}"
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    engine.dispose()
    return make_url(url).set(database=name).render_as_string(hide_password=False)


def main(arguments: list[str]) -> int:
    count = int(os.environ.get("TEST_PROCESSES", "3"))
    # Every third file: closer to equal times than parts of equal size, as the slow ones have similar names.
    files = sorted(str(path.relative_to(SERVER)) for path in SERVER.glob("tests/test_*.py"))
    url, running = os.environ.get(URL), {}
    for number in range(1, count + 1):
        environment = os.environ | ({URL: own_database(url, number)} if url else {})
        command = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *arguments]
        output = tempfile.TemporaryFile()  # noqa: SIM115 - it is open for as long as the process
        process = subprocess.Popen(
            [*command, *files[number - 1 :: count]],
            cwd=SERVER,
            env=environment,
            stdout=output,
            stderr=subprocess.STDOUT,
        )
        running[number] = (process, output)
    failed, started = [], time.monotonic()
    try:
        while running:
            time.sleep(0.2)
            for number, (process, output) in list(running.items()):
                if process.poll() is None:
                    continue
                del running[number]
                output.seek(0)
                said = output.read().decode(errors="replace").rstrip()
                print(f"== part {number} of {count}, after {time.monotonic() - started:.0f} s", flush=True)
                print(said if process.returncode else said.splitlines()[-1], flush=True)
                if process.returncode:
                    failed.append(number)
    finally:
        for process, _ in running.values():
            process.terminate()
    if failed:
        print(f"failed: part {', '.join(map(str, sorted(failed)))} of {count}, see above", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
