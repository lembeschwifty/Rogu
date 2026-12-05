import sys

if sys.version_info < (3, 6):
    raise RuntimeError(
        "rogu requires Python 3.6+, but Passenger is running Python %s. "
        "Use cPanel's 'Setup Python App' (search 'python' in the cPanel search bar) "
        "and select the newest Python 3 available."
        % sys.version.split()[0]
    )

from wsgi import application
