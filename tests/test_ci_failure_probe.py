import pytest


def test_temporary_ci_failure_probe():
    pytest.fail("intentional temporary failure probe for v3ci")
