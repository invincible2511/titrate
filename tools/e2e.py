"""End-to-end release scenarios for a built Titrate wheel, in a throwaway home folder.

    python tools/e2e.py <wheel> <workdir>

Run by CI on Linux and Windows for every built wheel. Nothing outside <workdir> is read or changed: HOME,
USERPROFILE, APPDATA, LOCALAPPDATA and the XDG folders point inside it, CLAUDE_CONFIG_DIR and CODEX_HOME are
removed, and PATH holds only the new environment and the system folder, so the real `claude` and `codex` commands
cannot be reached.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

WIN = os.name == "nt"
wheel, work = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
if work.exists():
    shutil.rmtree("\\\\?\\" + str(work) if WIN else work)   # the prefix allows long paths inside the venv
home = work / "home"
venv = work / "venv"
bindir = venv / ("Scripts" if WIN else "bin")
exe = bindir / ("titrate.exe" if WIN else "titrate")
py = bindir / ("python.exe" if WIN else "python")
failures = []


def check(ok, what):
    print(("PASS " if ok else "FAIL ") + what)
    if not ok:
        failures.append(what)


uv = shutil.which("uv")
subprocess.run([uv, "venv", "--quiet", "--python", "3.12", str(venv)], check=True)
subprocess.run([uv, "pip", "install", "--quiet", str(wheel)], check=True, env={**os.environ, "VIRTUAL_ENV": str(venv)})

env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "VIRTUAL_ENV", "PYTHONPATH")}
roaming = home / "AppData" / "Roaming"
local = home / "AppData" / "Local"
system = os.environ.get("SystemRoot", r"C:\Windows") + r"\System32" if WIN else "/usr/bin:/bin"
env.update({"HOME": str(home), "USERPROFILE": str(home), "APPDATA": str(roaming), "LOCALAPPDATA": str(local),
            "XDG_CONFIG_HOME": str(home / ".config"), "XDG_CACHE_HOME": str(home / ".cache"),
            "PATH": str(bindir) + os.pathsep + system, "PYTHONUTF8": "1", "NO_COLOR": "1"})


def run(*args, stdin=None):
    done = subprocess.run([str(exe), *args], env=env, cwd=work, capture_output=True, text=True, input=stdin,
                          encoding="utf-8", timeout=180)
    return done.returncode, done.stdout + done.stderr


# Settings the user already had, which Titrate must keep.
claude = home / ".claude"
claude.mkdir(parents=True)
user_hook = {"matcher": "", "hooks": [{"type": "command", "command": "echo mine"}]}
(claude / "settings.json").write_text(json.dumps({"theme": "dark", "hooks": {"UserPromptSubmit": [user_hook]}}), encoding="utf-8")
(home / ".cursor").mkdir()
(home / ".cursor" / "mcp.json").write_text(json.dumps({"mcpServers": {"other": {"command": "other"}}}), encoding="utf-8")
(home / ".gemini").mkdir()
(home / ".gemini" / "settings.json").write_text(json.dumps({"general": {"vimMode": True}}), encoding="utf-8")


def snapshot():
    return {str(p.relative_to(home)): hashlib.sha256(p.read_bytes()).hexdigest() for p in home.rglob("*") if p.is_file()}


def load(p):
    return json.loads(p.read_text(encoding="utf-8"))


code, out = run("--version")
check(code == 0 and wheel.name.split("-")[1] in out, f"--version reports {wheel.name.split('-')[1]}")
code, out = run("list")
check(code == 0 and out.strip().splitlines()[-1].endswith(" skills"), "list counts the skills")
code, out = run("route", "help me write a firm email to my landlord about the heating")
check(code == 0 and out.startswith("drafting-difficult-emails"), "route picks drafting-difficult-emails")
code, out = run("route", "what is the capital of France")
check(code == 0 and "No skill needed" in out, "route gives no skill for an everyday question")
code, out = run("route", "--candidates", "my test fails only on CI")
check(code == 0 and len([line for line in out.splitlines() if line and not line.startswith(" ")]) >= 2, "route --candidates lists several skills")
code, out = run("route", "--json", "write a rubric for my essay task")
check(code == 0 and "creating-assessment-rubrics" in out and json.loads(out) is not None, "route --json is valid JSON")

code, out = run("doctor")
check(code == 0 and "list every skill up front" in out and "terse" not in out, "doctor shows no terse cost while no terse form has passed")
check("Claude Code" in out and "Cursor" in out and "Gemini" in out, "doctor finds the tools in the test home")

hook_in = json.dumps({"session_id": "s1", "prompt": "help me write a firm email to my landlord about the heating"})
code, out = run("hook", "claude-code", stdin=hook_in)
check(code == 0 and "drafting-difficult-emails" in out and "additionalContext" in out, "hook points to the skill")
code, out = run("hook", "claude-code", stdin=hook_in)
check(code == 0 and "drafting-difficult-emails" not in out, "hook stays quiet the second time in a session")

mcp_script = r'''
import asyncio, json, sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
async def main():
    params = StdioServerParameters(command=sys.argv[1], args=["mcp"], env=json.loads(sys.argv[2]))
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = sorted(t.name for t in (await s.list_tools()).tools)
            found = await s.call_tool("find_skill", {"request": "help me write a firm email to my landlord"})
            body = await s.call_tool("get_skill", {"name": "drafting-difficult-emails"})
            bad = await s.call_tool("get_skill", {"name": "drafting-difficult-emails", "file": "../../../../etc/passwd"})
            print(json.dumps({"tools": tools, "found": found.content[0].text, "body": body.content[0].text[:200],
                              "bad": bad.content[0].text[:200] if bad.content else "", "bad_error": bool(bad.isError)}))
asyncio.run(main())
'''
done = subprocess.run([str(py), "-c", mcp_script, str(exe), json.dumps(env)], env=env, capture_output=True, text=True,
                      encoding="utf-8", timeout=180)
try:
    m = json.loads(done.stdout.strip().splitlines()[-1])
except (IndexError, json.JSONDecodeError):
    m = {}
    print(done.stdout[-500:], done.stderr[-1500:])
check(m.get("tools") == ["find_skill", "get_skill"], "MCP server offers find_skill and get_skill")
check("drafting-difficult-emails" in m.get("found", ""), "MCP find_skill finds the skill")
check(m.get("body", "").lstrip().startswith(("---", "#")) or "email" in m.get("body", "").lower(), "MCP get_skill returns the skill")
check(m.get("bad_error") or "root:" not in m.get("bad", ""), "MCP get_skill refuses a path outside the skill")

# The dashboard: its files are in the wheel, the printed code opens it once, and it says nothing to anyone else.
dashboard = subprocess.Popen([str(exe), "ui", "--no-open"], env=env, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8")
watchdog = threading.Timer(120, dashboard.kill)
watchdog.start()   # so that a silent failure cannot hold up the run
address = next((line.split()[-1] for line in dashboard.stdout if "#enter=" in line), "http://127.0.0.1:9/#enter=")
base, code = address.split("/#enter=")


def ask(path, body=None, token=""):
    request = urllib.request.Request(base + path, None if body is None else json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "X-Page-Token": token})
    try:
        with urllib.request.urlopen(request, timeout=60) as answer:
            return answer.status, answer.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except OSError as exc:
        return 0, str(exc).encode()


page = ask("/")[1].decode("utf-8")
files = re.findall(r'(?:href|src)="(/[^"]+)"', page)
check(files and all(ask(f)[0] == 200 for f in files), "the dashboard serves its page and every file it needs")
token = json.loads(ask("/api/enter", {"code": code})[1]).get("token", "")
check(token and ask("/api/enter", {"code": code})[0] == 403, "the dashboard's address opens it once")
check(ask("/api/state")[0] == 401 and ask("/api/state", token=token)[0] == 200, "the dashboard answers only with its token")
costs = json.loads(ask("/api/settings", token=token)[1])
check(costs.get("measured") and costs.get("skills", 0) >= 100, "the dashboard measures what Titrate costs")
stopped = ask("/api/stop-session", {"project": "", "name": "nobody"}, token)[0]
check(stopped not in (0, 200) and ask("/api/state", token=token)[0] == 200, "stopping a session leaves the dashboard running")
dashboard.terminate()
dashboard.wait(30)
watchdog.cancel()

before = snapshot()
code, out = run("install", "--dry-run")
check(code == 0 and snapshot() == before, "install --dry-run changes nothing")

code, out = run("install", "--packs", "teacher", "--yes")
check(code == 0, "install succeeds")
s = load(claude / "settings.json")
groups = s.get("hooks", {}).get("UserPromptSubmit", [])
check(s.get("theme") == "dark" and user_hook in groups, "install keeps the user's own Claude settings and hook")
check(any("titrate" in json.dumps(g) for g in groups if g != user_hook), "install adds the Titrate hook")
cur = load(home / ".cursor" / "mcp.json")["mcpServers"]
check("other" in cur and "titrate" in cur, "install adds Cursor MCP entry and keeps the user's")
gem = load(home / ".gemini" / "settings.json")
check(gem.get("general") == {"vimMode": True} and "titrate" in gem.get("mcpServers", {}), "install adds Gemini entry and keeps the user's")
data_dir = roaming / "titrate" if WIN else home / ".config" / "titrate"
check(any(data_dir.rglob("*")), "install records its settings and manifest")
settings_text = "".join(p.read_text(encoding="utf-8") for p in data_dir.glob("*.toml"))
check("teacher" in settings_text, "chosen packs are saved")

code, out = run("uninstall", "--keep-data", "--yes")
check(code == 0, "uninstall --keep-data succeeds")
s = load(claude / "settings.json")
check(s.get("theme") == "dark" and s.get("hooks", {}).get("UserPromptSubmit") == [user_hook], "uninstall restores Claude settings to the user's own")
cur = load(home / ".cursor" / "mcp.json")["mcpServers"]
gem = load(home / ".gemini" / "settings.json")
check(cur == {"other": {"command": "other"}} and "titrate" not in gem.get("mcpServers", {}) and gem.get("general") == {"vimMode": True},
      "uninstall removes only Titrate's MCP entries")
settings_text = "".join(p.read_text(encoding="utf-8") for p in data_dir.glob("*.toml"))
check("teacher" in settings_text, "keep-data keeps the user's choices")

code, out = run("install", "--yes")
check(code == 0, "reinstall succeeds")
settings_text = "".join(p.read_text(encoding="utf-8") for p in data_dir.glob("*.toml"))
check("teacher" in settings_text, "reinstall keeps the saved packs")
code, out = run("hook", "claude-code", stdin=json.dumps({"session_id": "s2", "prompt": "help me write a firm email to my landlord about the heating"}))
check(code == 0 and "drafting-difficult-emails" not in out, "with only the teacher pack saved, the hook skips other roles")
code, out = run("hook", "claude-code", stdin=json.dumps({"session_id": "s3", "prompt": "write a marking rubric for my year 9 persuasive essay task"}))
check(code == 0 and "creating-assessment-rubrics" in out, "with the teacher pack saved, the hook still finds teacher skills")

code, out = run("uninstall", "--delete-data", "--yes")
check(code == 0, "uninstall --delete-data succeeds")
check(not data_dir.exists() or not any(data_dir.rglob("*")), "delete-data removes Titrate's settings")
cache = local / "titrate" if WIN else home / ".cache" / "titrate"
check(not cache.exists() or not any(cache.rglob("*")), "delete-data removes the cache")
leftover = [str(p.relative_to(home)) for p in home.rglob("*") if p.is_file() and "titrate" in p.read_text(encoding="utf-8", errors="ignore").lower()]
check(not leftover, f"no file in the home folder still mentions Titrate {leftover}")

# The memory: what the last release with its own copy of the memory code saved must open here, and the other way round.
older = work / "older"
subprocess.run([uv, "venv", "--quiet", "--python", "3.12", str(older)], check=True)
subprocess.run([uv, "pip", "install", "--quiet", "titrate-ai[mcp]==0.8.1"], check=True, env={**os.environ, "VIRTUAL_ENV": str(older)})
old_py, project, user = older / bindir.name / py.name, work / "app", work / "upgrade"
(project / "docs").mkdir(parents=True)
upgraded = {k: v.replace(str(home), str(user)) if k != "PATH" else v for k, v in env.items()}
user.mkdir()


def memory(python, *args):
    done = subprocess.run([str(python), "-m", "titrate.cli", "memory", *args], env=upgraded, cwd=project, capture_output=True,
                          text=True, encoding="utf-8", timeout=180)
    return done.stdout + done.stderr


def titles(python):
    try:
        return sorted(note["title"] for note in json.loads(memory(python, "read", "list"))["items"])
    except (ValueError, KeyError):
        return []


memory(old_py, "on")
subprocess.run([str(old_py), "-c", "from titrate.memory.api import Memory\nfrom titrate.memory.settings import load\nm = Memory(load())\n"
                "m.write('Pin Kafka clients to 3.7', 'Newer ones break billing.', global_note=True)\nm.close()"],
               env=upgraded, cwd=project, check=True, timeout=180)
settings = next(user.rglob("titrate.toml"))
before = settings.read_bytes()
check(titles(old_py) == titles(py) == ["Pin Kafka clients to 3.7"], "notes saved by 0.8.1 are found after an upgrade")
check(settings.read_bytes() == before, "the upgrade leaves the settings as they are")
memory(py, "add", "Deploy on Tuesdays")
check(titles(old_py) == ["Deploy on Tuesdays", "Pin Kafka clients to 3.7"], "0.8.1 finds a note saved by this version")
memory(py, "forget", "Deploy on Tuesdays")
check(titles(old_py) == titles(py) == ["Pin Kafka clients to 3.7"], "a forgotten note is gone in both")

print(f"\n{len(failures)} failed" if failures else "\nall scenarios passed")
sys.exit(1 if failures else 0)
