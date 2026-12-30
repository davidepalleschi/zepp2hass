"""Run the tests with `python -m tests [pytest arguments]`.

Home Assistant has to be imported before pytest, otherwise the httpx aliasing
in the Home Assistant test helpers fails.
"""
import sys

import homeassistant  # noqa: F401

import pytest

sys.exit(pytest.main(sys.argv[1:]))
