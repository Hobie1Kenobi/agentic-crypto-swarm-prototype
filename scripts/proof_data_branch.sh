#!/usr/bin/env bash
# Publish docs/proof/proof.json on the proof-data branch, or copy that
# branch's snapshot into the current worktree.
#
# MCPize rebuilds every push to the default branch and does not document
# path filters or skip markers. proof-data is not that branch.
#
#   scripts/proof_data_branch.sh overlay
#   scripts/proof_data_branch.sh publish
set -euo pipefail

BRANCH="proof-data"
REL="docs/proof/proof.json"
MODE="${1:-}"

if [[ "$MODE" != "overlay" && "$MODE" != "publish" ]]; then
  echo "usage: $0 overlay|publish" >&2
  exit 2
fi

ROOT="$(git rev-parse --show-toplevel)"
cd "$ROOT"
SNAP="$ROOT/$REL"

if ! git remote get-url origin >/dev/null 2>&1; then
  echo "origin remote is required" >&2
  exit 1
fi

fetch_proof_data() {
  git fetch --depth=1 origin "$BRANCH"
}

if [[ "$MODE" == "overlay" ]]; then
  if ! git ls-remote --exit-code --heads origin "$BRANCH" >/dev/null 2>&1; then
    echo "proof-data does not exist yet; keeping $REL from this checkout"
    exit 0
  fi
  fetch_proof_data
  mkdir -p "$(dirname "$SNAP")"
  git show "FETCH_HEAD:$REL" > "$SNAP"
  echo "Overlaid $REL from origin/$BRANCH"
  exit 0
fi

if [[ ! -s "$SNAP" ]]; then
  echo "missing snapshot: $SNAP" >&2
  exit 1
fi

if git ls-remote --exit-code --heads origin "$BRANCH" >/dev/null 2>&1; then
  fetch_proof_data
  if git show "FETCH_HEAD:$REL" | cmp -s - "$SNAP"; then
    echo "No proof.json changes"
    exit 0
  fi
  WT="$(mktemp -d)"
  cleanup() { git worktree remove --force "$WT" >/dev/null 2>&1 || true; }
  trap cleanup EXIT
  git worktree add --detach "$WT" FETCH_HEAD
else
  WT="$(mktemp -d)"
  cleanup() { git worktree remove --force "$WT" >/dev/null 2>&1 || true; }
  trap cleanup EXIT
  git worktree add --detach "$WT" HEAD
  git -C "$WT" checkout --orphan "$BRANCH"
  git -C "$WT" rm -rf . >/dev/null 2>&1 || true
fi

mkdir -p "$WT/docs/proof"
cp "$SNAP" "$WT/$REL"
cat > "$WT/README.md" << 'EOF'
# proof-data

On-chain settlement snapshot (`docs/proof/proof.json`) published by the
proof-refresh GitHub Action.

This branch is not the MCP server. Do not point MCPize or GitHub Pages at it.
GitHub Pages deploys the full `docs/` site from the Actions artifact; the public
file is https://www.agentic-swarm-marketplace.com/proof/proof.json
EOF

git -C "$WT" add -- "$REL" README.md
if git -C "$WT" diff --cached --quiet; then
  echo "No proof.json changes"
  exit 0
fi

git -C "$WT" \
  -c user.name="github-actions[bot]" \
  -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
  commit -m "chore: refresh proof.json snapshot"
git -C "$WT" push origin "HEAD:$BRANCH"
echo "Pushed $REL to origin/$BRANCH"
