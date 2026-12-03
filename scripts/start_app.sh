#!/bin/bash
# Start one app as a transient systemd user unit; usage: start_app.sh [firefox|evolution|spotify|teams]

app="${1:-firefox}"

case "$app" in
firefox)   cmd=(firefox) ;;
evolution) cmd=(evolution) ;;
spotify)   cmd=(spotify --enable-features=UseOzonePlatform --ozone-platform=wayland) ;;
teams)     cmd=(--slice=isolate.slice teams-for-linux) ;;
*)
	echo "Unknown app: $app" >&2
	echo "Usage: ${0##*/} [firefox|evolution|spotify|teams]" >&2
	exit 1
	;;
esac

# Do nothing when the unit is already running
if systemctl --user is-active --quiet "$app.service"; then
	echo "$app is already running" >&2
	exit 0
fi

# Clear a leftover failed unit with the same name
systemctl --user reset-failed "$app.service" 2>/dev/null

exec systemd-run --user --unit="$app" "${cmd[@]}"
