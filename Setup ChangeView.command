#!/bin/bash
# Double-click to set up ChangeView on a Mac. On Linux run:  bash "Setup ChangeView.command"
# Run it again any time to update or repair.
here="$(cd "$(dirname "$0")" && pwd)"
app="$HOME/.changeview/app"
apppy="$app/bin/python"

finish() {
    echo
    [ -n "$CHANGEVIEW_NO_PAUSE" ] || read -r -p "Press Enter to close this window. "
    exit "$1"
}

new_enough() {
    "$1" -P -c "import sys; sys.exit(sys.version_info < (3, 12))" >/dev/null 2>&1
}

[ -f "$here/pyproject.toml" ] || {
    echo "This file must stay in the ChangeView folder, next to the other files."
    finish 1
}

echo "Setting up ChangeView. This needs an internet connection."
echo
py=""
for name in python3.12 python3.13 python3.14 python3 \
            /opt/homebrew/bin/python3 /usr/local/bin/python3 \
            /Library/Frameworks/Python.framework/Versions/3.{12,13,14}/bin/python3; do
    if new_enough "$name"; then py="$name"; break; fi
done
if [ -z "$py" ]; then
    echo "Python 3.12 or newer was not found. Python is the free program that ChangeView runs on."
    echo "Install it from https://www.python.org/downloads/ and then run this file again."
    finish 1
fi

failed() {
    echo
    echo "Setting up did not finish. The message above says why. The usual reasons:"
    echo " - no internet connection"
    echo " - on Ubuntu or Debian, a part of Python is missing: sudo apt install python3-venv"
    finish 1
}

if ! "$apppy" -P -m pip --version >/dev/null 2>&1; then
    echo "Making a private space for ChangeView in $app"
    "$py" -P -m venv --clear "$app" || failed
fi
echo "Installing ChangeView. This can take a few minutes."
"$apppy" -P -m pip install --disable-pip-version-check --quiet "$here" || failed
echo
"$apppy" -P -m changeview setup "$@" || finish 1
if [ $# -eq 0 ]; then
    echo
    "$apppy" -P -m changeview check || finish 1
fi
finish 0
