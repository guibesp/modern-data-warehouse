#!/bin/sh
# Run before every push: only the owner's identity, no agent trailers, no secrets, no local files.
set -eu
cd "$(git rev-parse --show-toplevel)"

owner="$(git config user.name) <$(git config user.email)>"
others=$(git log --format='%an <%ae>%n%cn <%ce>' | sort -u | grep -vxF "$owner" || true)
[ -z "$others" ] || { echo "unexpected identity in history: $others"; exit 1; }

if git log --format=%B | grep -iE '^(co-authored-by|generated with)'; then
  echo "unexpected trailer in history"; exit 1
fi

if git ls-files | grep -E '(^|/)(\.env|.*\.pem|.*\.key|credentials.*\.json)$'; then
  echo "local or secret files are tracked"; exit 1
fi

MSYS_NO_PATHCONV=1 docker run --rm -v "$(pwd -W 2>/dev/null || pwd):/repo:ro" \
  ghcr.io/gitleaks/gitleaks:v8.30.0 git /repo --no-banner --redact
echo "ready to push as $owner"
