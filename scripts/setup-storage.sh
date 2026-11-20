#!/usr/bin/env bash
# One-time setup of the local Garage storage node: layout, bucket and access key.
# Safe to re-run. Reads S3_BUCKET, S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY from backend/.env.
# Run from the project root in Git Bash:  bash scripts/setup-storage.sh
set -euo pipefail
cd "$(dirname "$0")/.."
# Git Bash on Windows would rewrite "/garage" into a Windows path; turn that off.
export MSYS_NO_PATHCONV=1

env_value() { grep -E "^$1=" backend/.env | cut -d= -f2- | tr -d '\r'; }
BUCKET=$(env_value S3_BUCKET)
KEY_ID=$(env_value S3_ACCESS_KEY_ID)
SECRET=$(env_value S3_SECRET_ACCESS_KEY)

garage() { docker compose exec -T storage /garage "$@"; }

# 1. Give the single node a storage role (only needed once).
if garage layout show 2>/dev/null | grep -q "No nodes currently have a role"; then
  NODE_ID=$(garage node id -q | cut -d@ -f1)
  garage layout assign -z dc1 -c 1G "$NODE_ID"
  garage layout apply --version 1
fi

# 2. Bucket.
garage bucket info "$BUCKET" >/dev/null 2>&1 || garage bucket create "$BUCKET"

# 3. Access key with the id/secret from backend/.env, allowed on the bucket.
garage key info "$KEY_ID" >/dev/null 2>&1 || garage key import --yes -n chat-app "$KEY_ID" "$SECRET"
garage bucket allow --read --write --owner "$BUCKET" --key "$KEY_ID"

echo "Storage ready: bucket '$BUCKET'."
