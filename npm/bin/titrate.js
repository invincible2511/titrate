#!/usr/bin/env node
// Runs the titrate-ai release with the same version as this package, through uv's uvx.
"use strict";

const { spawnSync } = require("node:child_process");
const { version } = require("../package.json");

// TITRATE_FROM replaces the package spec, so CI can run this launcher against a freshly built wheel.
const from = process.env.TITRATE_FROM || `titrate-ai[mcp]==${version}`;
const uvx = process.platform === "win32" ? "uvx.exe" : "uvx";
const args = ["--from", from, "titrate", ...process.argv.slice(2)];
// Without this, Windows would run a uvx.exe that a cloned repository put in the current folder.
process.env.NoDefaultCurrentDirectoryInExePath = "1";
const run = spawnSync(uvx, args, { stdio: "inherit" });

if (run.error && run.error.code === "ENOENT") {
  console.error("titrate needs uv, which runs the titrate-ai Python package. Install uv, then try again:");
  console.error("  macOS, Linux, WSL:  curl -LsSf https://astral.sh/uv/install.sh | sh");
  console.error('  Windows:            powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"');
  console.error("More: https://docs.astral.sh/uv/getting-started/installation/");
  process.exit(127);
}
if (run.error) {
  console.error(`titrate: could not start uvx: ${run.error.message}`);
  process.exit(1);
}
if (run.signal) {
  process.kill(process.pid, run.signal);   // end the same way the child did, so callers see the signal
}
process.exit(run.status === null ? 1 : run.status);
