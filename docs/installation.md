# Installation

Use standard CPython 3.10 or later. Install in your application's virtual
environment to keep its dependencies separate.

## Install with pip

```sh
python -m pip install pyjuicebox
```

When a compatible wheel is available, pip installs the compiled extension
automatically. The release wheels target these platforms:

| Platform | Architectures |
| --- | --- |
| Linux with glibc 2.28 or later | x86-64 and ARM64 |
| macOS | Intel and Apple silicon |
| Windows | x86-64 |

If pip selects a source archive, install the prerequisites below and run
the same command again. The source archive includes the required Juicebox SDK
files.

## Build prerequisites

Install [Rust with rustup](https://rustup.rs/), a C/C++ compiler, CMake 3.22
or later, Perl and libclang. The project selects its Rust toolchain automatically.

On Ubuntu, install the native tools and Python development files with:

```sh
sudo apt-get install build-essential clang libclang-dev cmake perl pkg-config python3-dev python3-venv git
```

On macOS, install the Xcode command line tools and CMake. On Windows, use
Visual Studio Build Tools with the C++ workload, LLVM and NASM.

## Install from a Git checkout

From the project root, fetch the SDK and install into the active environment:

```sh
git submodule update --init sdk
python -m pip install .
```

To create a wheel for another machine with a compatible platform, run
`python -m pip wheel --no-deps --wheel-dir dist .` from the same directory.

Continue to [Get started](index.md) to recover a key.
