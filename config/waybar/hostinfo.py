#!/usr/local/pyvenv/steen/bin/python3

import os
import time
import json
import posix

SECS_PER_DAY = 86400
SECS_PER_HOUR = 3600
SECS_PER_MINUTE = 60


def show_host_info(uname: posix.uname_result, secs: int):
    sep = chr(0xf104)
    days = secs // SECS_PER_DAY
    remainder = secs % SECS_PER_DAY
    hours = remainder // SECS_PER_HOUR
    minutes = remainder % SECS_PER_HOUR // SECS_PER_MINUTE

    text = f"<b>{uname.nodename}</b>: {days}{sep}{hours:>02}{sep}{minutes:>02}"
    label = '<span foreground="#f1c40f">{}</span>'
    tooltip = (f"<b>Host Information:</b>\n"
               f"  {label.format('Hostname:')} <span foreground=\"#85c1e9\">{uname.nodename}</span>\n"
               f"  {label.format('Release:')} {uname.release}\n"
               f"  {label.format('Uptime:')} <span foreground=\"#58d68d\">{days} days {hours} hours {minutes} minutes</span>")
    res = {"text": text, "tooltip": tooltip, "class": "custom-hostinfo", "percentage": 100}

    print(json.dumps(res))


def get_host_info():
    show_host_info(os.uname(), int(time.clock_gettime(time.CLOCK_BOOTTIME)))


def main():
    get_host_info()


if __name__ == '__main__':
    main()
