Pick pybind11 for Python C++ bindings, or nanobind for smaller binaries and faster builds. For a plain C library, use cffi, or ctypes for a small job.

How to choose:

- Existing C++ code, bound as it is: pybind11
- C++ code you can adapt, for smaller binaries and faster builds: nanobind
- A C library, with a C compiler when you build: cffi
- A few C functions, with nothing to install or compile: ctypes

### pybind11

Pick pybind11 to use existing C++ code from Python without reshaping it first. It's a [header-only library](https://github.com/pybind/pybind11) that exposes C++ types in Python, and Python types in C++. It covers cases nanobind [leaves out by design](https://nanobind.readthedocs.io/en/latest/porting.html#removed-features), like classes with multiple C++ bases, or Python embedded in an executable. Build your module with CMake, where [`pybind11_add_module()`](https://pybind11.readthedocs.io/en/latest/compiling.html) handles the details for each platform.

### nanobind

Pick nanobind over pybind11 when you can adapt your C++ code to it. It's by the same author, and it supports [a smaller subset of C++](https://nanobind.readthedocs.io/en/latest/why.html). In return, your bindings [compile faster and take less space](https://nanobind.readthedocs.io/en/latest/index.html). Its API is close to pybind11's, so you can port existing bindings. For new ones, start from [the nanobind_example repository](https://nanobind.readthedocs.io/en/latest/packaging.html), which already follows its recommended practices.

### cffi

Pick cffi for a C library once you need more than a few functions from it. For C++, use pybind11 or nanobind, since cffi has [no C++ support](https://cffi.readthedocs.io/en/latest/goals.html). You describe the library with [C-like declarations](https://cffi.readthedocs.io/en/latest/index.html), often copied from its header files. Use [API mode](https://cffi.readthedocs.io/en/latest/overview.html#abi-versus-api), which its docs highly recommend: the C compiler then warns you when you misdeclare a function. It's also [the recommended way to use C libraries on PyPy](https://cffi.readthedocs.io/en/latest/installation.html).

### ctypes

Pick ctypes to call a few functions in a C shared library. It's in the standard library, so there is nothing to install or compile. However, [nothing checks your declarations against the library](https://packaging.python.org/en/latest/guides/packaging-binary-extensions/), and a wrong one can crash Python. Set [`argtypes` and `restype`](https://docs.python.org/3/library/ctypes.html) on each function you call.

### Before you write a C extension

If you only need to call C functions, Python's docs say to [consider ctypes or cffi](https://docs.python.org/3/extending/index.html) instead of writing your own C code. They work on more Python implementations.
