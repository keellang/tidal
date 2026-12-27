#!/usr/bin/env python3
"""End-to-end integration tests for tidal + keelc."""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys
import tempfile


def run(cmd: list[str], cwd: str | pathlib.Path, env: dict[str, str], check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        cmd,
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
    )
    if check and proc.returncode != 0:
        raise AssertionError(
            f"command failed ({proc.returncode}): {' '.join(cmd)}\n"
            f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
        )
    return proc


def init_git_pkg(repo_dir: pathlib.Path, pkg_name: str, version: str, value: str, tag: str | None = None) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    (repo_dir / "src").mkdir(exist_ok=True)
    (repo_dir / "keel.toml").write_text(
        f'[package]\nname = "{pkg_name}"\nversion = "{version}"\nlib = "lib"\nsrc_dir = "src"\n\n[dependencies]\nstd = {{ builtin = "std" }}\n',
        encoding="utf-8",
    )
    (repo_dir / "src" / "lib.keel").write_text(
        f'module lib\n\npub fn greeting() -> String / {{}} = "{value}"\n',
        encoding="utf-8",
    )
    git_env = os.environ.copy()
    git_env.update(
        GIT_AUTHOR_NAME="Tidal Test",
        GIT_AUTHOR_EMAIL="tidal@example.com",
        GIT_COMMITTER_NAME="Tidal Test",
        GIT_COMMITTER_EMAIL="tidal@example.com",
    )
    run(["git", "init", "-b", "main"], repo_dir, git_env)
    run(["git", "add", "."], repo_dir, git_env)
    run(["git", "commit", "-m", f"release {version}"], repo_dir, git_env)
    if tag:
        run(["git", "tag", tag], repo_dir, git_env)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tidal", required=True)
    ap.add_argument("--keelc", required=True)
    ap.add_argument("--std-dir", required=True)
    ap.add_argument("--runtime-dir", required=True)
    args = ap.parse_args()

    tidal = str(pathlib.Path(args.tidal).resolve())
    keelc = str(pathlib.Path(args.keelc).resolve())

    with tempfile.TemporaryDirectory(prefix="tidal-e2e-") as tmp:
        root = pathlib.Path(tmp)
        env = os.environ.copy()
        env["KEELC"] = keelc
        env["KEEL_STD_DIR"] = str(pathlib.Path(args.std_dir).resolve())
        env["KEEL_RUNTIME_DIR"] = str(pathlib.Path(args.runtime_dir).resolve())
        env["KEEL_HOME"] = str(root / "keel_home")
        env["TIDAL_HOME"] = str(root / "keel_home")
        env["TIDAL_TEST_ALLOW_LOCAL_GIT"] = "1"
        env["KEEL_TEST_ALLOW_LOCAL_GIT"] = "1"

        # 1. Version & help
        v = run([tidal, "--version"], root, env)
        assert v.stdout.strip().startswith("tidal "), f"unexpected version: {v.stdout!r}"
        print("[OK] tidal --version")

        # 2. Scaffold library + binary, check, test, run
        lib_dir = root / "my_lib"
        run([tidal, "new", str(lib_dir), "--lib"], root, env)
        run([tidal, "check", "-p", str(lib_dir)], root, env)
        run([tidal, "test", "-p", str(lib_dir)], root, env)
        print("[OK] tidal new --lib / check / test")

        app_dir = root / "my_app"
        run([tidal, "new", str(app_dir), "--bin"], root, env)
        run([tidal, "add", "--path", str(lib_dir), "-p", str(app_dir)], root, env)
        (app_dir / "src" / "main.keel").write_text(
            'import package std\nimport package my_lib\n\n'
            'pub fn main() -> Unit / IO {\n  let _ = std.io.println("sum=${my_lib.add(20, 22)}")\n}\n',
            encoding="utf-8",
        )
        out = run([tidal, "run", "-p", str(app_dir)], root, env)
        assert "sum=42" in out.stdout, f"expected sum=42, got {out.stdout!r}"
        print("[OK] tidal new --bin / add --path / run")

        # 3. Git dependency + lockfile + metadata JSON + override + locked build
        git_dep = root / "remote_greeter"
        init_git_pkg(git_dep, "greeter", "0.1.0", "from-git", tag="v0.1.0")
        git_url = git_dep.resolve().as_uri()

        run([tidal, "add", "--git", git_url, "-p", str(app_dir)], root, env)
        assert (app_dir / "keel.lock").is_file(), "expected keel.lock after git add"

        meta_proc = run([tidal, "metadata", "--format-version", "1", "-p", str(app_dir)], root, env)
        meta = json.loads(meta_proc.stdout)
        assert meta["schema"] == "keel.resolved_graph.v1", f"bad schema: {meta}"
        pkg_names = {p["name"] for p in meta["packages"]}
        assert {"my_app", "my_lib", "greeter", "std"}.issubset(pkg_names), f"missing pkgs: {pkg_names}"
        print("[OK] tidal add --git / lock / metadata --format-version 1")

        (app_dir / "src" / "main.keel").write_text(
            'import package std\nimport package greeter\n\n'
            'pub fn main() -> Unit / IO {\n  let _ = std.io.println(greeter.greeting())\n}\n',
            encoding="utf-8",
        )
        run_git = run([tidal, "run", "--locked", "-p", str(app_dir)], root, env)
        assert run_git.stdout.strip() == "from-git", f"unexpected output: {run_git.stdout!r}"
        print("[OK] tidal run --locked (with git dep via resolved-graph JSON)")

        # 4. Local override takes precedence, and --locked forbids overrides
        ov_dir = root / "local_greeter_override"
        init_git_pkg(ov_dir, "greeter", "0.1.0", "from-override")
        run([tidal, "override", "add", "greeter", "--path", str(ov_dir), "-p", str(app_dir)], root, env)
        run_ov = run([tidal, "run", "-p", str(app_dir)], root, env)
        assert run_ov.stdout.strip() == "from-override", f"unexpected override output: {run_ov.stdout!r}"
        locked_fail = run([tidal, "check", "--locked", "-p", str(app_dir)], root, env, check=False)
        assert locked_fail.returncode != 0 and "E_OVERRIDE_FORBIDDEN" in (locked_fail.stdout + locked_fail.stderr)
        run([tidal, "override", "clear", "-p", str(app_dir)], root, env)
        print("[OK] tidal override add / run / locked rejection / clear")

        # 5. deps tree, pkg info, release-check
        tree = run([tidal, "deps", "-p", str(app_dir)], root, env)
        assert "greeter" in tree.stdout
        info = run([tidal, "pkg", "info", "-p", str(app_dir)], root, env)
        assert "package: my_app" in info.stdout
        run([tidal, "release-check", "--allow-dirty", "-p", str(lib_dir)], root, env)
        print("[OK] tidal deps / pkg info / release-check")

        # 6. install / --list / external plugin dispatch / uninstall
        tool_dir = root / "tidal_hello"
        run([tidal, "new", str(tool_dir), "--bin", "--name", "tidal_hello"], root, env)
        (tool_dir / "src" / "main.keel").write_text(
            'import package std\n\npub fn main() -> Unit / IO {\n  let _ = std.io.println("hello-plugin-ok")\n}\n',
            encoding="utf-8",
        )
        run([tidal, "install", "--path", str(tool_dir)], root, env)
        listed = run([tidal, "--list"], root, env)
        assert "hello" in listed.stdout, f"missing plugin in --list: {listed.stdout!r}"
        dispatched = run([tidal, "hello"], root, env)
        assert dispatched.stdout.strip() == "hello-plugin-ok", f"unexpected plugin stdout: {dispatched.stdout!r}"
        run([tidal, "uninstall", "tidal-hello"], root, env)
        print("[OK] tidal install / --list / plugin dispatch / uninstall")

        # 7. cache gc dry-run
        gc = run([tidal, "cache", "gc", "--dry-run", "--include-git"], root, env)
        assert "cache dry-run:" in gc.stdout and "git cache dry-run:" in gc.stdout
        print("[OK] tidal cache gc --dry-run --include-git")

    print("ALL TIDAL E2E TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
