import sys

if sys.version_info < (3, 8):
    raise RuntimeError(
        "rogu requires Python 3.8+, but Passenger is running Python %s. "
        "Use cPanel's 'Setup Python App' (search 'python' in the cPanel search bar) "
        "and select Python 3.12, or ask your host to enable the CloudLinux Python selector."
        % sys.version.split()[0]
    )

from wsgi import application
