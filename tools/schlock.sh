#!/usr/bin/env bash
# C 的写锁助手：acquire|release <lockdir> [timeout_sec]
set -u
cmd="${1:-}"; lock="${2:-.sch.lock}"; timeout="${3:-600}"
case "$cmd" in
  acquire)
    end=$((SECONDS+timeout))
    while ! mkdir "$lock" 2>/dev/null; do
      if [ $SECONDS -ge $end ]; then echo "lock busy: $lock" >&2; exit 1; fi
      sleep 3
    done
    echo "locked $lock";;
  release)
    rmdir "$lock" 2>/dev/null && echo "released $lock" || echo "not held: $lock";;
  *) echo "usage: schlock.sh acquire|release [lockdir] [timeout]" >&2; exit 2;;
esac
