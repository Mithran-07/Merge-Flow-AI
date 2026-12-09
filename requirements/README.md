# Reproducible Python Dependency Locks

- **Resolution Platform:** `macOS 27.0.1` (`arm64`), `Python 3.11.15`, `pip 26.0.1`
- **Profiles:** `core.txt` (`0` runtime packages), `studio.lock.txt` (`[studio]` + transitive deps), `dev.lock.txt` (`[dev]` + transitive deps), `full.lock.txt` (`[studio,dev]` combined), and `build-constraints.txt` (build tooling only). All `.lock.txt` files exclude `-e .` / `mergeflow` / `setuptools` / `pip` / `wheel` build leaks.
- **Reproducible Install:** `python -m pip install -r requirements/full.lock.txt && python -m pip install --no-deps --no-build-isolation -e .` (or `--no-deps dist/mergeflow-0.1.0rc3-py3-none-any.whl` for core/studio wheel installs).
- **Scope Note:** Pinned versions were verified directly on macOS `arm64` (`0` known vulnerabilities under `pip-audit 2.10.1`); Linux/Windows installations must resolve platform-compatible wheels independently.
- **Updating:** Install into `.venv`, validate full `pytest` and `ruff`, then regenerate pins deterministically.
