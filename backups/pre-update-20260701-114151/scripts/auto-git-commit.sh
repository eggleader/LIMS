#!/usr/bin/env bash
# Auto-commit /data/LIMS when there are tracked changes (respects .gitignore).
set -euo pipefail

REPO="/data/LIMS"
export GIT_AUTHOR_NAME="${GIT_AUTHOR_NAME:-LIMS Auto Commit}"
export GIT_AUTHOR_EMAIL="${GIT_AUTHOR_EMAIL:-lims-auto@local}"
export GIT_COMMITTER_NAME="${GIT_COMMITTER_NAME:-$GIT_AUTHOR_NAME}"
export GIT_COMMITTER_EMAIL="${GIT_COMMITTER_EMAIL:-$GIT_AUTHOR_EMAIL}"

if [[ ! -d "${REPO}/.git" ]]; then
  exit 0
fi

cd "${REPO}"

if [[ -z "$(git status --porcelain 2>/dev/null)" ]]; then
  exit 0
fi

git add -A

if git diff --cached --quiet; then
  exit 0
fi

summary="$(git diff --cached --stat | tail -1 | sed 's/^[[:space:]]*//')"
ts="$(date '+%Y-%m-%d %H:%M:%S')"
msg="auto: snapshot ${ts}"
if [[ -n "${summary}" ]]; then
  msg="${msg}

${summary}"
fi

git commit --no-verify -m "${msg}" >/dev/null
echo "[lims-auto-git] committed at ${ts}"
