import sys
from pathlib import Path

# Add backend directory to sys.path so 'app' is always importable regardless of runner or cwd
backend_dir = str(Path(__file__).resolve().parent)
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)
