#!/bin/bash
# Saved Cloud Assistant command. The two custom parameters are data, not shell arguments.
set -eu
exec /usr/bin/python3 -I /opt/jumoon/uat/release.py <<'JUMOON_RELEASE'
{{sha}}
{{app_digest}}
JUMOON_RELEASE
