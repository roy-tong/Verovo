#!/usr/bin/env python3
"""Fail before publishing to a PyPI project that does not exist yet.

PyPI returns `400 Non-user identities cannot create new projects` when a
trusted publisher points at a project name that has no pending publisher. This
preflight checks the project endpoint first, so a missing project is a named
blocker instead of a failed release artifact.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request


def check(project: str, *, timeout: float = 20.0) -> dict:
    url = "https://pypi.org/pypi/%s/json" % project
    request = urllib.request.Request(url, headers={"User-Agent": "verovo-release-gate"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {"project": project, "exists": False, "status": 404,
                    "message": "PyPI project does not exist; create it and add the "
                               "pending trusted publisher before enabling the gate"}
        raise SystemExit("PyPI lookup failed for %s: HTTP %s" % (project, exc.code))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise SystemExit("PyPI lookup failed for %s: %s" % (project, exc))
    version = str(((payload.get("info") or {}).get("version")) or "")
    return {"project": project, "exists": True, "status": 200, "version": version}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = check(args.project)
    print(json.dumps(result, ensure_ascii=False) if args.json
          else ("%s exists (latest %s)" % (args.project, result.get("version"))
                if result["exists"] else result["message"]))
    return 0 if result["exists"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
