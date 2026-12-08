#!/usr/bin/env bash
# 长时任务经 tmux 运行。EXIT hook 记录状态并通知等待方。
set -euo pipefail

case "$#" in
  0|1|2|3) printf '用法: %s 状态文件 tmux信号 Python 脚本 [参数...]\n' "$0" >&2; exit 2 ;;
esac
status_file=$1
signal=$2
shift 2
finish() {
  local status=$?
  printf '%s\n' "$status" > "$status_file"
  tmux wait-for -S "$signal"
  exit "$status"
}
trap finish EXIT
"$@"
