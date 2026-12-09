"""Write the committed API contract: packages/schema/openapi.json (run with `make gen`)."""

import json
import sys
from pathlib import Path

from careeros_api.main import app


def main() -> None:
    out = Path(sys.argv[1])
    out.write_text(json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
