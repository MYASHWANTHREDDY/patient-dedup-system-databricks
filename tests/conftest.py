import os
import sys

# Without this, Spark's executor subprocess can pick up an unrelated system Python (seen
# locally with macOS CommandLineTools' Python 3.9) instead of the venv running pytest,
# causing import-time errors in unrelated code deep inside pyspark.sql.types.
os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)
