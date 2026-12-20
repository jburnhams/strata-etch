"""etch: the illustration service, stored as SVG and served as bitmap on demand."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("etch")  # pyproject.toml is the one place the version lives
except PackageNotFoundError:
    __version__ = "0+unknown"  # running from a source tree that was never installed
