# Python distribution

The repository and ZIP distribution retain the standalone source layout.
The Python distribution installs that runtime inside the unique
`personal_memory_builder` package, with the `personal-memory-builder`
console command. The command starts the usual builder with isolated
Python imports. The package includes its own SHA-256 file manifest and
the fictional runtime examples.

## Offline install

Use a compatible Python 3.11+ interpreter whose SQLite has FTS5 and JSON
functions. In an ordinary local folder outside the source checkout:

```sh
python -m venv pmb-env
```

On Windows use `pmb-env\Scripts\python.exe`; on Unix-like systems use
`pmb-env/bin/python`. With the environment active:

```sh
python -m pip --isolated install --no-index --no-deps /path/to/personal_memory_builder-1.0.0-py3-none-any.whl
personal-memory-builder doctor
personal-memory-builder demo
personal-memory-builder catalog
```

The current core has zero runtime dependency packages. A wheel can be
installed directly offline. The optional `semantic` extra declares the
external NumPy, ONNX Runtime and Tokenizers libraries; it also requires
separately supplied compatible model files. See
[embedding setup](EMBEDDINGS_AND_EXTRACTION.md). This extra has no tested
cross-platform dependency lock or bundled wheelhouse. Keep it separate
from the core release and resolve and pin its full dependency closure
on the target platform before using it offline.

Run `personal-memory-builder setup` for reviewed private data.
The guided connection tools generate explicit revocable client
configuration in new dedicated projects. Follow the source instructions
in [guided setup](GUIDED.md), replacing the `python -I -B -X utf8 builder.py`
prefix with `personal-memory-builder`. Alternatively run
`python -I -B -X utf8 -m personal_memory_builder.pmb_launch`
using the installed environment's interpreter.

## Build a candidate

The standard build backend is pinned by `pyproject.toml`. Prepare a
clean checkout copy, a dedicated build environment with the pinned
requirements, and a separate output directory. Acquire any build
dependency wheels from a trusted source and check them before an
offline build. The release package contains a standard source
distribution and universal pure-Python wheel. Use a fixed
`SOURCE_DATE_EPOCH` and an independent clean copy for each build.
The release verification procedure compares the artifacts byte-for-byte
and confirms that the source tarball can build the same wheel.

The source manifest explicitly lists every intended runtime file and
fictional fixture. The wheel package selection is also explicit.
Review any addition to those lists, confirm the generated archives'
member lists and inspect the installed package manifest before release.
Do all builds in disposable copies to keep generated build, metadata and
archive files out of the candidate source checkout.

For a manual build in such a copy with the pinned build dependencies
already installed:

```sh
python -m pip --isolated wheel --no-deps --no-index --no-build-isolation --wheel-dir /path/to/output .
python setup.py sdist --dist-dir /path/to/output
```

The core release checks include offline wheel installation, manifest
verification, the fictional demo, the 23-tool catalog and a local
stdio exchange. These checks exercise the protocol independently of
any named assistant client.

## MCP registry launch

`personal-memory-builder serve-demo` is a stdio-only MCP launch
that builds a temporary fictional archive. Private archives require
the guided connection path and are excluded from the registry launch.
The package description includes the planned namespace ownership marker;
the package and registry namespace require approval and actual ownership
verification before distribution.
