# BookPack

BookPack helps bookstore staff weigh and measure books, choose packaging, record inspection outcomes, and review shipping records. The terminal demo uses a simulated scale and synthetic records held in memory for the current session.

## Run locally

Windows and Linux are the primary targets. macOS is a secondary target. The proposed team baseline is Python 3.12 or newer, pending compatibility verification. Phase 1 was tested locally on Linux with Python 3.12.15 and 3.14.10 and uses only the standard library.

From the repository root, create and activate a virtual environment for your shell. [Python virtual environment documentation](https://docs.python.org/3.12/library/venv.html#how-venvs-work)

| Platform and shell | Create | Activate |
| --- | --- | --- |
| Windows PowerShell | `py -3 -m venv .venv` | `.\.venv\Scripts\Activate.ps1` |
| Linux Bash or Zsh | `python3 -m venv .venv` | `source .venv/bin/activate` |
| macOS Bash or Zsh | `python3 -m venv .venv` | `source .venv/bin/activate` |
| Fish on Linux or macOS | `python3 -m venv .venv` | `source .venv/bin/activate.fish` |

With the environment active, confirm the selected Python version, launch the station, and run the tests. The demo and tests use the Python standard library. Check that the test output includes `test_module_launches_from_repository_root` and a nonzero test count.

```sh
python --version
python -m src.main
python -m unittest discover -s tests -v
```

Use option **1** to pack order `A100`, `A101`, or `A102`. Press Enter at the weight prompt to accept the simulated reading, or type a weight in pounds. Enter a weight above 5.0 lb to create an inspection hold for the demo. Use option **2** to inspect an awaiting book, **3** to review its saved record, and **4** to exit.

Run `python -m src.main --no-scale` to simulate an unavailable scale and enter weights manually.

**Known FR-08 limitation.** Typing 5.0 lb while a scale reading of 5.0 lb is available can retain scale provenance and flag the book for inspection.

## Code coverage

Coverage measurement is optional and requires a development-only dependency. With the virtual environment active, run the following commands from the repository root:

```sh
python -m pip install coverage==7.18.0
python -m coverage erase
python -m coverage run -m unittest discover -s tests -v
python -m coverage combine
python -m coverage report -m
```

The `.coveragerc` configuration enables statement coverage, branch coverage, and subprocess measurement for application code under `src/`. Subprocess measurement is necessary because the entry-point smoke test launches BookPack in a separate Python process.

The combined report includes tests that call the workflows directly and tests that launch the station in subprocesses.

The initial scaffold measurement on December 3, 2026, using Coverage.py 7.18.0 on Linux produced:

| Measure | Result |
| --- | --- |
| Statement coverage | 100% (7/7) |
| Branch coverage | 50% (1/2) |
| Combined coverage | 89% |
| Tests passed | 1/1 |

These results establish scaffold execution coverage only, not functional correctness or requirements satisfaction. Repeat coverage measurement after component integration.

Generated coverage artifacts are excluded from Git. Coverage.py is not required to run BookPack or execute the standard test suite.

## Portability and verification

- Prefer platform-independent Python APIs and dependencies that support all three target operating systems. Use `pathlib.Path` to build paths from the repository, application, or user configuration. Use explicit `encoding="utf-8"` for application text files and Python APIs for tasks that would otherwise require OS-specific shell commands.
- Keep device discovery, serial I/O, and platform-specific disconnect handling inside the Scale Reader. The workflow receives a stable weight or an unavailable outcome and handles manual fallback through the P2 interface. [P2 architecture](docs/p2/section-6-architecture.md#63-component-view)
- The CI workflow runs the `unittest` suite on pushes and pull requests with Python 3.12 and 3.14 on Ubuntu, Windows, and macOS. Check hosted results for the exact revision under review. [CI workflow](.github/workflows/ci.yml) · [GitHub Actions Python testing guide](https://docs.github.com/en/actions/tutorials/build-and-test-code/python)

## Repository layout

- `src/` holds the flat Python package. `src/main.py` wires the station components together.
- `tests/` holds component, integration, and interactive station checks.
- `docs/p3/interface-proposal.md` lists the planned component locations, ownership references, dependency boundaries, and contracts for team review.
- `docs/p3/integration-test-plan.md` covers component integration, PR review, test evidence, and the clean-clone release procedure. [P3 integration and release plan](docs/p3/integration-test-plan.md)
- `docs/p1/`, `docs/p2/`, and `spikes/` contain the project baseline and prototype evidence.

The ownership table in the P3 interface proposal records provisional assignments pending confirmation by Patrick Paul and lists P2 references separately. The dependency boundaries follow the P2 architecture. [P3 interface proposal](docs/p3/interface-proposal.md#component-locations-and-provisional-p3-ownership) · [P2 architecture](docs/p2/section-6-architecture.md#63-component-view)

## Integration status

- S-01 simulates stable scale readings and loss of input. Its harness uses `os.openpty()` and `tty` on Linux or macOS. Its reader uses `select.select()` on a terminal file descriptor, while Windows `select()` accepts sockets only. The spike also writes reports to the current directory using the host's default text encoding. [S-01 harness](spikes/S-01-scale-read/run_spike.py) · [S-01 reader](spikes/S-01-scale-read/scale_reader.py) · [Python `select` documentation](https://docs.python.org/3.12/library/select.html#select.select)
- Simulation can exercise the read and fallback paths with fake input. Physical verification under Q3 still requires the bookstore scale on each target station OS where it will be used. Check device and driver access, the actual message format, stable readings, and manual fallback after disconnect. [S-01 results](spikes/S-01-scale-read/README.md) · [P2 open questions](docs/p2/section-11-open-questions.md)
- The shipping-record system's interface and station account remain open under Q5. Keep any future local credentials out of Git. `.bookpack.local/` is available for local-only files. [P2 open questions](docs/p2/section-11-open-questions.md)
