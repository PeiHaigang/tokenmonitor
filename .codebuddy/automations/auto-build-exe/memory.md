# auto-build-exe — Execution History

## 2026-08-09 12:14 UTC+8
- **Result**: All 4 steps passed. Output: `dist/AiTokenMonitor.exe` + `AiTokenMonitor.zip`
- **mypy**: `Success: no issues found in 64 source files`
- **ruff**: `All checks passed!`
- **pytest**: `55 passed` (same tmpdir cleanup PermissionError, benign)
- **PyInstaller**: `Build complete!` — Pre-cleanup `Remove-Item` succeeded this time (exe not locked). Renamed exe accumulation resolved.
- **Fix**: Changed `build.ps1` pre-cleanup to use `Join-Path $PSScriptRoot` + `-LiteralPath` for Rename-Item (fixed "represents a path or device name" error).

## 2026-08-09 02:19 UTC+8
- **Result**: All 4 steps passed. Output: `dist/AiTokenMonitor.exe` + `AiTokenMonitor.zip`
- **mypy**: `Success: no issues found in 64 source files`
- **ruff**: `All checks passed!`
- **pytest**: `55 passed` (same tmpdir cleanup PermissionError, benign)
- **PyInstaller**: `Build complete!` — Had to rename locked exe → `AiTokenMonitor.101923.exe` (2 AiTokenMonitor.exe processes holding lock). Root cause found: exe from prior build left running.
- **Fix applied**: Updated `scripts/build.ps1` to auto-rename locked exe before PyInstaller and purge old renamed exes (keep last 2). Future runs should self-heal.

## 2026-08-09 00:00 UTC+8
- **Result**: ⚠️ PyInstaller FAILED — 3rd consecutive lock failure. mypy/ruff/pytest all green.
- **mypy**: `Success: no issues found in 64 source files`
- **ruff**: `All checks passed!`
- **pytest**: `55 passed`
- **PyInstaller**: ❌ `PermissionError: [WinError 5]` on `dist\AiTokenMonitor.exe` — persistently locked. Both `AiTokenMonitor.exe` and `AiTokenMonitor.old.exe` held. Manual process kill required.

## 2026-08-08 22:00 UTC+8
- **Result**: ⚠️ PyInstaller FAILED again — same file lock as 18:00 run. mypy/ruff/pytest all green.
- **mypy**: `Success: no issues found in 64 source files`
- **ruff**: `All checks passed!`
- **pytest**: `55 passed` (same tmpdir cleanup PermissionError, benign)
- **PyInstaller**: ❌ `PermissionError: [WinError 5]` on `dist\AiTokenMonitor.exe` — exe persistently locked. `dist/` now has both `AiTokenMonitor.exe` (locked) and `AiTokenMonitor.old.exe` (renamed from prior build). Both may be held by the same process. Manual intervention required.

## 2026-08-08 20:00 UTC+8
- **Result**: All 4 steps passed. New `dist/AiTokenMonitor.exe` + `AiTokenMonitor.zip`
- **mypy**: `Success: no issues found in 64 source files`
- **ruff**: `All checks passed!`
- **pytest**: `55 passed` (same tmpdir cleanup PermissionError, benign)
- **PyInstaller**: `Build complete!` — Had to rename old locked `AiTokenMonitor.exe` → `AiTokenMonitor.old.exe` first (Windows file lock persisted from prior run). Recommend periodic cleanup of old exe.

## 2026-08-08 18:00 UTC+8
- **Result**: ⚠️ PyInstaller FAILED. mypy/ruff/pytest all green, but PyInstaller `PermissionError` on `dist/AiTokenMonitor.exe` — file locked by another process.
- **mypy**: `Success: no issues found in 64 source files`
- **ruff**: `All checks passed!`
- **pytest**: `55 passed` (same tmpdir cleanup PermissionError, benign)
- **PyInstaller**: ❌ `PermissionError: [WinError 5] 拒绝访问: 'dist\\AiTokenMonitor.exe'` — exe locked, cannot overwrite. Need to kill running process or delete manually.

## 2026-08-08 16:00 UTC+8
- **Result**: All 4 steps passed. Output: `dist/AiTokenMonitor.exe` + `dist/AiTokenMonitor.zip`
- **mypy**: `Success: no issues found in 64 source files`
- **ruff**: `All checks passed!`
- **pytest**: `55 passed` (100%). Same known Windows tmpdir PermissionError at teardown — benign.
- **PyInstaller**: `dist/AiTokenMonitor.exe`, `dist/AiTokenMonitor.zip`

## 2026-08-08 13:52 UTC+8
- **Result**: All 4 steps passed. Output: `dist/AiTokenMonitor.exe` + `dist/AiTokenMonitor.zip`
- **mypy**: `Success: no issues found in 64 source files`
- **ruff**: `All checks passed!`
- **pytest**: `55 passed` (all green). Exit code 1 from benign `PermissionError` during tmpdir cleanup — same known Windows issue.
- **PyInstaller**: `dist/AiTokenMonitor.exe`, `dist/AiTokenMonitor.zip`

## 2026-08-07 17:37 UTC+8
- **Result**: All 4 steps completed. Output: `dist/AiTokenMonitor.exe` + `dist/AiTokenMonitor.zip`
- **mypy**: `Success: no issues found in 64 source files`
- **ruff**: `All checks passed!`
- **pytest**: `55 passed` (all green). Exit code 1 from benign `PermissionError` during pytest tmpdir cleanup (`pytest-of-peiha/pytest-current` symlink unlink on Windows) — not a test failure.
- **PyInstaller**: `dist/AiTokenMonitor.exe`, `dist/AiTokenMonitor.zip`
- **Notes**: pytest cleanup PermissionError is a known Windows tmpdir issue; tests themselves all pass.

## 2026-08-06 23:23 UTC+8
- **Result**: All 4 steps passed.
- **mypy**: `Success: no issues found in 64 source files`
- **ruff**: `All checks passed!`
- **pytest**: `52 passed in 0.58s`
- **PyInstaller**: `dist/AiTokenMonitor/`
- **Notes**: Clean, consistent.

## 2026-08-06 21:19 UTC+8 — Clean (52 tests)
## 2026-08-06 17:18 UTC+8 — Clean (52 tests)
## 2026-08-06 00:03 UTC+8 — Clean (48 tests)
## 2026-08-05 22:00 UTC+8 — Clean after codex.py fix (46 tests)
## 2026-08-05 19:58 UTC+8 — ⚠️ mypy+ruff failed (codex.py)
## 2026-08-05 17:55 UTC+8 — Clean (46 tests)
## 2026-08-05 15:53 UTC+8 — Clean (46 tests)
## 2026-08-05 13:50 UTC+8 — Clean (43 tests)
## 2026-08-05 11:47 UTC+8 — Clean (43 tests)
## 2026-08-05 01:55 UTC+8 — Clean (41 tests)
## 2026-08-04 (various) — 1st–4th clean
