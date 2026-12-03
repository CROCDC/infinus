#!/usr/bin/env sh
# Rewrite tests/screenshots/linux/, the baseline the pipeline compares against.
# Rendered in the app image, because only its fonts and Firefox match the
# pipeline's. A machine without docker gets the same render from the Gate
# workflow instead: a commit whose message carries UPDATE_SCREENSHOTS.
set -eu

IMAGE=${INFINUS_CI_IMAGE:-infinus-ci-screenshots:latest}
REPO=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)


if [ -n "${INFINUS_CI_PLATFORM:-}" ]; then
    set -- --platform "$INFINUS_CI_PLATFORM"
else
    set --
fi

echo "→ building $IMAGE"
docker buildx build "$@" --load -t "$IMAGE" "$REPO"

echo "→ rendering in $IMAGE"
status=0
docker run --rm "$@" \
    -v "$REPO/app:/app/app" -v "$REPO/tests:/app/tests" \
    -e UPDATE_SCREENSHOTS="${UPDATE_SCREENSHOTS:-changed}" -e SCREENSHOT_RENDERER=linux \
    "$IMAGE" sh -c 'python3 -m pytest -q --tb=line \
        tests/test_responsive.py' || status=$?

# The screenshots are written straight into the working tree through the mount,
# so they are there to review even when the run failed: an overflow assertion
# can fail long after the screenshots that would explain it were written.
echo "→ tests/screenshots/linux/ updated; review the diff before committing"
exit $status
