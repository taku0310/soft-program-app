# SPDX-License-Identifier: Apache-2.0
import os

import pytest


def pytest_runtest_setup(item):
    # A skip would look like a pass where the build was forgotten.
    if item.get_closest_marker("plc") and not os.environ.get("SOFTPLC_BUILD_DIR"):
        pytest.fail("set SOFTPLC_BUILD_DIR to the folder of a built softplc", pytrace=False)
