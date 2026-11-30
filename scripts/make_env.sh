#!/usr/bin/env sh
# Writes .env from .env.example with fresh random values for the two secrets.
# CI runs this in every job. You can use it too on a fresh clone:
#   sh scripts/make_env.sh        (refuses to overwrite an existing .env)
set -eu

cd "$(dirname "$0")/.."

if [ -e .env ] && [ "${1:-}" != "--force" ]; then
  echo ".env already exists. Use --force to overwrite it." >&2
  exit 1
fi

secret() {
  python3 -c "import secrets; print(secrets.token_urlsafe(50))"
}

# token_urlsafe only uses A-Z a-z 0-9 - _, so it is safe inside the sed expression.
sed -e "s|^DJANGO_SECRET_KEY=.*|DJANGO_SECRET_KEY=$(secret)|" \
    -e "s|^AI_SERVICE_TOKEN=.*|AI_SERVICE_TOKEN=$(secret)|" \
    .env.example > .env

echo "Wrote .env with new DJANGO_SECRET_KEY and AI_SERVICE_TOKEN."
