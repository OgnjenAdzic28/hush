"""Exercise MCP discovery without calling any desktop tools."""
import json
import os
from pathlib import Path
import subprocess
import sys

request = "\n".join(json.dumps({"jsonrpc": "2.0", **message}) for message in [
    {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26",
     "capabilities": {}, "clientInfo": {"name": "Hush packaging test", "version": "1"}}},
    {"method": "notifications/initialized"},
    {"id": 2, "method": "tools/list"},
]) + "\n"
folder = Path(sys.argv[1]).resolve()
manifest = json.loads((folder / "manifest.json").read_text())
config = manifest["server"]["mcp_config"]
command = config["command"].replace("${__dirname}", str(folder))
assert Path(command) == folder / "server/hush"
assert config["args"] == ["mcp"]
names = None
for binary in [command, *sys.argv[2:]]:
    result = subprocess.run([binary, *config["args"]], input=request, text=True,
                            stdout=subprocess.PIPE, check=True, timeout=15,
                            env=dict(os.environ, HUSH_NO_DAEMON="1"))
    replies = {r["id"]: r["result"] for r in map(json.loads, result.stdout.splitlines())}
    assert replies[1]["serverInfo"]["version"] == manifest["version"]
    tools = sorted(tool["name"] for tool in replies[2]["tools"])
    assert {"observe", "act"} <= set(tools)
    assert names is None or names == tools
    names = tools
    print(Path(binary).name, manifest["version"], tools)
