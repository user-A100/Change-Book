import os
import tempfile

os.environ["LINGQIANBU_DATA_DIR"] = tempfile.mkdtemp(prefix="lingqianbu-test-")
