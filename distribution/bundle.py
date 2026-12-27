"""Build the same MCPB on macOS and Linux from the reviewed Mac release."""
import hashlib
import json
from pathlib import Path
import sys
import tarfile
import zipfile

here = Path(__file__).resolve().parent
manifest = (here / "manifest.json").read_bytes()
icon = here / "icon.png"
version = json.loads(manifest)["version"]
registry = json.loads((here / "server.json").read_text())
if version != registry["version"]:
    sys.exit("Registry and manifest versions differ")
archive = Path(sys.argv[1])

with tarfile.open(archive) as source:
    binary = source.extractfile("hush").read()

# Fixed metadata keeps the registry digest reproducible across build machines.
output = Path(sys.argv[2])
with zipfile.ZipFile(output, "w") as bundle:
    for name, data, mode in [
        ("manifest.json", manifest, 0o100644),
        (icon.name, icon.read_bytes(), 0o100644),
        ("LICENSE", (here.parent / "LICENSE").read_bytes(), 0o100644),
        ("server/hush", binary, 0o100755),
    ]:
        entry = zipfile.ZipInfo(name)
        entry.create_system = 3
        entry.external_attr = mode << 16
        bundle.writestr(entry, data)

digest = hashlib.sha256(output.read_bytes()).hexdigest()
print(digest, output)
if digest != registry["packages"][0]["fileSha256"]:
    sys.exit("Bundle differs from the registry checksum. Check the input release and manifest.")
