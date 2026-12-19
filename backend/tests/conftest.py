import os
import sys
from pathlib import Path

# Make `pala` and `handlers` importable the same way Lambda does (asset root on sys.path).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# boto3 clients are created at import time; they need a region but make no calls in tests.
# Dummy credentials keep tests offline and away from the developer's real AWS login.
os.environ["AWS_DEFAULT_REGION"] = "us-east-1"
os.environ["AWS_ACCESS_KEY_ID"] = "testing"
os.environ["AWS_SECRET_ACCESS_KEY"] = "testing"
os.environ.pop("AWS_PROFILE", None)
os.environ.setdefault("MEDIA_BUCKET", "test-bucket")
os.environ.setdefault("DATA_TABLE", "test-table")
