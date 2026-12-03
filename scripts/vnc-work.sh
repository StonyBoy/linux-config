#! /bin/bash
# -*-sh-*-
# start a tunnel via ssh and use vnc via that
#
HOST=${1:-den-dl-m31857}
ssh -4 -N -L 127.0.0.1:5900:127.0.0.1:5900 "$HOST" &
wlvncc -i localhost
