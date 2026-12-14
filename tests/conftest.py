"""Shared test configuration."""

from hypothesis import settings

# The property tests run a simulator per example; wall-clock deadlines only
# make the suite flaky on slow or busy machines.
settings.register_profile("default", deadline=None)
settings.load_profile("default")
