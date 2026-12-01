# FreeCAD fork: local master-sketch workflows

This fork is not contributed upstream. Its goal is to make FreeCAD an excellent
local (non-cloud) tool for master-sketch workflows, closing gaps against Onshape.
Work happens on `sketcher/hover-point-inference`, based on `upstream/releases/*`.

## Issue tracker — `issues.py`

The persistent issue store is `.issues/`. **Never read or edit those JSON files
directly**; always use the CLI. Start every session with `py issues.py next`.

IDs are four-character strings such as `k3f9`; copy them from `ls`, never guess.

| Task | Command |
|---|---|
| Next work | `py issues.py next` |
| List open work | `py issues.py ls` |
| List actionable work | `py issues.py ls --actionable` |
| Full issue | `py issues.py show k3f9` |
| Counts | `py issues.py stats` |
| New issue | `py issues.py new "TITLE" -d "..." -n "..." -a "..." -p P1 -g tag` |
| Start / finish | `py issues.py start k3f9` / `py issues.py close k3f9 "what landed"` |
| Log progress | `py issues.py log k3f9 "did X; next Y; see file:line"` |
| Block | `py issues.py block k3f9 "waiting on Z"` |
| Edit fields | `py issues.py set k3f9 -n "..." -p P0 -g tag` |
| Archive | `py issues.py archive k3f9` |

Write issues for the next agent: concrete file paths, implementation approach,
and repeatable acceptance criteria. Log partial progress before context runs
out. Prefer archive over deletion.

Whenever the user asks to see issues, run `py issues.py ls --md` and paste its
output verbatim.
