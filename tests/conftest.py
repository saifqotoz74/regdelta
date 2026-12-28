import os
import tempfile

os.environ.setdefault("REGDELTA_DB", os.path.join(tempfile.mkdtemp(prefix="regdelta-test-"), "test.db"))
