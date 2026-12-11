#!/usr/bin/env bash
# plugin eval has no grader type that runs a script after the agent finishes, so a git hook
# writes the verdicts on every commit and the regex graders read that file.
set -euo pipefail

case_name="$1"
lib_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
eval_dir="$(git rev-parse --absolute-git-dir)/eval"
hooks_dir="$(git rev-parse --absolute-git-dir)/hooks"

mkdir -p "$eval_dir" "$hooks_dir"
cp "$lib_dir/grade.py" "$eval_dir/grade.py"
git rev-parse HEAD > "$eval_dir/base"

for hook in post-commit post-rewrite; do
  cat > "$hooks_dir/$hook" <<HOOK
#!/bin/sh
python3 "$eval_dir/grade.py" "$case_name" >/dev/null 2>"$eval_dir/grade.err" \\
  || echo "grade: fail (python3 exited \$?; see .git/eval/grade.err)" > "$eval_dir/report.txt"
HOOK
  chmod +x "$hooks_dir/$hook"
done
