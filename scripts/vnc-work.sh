#! /bin/bash
# -*-sh-*-
# start a tunnel via ssh and use vnc via that
#
HOST=${1:-den-dl-m31857}
ssh -4 -N -L 127.0.0.1:5900:127.0.0.1:5900 "$HOST" &
SSH_PID=$!
trap 'kill $SSH_PID 2>/dev/null' EXIT
# wait until the tunnel listens on port 5900
until ss -ltn 'sport = :5900' | grep -q LISTEN; do
    kill -0 $SSH_PID 2>/dev/null || { echo "ssh tunnel failed" >&2; exit 1; }
    sleep 0.2
done
wlvncc -i localhost
