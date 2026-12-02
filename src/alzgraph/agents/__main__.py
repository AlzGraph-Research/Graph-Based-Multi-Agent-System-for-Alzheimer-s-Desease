import sys

from alzgraph.agents.run import main

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
raise SystemExit(main())
