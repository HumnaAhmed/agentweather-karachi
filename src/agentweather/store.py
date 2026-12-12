import os

import hopsworks
from dotenv import load_dotenv


load_dotenv()


class HopsworksConfigurationError(RuntimeError):
    pass


def login():
    names = ("HOPSWORKS_API_KEY", "HOPSWORKS_PROJECT")
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        joined = ", ".join(missing)
        raise HopsworksConfigurationError(
            f"Missing required environment variables: {joined}."
        )

    project = os.environ["HOPSWORKS_PROJECT"]
    api_key = os.environ["HOPSWORKS_API_KEY"]
    host = os.environ.get("HOPSWORKS_HOST")
    if host:
        return hopsworks.login(
            host=host,
            port=443,
            project=project,
            api_key_value=api_key,
        )

    return hopsworks.login(project=project, api_key_value=api_key)