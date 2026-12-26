"""Migrate unsettled LLM-GOD V10 rows to spread-v1 and print one-line JSON."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import llm_god as god
import llm_god_v10 as v10


def main():
    with god.connection() as db:
        changed = v10.reselect_pending(db)
    print(json.dumps({'changed': changed}))


if __name__ == '__main__':
    main()
