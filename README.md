# Tidal

**Tidal** is the standalone Cargo-style package manager, project driver, and plugin runner for the [Keel](https://github.com/keellang/keel) programming language.

Tidal depends **only on Keel's bundled `std`** (zero dependency on `keel_compiler`) and invokes `keelc` via the `keel.resolved_graph.v1` JSON contract.

## Commands

- **Project scaffolding & manifest**: `tidal new`, `tidal init`, `tidal pkg set`, `tidal pkg info`
- **Dependencies & lockfile**: `tidal add`, `tidal remove`, `tidal lock`, `tidal fetch`, `tidal update`, `tidal deps` (`tree`), `tidal override`
- **Machine-readable metadata**: `tidal metadata --format-version 1` (outputs `keel.resolved_graph.v1` JSON for `keelc`, `keel-lsp`, `keel-lint`)
- **Build / Check / Run / Test**: `tidal check`, `tidal build`, `tidal run`, `tidal test` (syncs `keel.lock` & Git cache, then delegates compilation to `keelc`)
- **Tooling & plugins**: `tidal install`, `tidal uninstall`, `tidal --list`, `tidal <plugin>` (dispatches `tidal-<plugin>` or `keel-<plugin>`)
- **Maintenance & release**: `tidal cache gc`, `tidal release-check`

## Build & Test

```sh
keelc build --release -p . -o target/release/tidal
keelc test -p .
python3 scripts/test_tidal.py --tidal target/release/tidal --keelc /path/to/keelc --std-dir /path/to/std --runtime-dir /path/to/runtime/native
```

## Environment Variables

- `KEELC`: explicit path to the `keelc` compiler binary (otherwise discovered beside `tidal` or on `PATH`).
- `TIDAL_HOME` / `KEEL_HOME`: root directory for installed tool binaries (`bin/`) and Git package cache (`cache/git/`). Defaults to `~/.keel`.

## License

MIT + NO CLAUDE License (MITNC-1.0) — see [LICENSE](LICENSE).
