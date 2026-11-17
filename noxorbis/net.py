"""One place for the app's outgoing HTTP requests."""

import requests


def get(url, params=None, timeout=8, attempts=2):
    """GET a URL, trying again if the connection drops or times out.

    Raises requests.RequestException if it still fails, or if the server
    answers with an error status.
    """
    for attempt in range(attempts):
        try:
            response = requests.get(url, params=params, timeout=timeout)
        except (requests.ConnectionError, requests.Timeout):
            if attempt == attempts - 1:
                raise
        else:
            response.raise_for_status()
            return response
