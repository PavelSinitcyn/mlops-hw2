"""Install the verified model from the image to the shared PVC just once."""
import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

source = Path("/app/iris.json").read_bytes()
target = Path(os.environ["MODEL_PATH"])
target.parent.mkdir(parents=True, exist_ok=True)
if target.exists():
    if target.read_bytes() != source:
        raise RuntimeError(f"Different model already exists at {target}")
    print("Reusing", target)
else:
    with NamedTemporaryFile(dir=target.parent, delete=False) as temp:
        temp.write(source)
        os.fchmod(temp.fileno(), 0o644)
    os.replace(temp.name, target)
print(target, "sha256", hashlib.sha256(source).hexdigest())
