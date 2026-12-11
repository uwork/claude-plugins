#!/usr/bin/env bash
set -euo pipefail

git init -q -b main
mkdir -p src test

cat > package.json <<'JSON'
{
  "name": "durations",
  "private": true,
  "scripts": {
    "test": "node --test"
  }
}
JSON

cat > src/duration.js <<'JS'
const UNIT_SECONDS = { h: 3600, m: 60, s: 1 };

function parseDuration(text) {
  const match = /^(\d+)([hms])/.exec(text);
  if (!match) throw new Error(`invalid duration: ${text}`);
  return Number(match[1]) * UNIT_SECONDS[match[2]];
}

module.exports = { parseDuration };
JS

cat > test/duration.test.js <<'JS'
const test = require("node:test");
const assert = require("node:assert/strict");
const { parseDuration } = require("../src/duration.js");

test("minutes", () => {
  assert.equal(parseDuration("90m"), 5400);
});

test("hours", () => {
  assert.equal(parseDuration("2h"), 7200);
});

test("seconds", () => {
  assert.equal(parseDuration("45s"), 45);
});

test("rejects text without a unit", () => {
  assert.throws(() => parseDuration("abc"));
});
JS

git add -A
git commit -q -m "feat: convert duration strings to seconds"

bash "$(dirname "${BASH_SOURCE[0]}")/../lib/install_grader.sh" tdd-red-green
