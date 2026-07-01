#!/usr/bin/env bash
# Commit local LIMS changes (respects .gitignore) and push to GitHub.
#
# Usage:
#   /data/LIMS/scripts/push-to-github.sh
#   /data/LIMS/scripts/push-to-github.sh "custom commit message"
#
# Optional env:
#   LIMS_GIT_REMOTE   default: git@github.com:eggleader/LIMS.git
#   LIMS_GIT_BRANCH   default: master

set -euo pipefail

REPO="/data/LIMS"
REMOTE="${LIMS_GIT_REMOTE:-git@github.com:eggleader/LIMS.git}"
BRANCH="${LIMS_GIT_BRANCH:-master}"
GIT="/usr/bin/git"

if [[ ! -d "${REPO}/.git" ]]; then
  echo "[lims-push] error: ${REPO} is not a git repository" >&2
  exit 1
fi

cd "${REPO}"

if ! "${GIT}" remote get-url origin >/dev/null 2>&1; then
  "${GIT}" remote add origin "${REMOTE}"
elif [[ "$("${GIT}" remote get-url origin)" != "${REMOTE}" ]]; then
  "${GIT}" remote set-url origin "${REMOTE}"
fi

committed=0
if [[ -n "$("${GIT}" status --porcelain 2>/dev/null)" ]]; then
  "${GIT}" add -A
  if ! "${GIT}" diff --cached --quiet; then
    if [[ $# -gt 0 ]]; then
      msg="$*"
    else
      summary="$("${GIT}" diff --cached --stat | tail -1 | sed 's/^[[:space:]]*//')"
      ts="$(date '+%Y-%m-%d %H:%M:%S')"
      msg="auto: snapshot ${ts}"
      if [[ -n "${summary}" ]]; then
        msg="${msg}

${summary}"
      fi
    fi
    "${GIT}" commit --no-verify -m "${msg}"
    committed=1
    echo "[lims-push] committed: ${msg%%$'\n'*}"
  fi
else
  echo "[lims-push] no local changes to commit"
fi

current_branch="$("${GIT}" branch --show-current)"
if [[ "${current_branch}" != "${BRANCH}" ]]; then
  "${GIT}" checkout -B "${BRANCH}" 2>/dev/null || "${GIT}" checkout "${BRANCH}"
fi

"${GIT}" push -u origin "${BRANCH}"
echo "[lims-push] pushed branch ${BRANCH} to ${REMOTE}"
