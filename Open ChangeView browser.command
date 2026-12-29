#!/bin/bash
# Opens the separate browser window that the AI can use for web pages.
# Double-click on a Mac. On Linux run:  bash "Open ChangeView browser.command"
apppy="$HOME/.changeview/app/bin/python"
if [ -x "$apppy" ]; then
    "$apppy" -P -m changeview browser "$@"
else
    echo 'Run "Setup ChangeView" first.'
fi
echo
[ -n "$CHANGEVIEW_NO_PAUSE" ] || read -r -p "Press Enter to close this window. "
