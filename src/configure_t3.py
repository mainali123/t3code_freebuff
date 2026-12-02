#!/usr/bin/env python3
"""Add (or remove) the Freebuff agent and its usage source in T3 Code's settings.json.

usage: configure_t3.py install <launcher-path> [port]
       configure_t3.py uninstall
"""
import json, os, shutil, sys, time

INSTANCE_ID = "acpLocal_freebuff"
SOURCE_ID = "freebuff"

def settings_path():
    home = os.environ.get("T3_HOME") or os.path.expanduser("~/.t3")
    return os.path.join(home, "userdata", "settings.json")

def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("install", "uninstall"):
        sys.exit(__doc__)
    path = settings_path()
    if not os.path.exists(path):
        sys.exit(f"T3 Code settings not found at {path}. Open T3 Code once (or set T3_HOME) and re-run.")
    with open(path) as f:
        data = json.load(f)
    backup = f"{path}.bak-freebuff-{time.strftime('%Y%m%d-%H%M%S')}"
    shutil.copy2(path, backup)

    instances = data.setdefault("providerInstances", {})
    sources = data.setdefault("usageLimitSources", {})
    if sys.argv[1] == "install":
        launcher = os.path.abspath(sys.argv[2])
        port = sys.argv[3] if len(sys.argv) > 3 else "47831"
        instances[INSTANCE_ID] = {
            "driver": "acpRegistry",
            "displayName": "Freebuff",
            "enabled": True,
            "config": {"source": "local", "commandPath": launcher, "commandArgs": []},
        }
        sources[SOURCE_ID] = {"kind": "http", "label": "Freebuff", "url": f"http://127.0.0.1:{port}/",
                              "managementKey": "", "enabled": True}
        action = "Added"
    else:
        instances.pop(INSTANCE_ID, None)
        sources.pop(SOURCE_ID, None)
        if not sources:
            data.pop("usageLimitSources", None)
        action = "Removed"

    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)
    print(f"{action} Freebuff in {path} (backup: {backup})")

if __name__ == "__main__":
    main()
