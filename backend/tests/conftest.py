"""Point tests at a throwaway SQLite database before any trajectory module creates its engine."""

import os
import tempfile

os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{tempfile.mkdtemp(prefix='trajectory-test-')}/test.db"
