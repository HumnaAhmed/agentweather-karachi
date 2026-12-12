from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import logging
import sys

from agentweather.store import HopsworksConfigurationError, login


logging.disable(logging.CRITICAL)


def main() -> int:
    try:
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            project = login()
            feature_groups = project.get_feature_store().get_feature_groups()
    except HopsworksConfigurationError as error:
        print(f"Hopsworks check failed: {error}", file=sys.stderr)
        return 1
    except Exception as error:
        print(
            "Hopsworks check failed: "
            f"{type(error).__name__}; details omitted to protect credentials.",
            file=sys.stderr,
        )
        return 1

    print(f"Project: {project.name}")
    print("Feature groups:")
    for feature_group in feature_groups:
        print(f"- {feature_group.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())