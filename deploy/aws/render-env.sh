#!/usr/bin/env bash
# Writes the backend's environment file from Parameter Store:
#   /tripwise/prod/env/NAME -> NAME=value
# Values never reach stdout, a command line, or a log. An empty path gives an empty file, which is
# the normal state of the sample-mode stack.
set -euo pipefail
# shellcheck source=deploy/aws/common.sh
. "$(dirname "${BASH_SOURCE[0]}")/common.sh"

aws ssm get-parameters-by-path --path "${TRIPWISE_PARAMETER_PATH:-/tripwise/prod}/env/" \
  --with-decryption --output json |
  python3 -c '
import json, os, re, sys
lines = []
for p in json.load(sys.stdin)["Parameters"]:
    name, value = p["Name"].rsplit("/", 1)[1], p["Value"]
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*", name):
        sys.exit(f"parameter {name!r} is not an environment variable name")
    if not value.strip() or re.search(r"[\r\n\x00\x27]", value):
        sys.exit(f"parameter {name} is empty or has a line break or single quote")
    # Single quotes: Compose takes the value literally, so $ and # in a key are safe.
    lines.append(f"{name}=\x27{value}\x27\n")
tmp = sys.argv[1] + ".tmp"
fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    f.writelines(sorted(lines))
os.replace(tmp, sys.argv[1])
' "$STATE_DIR/app.env"

# The public edge's settings (/tripwise/prod/edge/NAME -> NAME=value), kept apart from the
# backend's environment: the backend never sees the origin secret. No parameters, no file.
aws ssm get-parameters-by-path --path "${TRIPWISE_PARAMETER_PATH:-/tripwise/prod}/edge/" \
  --with-decryption --output json |
  python3 -c '
import json, os, re, sys
values = {}
for p in json.load(sys.stdin)["Parameters"]:
    name, value = p["Name"].rsplit("/", 1)[1], p["Value"]
    if name in {"DOMAIN", "HOSTED_ZONE_ID", "ORIGIN_SECRET", "ACME_EMAIL"}:
        if not re.fullmatch(r"[A-Za-z0-9@._+-]+", value):
            sys.exit(f"edge parameter {name} has characters it should not")
        values[name] = value
path = sys.argv[1]
if len(values) < 4:
    if os.path.exists(path):
        os.remove(path)
    sys.exit(0)
tmp = path + ".tmp"
fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    f.writelines(f"{k}={v}\n" for k, v in sorted(values.items()))
os.replace(tmp, path)
' "$STATE_DIR/edge.env"
