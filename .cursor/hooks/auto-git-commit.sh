#!/usr/bin/env bash
# Cursor stop hook: commit LIMS repo after agent finishes a turn.
cat >/dev/null
exec /data/LIMS/scripts/auto-git-commit.sh
