"""Run the same skill bundle as a ZIP application or an unpacked folder."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).absolute().parent / "scripts"))
from verify import main

raise SystemExit(main())
