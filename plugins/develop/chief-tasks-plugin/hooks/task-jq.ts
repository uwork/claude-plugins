// jq filter that trims task-list --full. It cuts by priority to stay under the Bash output limit (30,000 bytes of UTF-8).
// - Failed tasks (status failed, or unfinished with a failed report outcome; completed counts as done, as in Orca) are all kept, never cut by count. Then blocked → other unfinished, newest 20;
//   done tasks that did not fail, newest 12. Priority: failed → unfinished → done
// - The output length (the final -c form) is measured in UTF-8 bytes and kept to 24,000. Escaped quotes, backslashes and control characters count. What does not fit becomes a count
// - Per task: title 200, subject 120, body 200 characters plus the PR:/Unresolved: lines (the last 2, 120 characters each)
// - A string written with task-update --result (a result that is not JSON) is kept as result, up to 120 characters
// - When title, subject or result is cut, titleCut / subjectCut / resultCut is added as true (absent when not cut). The display then ends it with … so a cut value never looks complete
// - A result that is not JSON or not an object, a task that is not an object, or a field that is not a string drops only that one task, never the whole output
// - With chains (`--argjson chains`: task id → id of its chain's head), the tasks of one chain are one unit, grouped by the latest task's state, and kept or dropped as a unit (never just the middle of a chain). Omitted counts are counted in units (cards). Without chains each task is a unit. A chain that alone exceeds the 24,000-byte budget is shrunk to its head and latest task (so the card does not vanish)
// The failure words match phaseOf (FAILED_WORDS) in board.ts. No single quotes here (the filter is passed wrapped in shell single quotes)
export const TASK_JQ = String.raw`def s: if type == "string" then . else "" end;
def failedw: test("^(failed|failure|error|errored|cancelled|canceled|aborted|timeout|timed_out)$"; "i");
def marks: [split("\n")[] | select(test("^\\s*(PR|未解決|Unresolved)[:：]"))] | .[-2:] | map(.[0:120]) | join("\n");
[.result.tasks[] | select(type == "object")
 | (.result | if type == "string" then (fromjson? // {}) else . end | if type == "object" then . else {} end) as $r
 | (.result | if type == "string" and ((fromjson? // null) | type) != "object" then . else "" end) as $note
 | ($r.body | s) as $b
 | ((.display_name // .task_title) | s) as $t
 | ($r.subject | s) as $sj
 | {id: (.id | s | .[0:60]), status: (.status | s | .[0:20]), title: ($t | .[0:200]), outcome: ($r.outcome | s | .[0:20]), subject: ($sj | .[0:120]), result: ($note | .[0:120]), body: (($b | .[0:200]) + "\n" + ($b | marks))}
   + (if ($t | length) > 200 then {titleCut: true} else {} end) + (if ($sj | length) > 120 then {subjectCut: true} else {} end) + (if ($note | length) > 120 then {resultCut: true} else {} end)] as $all
| ($ARGS.named | if has("chains") then .chains else {} end) as $chains
| ($all | to_entries | map({i: .key, t: .value, f: ((.value.status == "failed") or (.value.status != "completed" and (.value.outcome | failedw))), k: (if $chains[.value.id] == null then .value.id else $chains[.value.id] end)})) as $e
| (def sz: ((.t | tojson | utf8bytelength) + 1);
   $e | group_by(.k) | map(. as $g | (if length > 1 and ($g | map(sz) | add) > 24000 then [$g[0], $g[-1]] else $g end) as $m | {m: $m, i: $g[-1].i, f: $g[-1].f, st: $g[-1].t.status, n: ($m | map(sz) | add)}) | sort_by(.i)) as $u
| ($u | map(select(.f)) | reverse) as $failed
| ($u | map(select((.f | not) and .st != "completed")) | map(. + {rank: (if .st == "blocked" then 0 else 1 end)}) | sort_by([.rank, -.i]) | .[0:20]) as $ko
| ($u | map(select((.f | not) and .st != "completed")) | length) as $openAll
| ($u | map(select((.f | not) and .st == "completed"))) as $done
| ($done | reverse | .[0:12]) as $kd
| (reduce ($failed + $ko + $kd)[] as $x ({n: 0, stop: false, keep: []};
    if .stop or (.n + $x.n > 24000) then .stop = true else .n += $x.n | .keep += [$x] end)) as $fit
| ($fit.keep | map(.m[].i)) as $ids
| {ok: true, result: {tasks: ($e | map(select(.i as $i | $ids | index($i) != null)) | map(.t)),
    omittedFailed: (($failed | length) - ($fit.keep | map(select(.f)) | length)),
    omittedOpen: ($openAll - ($fit.keep | map(select((.f | not) and .st != "completed")) | length)),
    omitted: (($done | length) - ($fit.keep | map(select((.f | not) and .st == "completed")) | length))}}`
