from __future__ import annotations

import os
import subprocess
import sys


def main() -> None:
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)

    seed_flag = os.getenv("SEED_DEMO_ON_START", "true").strip().lower()
    if seed_flag in {"1", "true", "yes"}:
        subprocess.run([sys.executable, "-m", "app.db.seed_demo"], check=True)

    port = os.getenv("PORT", "8000").strip() or "8000"
    os.execvp(
        sys.executable,
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", port],
    )


if __name__ == "__main__":
    main()
