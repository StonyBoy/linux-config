#!/usr/local/pyvenv/steen/bin/python3

# Steen Hegelund
# Time-Stamp: 2025-Apr-09 20:04
# vim: set ts=4 sw=4 sts=4 tw=120 cc=120 et ft=python :

import argparse
import subprocess
import re
import json
import time

SECS_PER_DAY = 86400
SECS_PER_HOUR = 3600
SECS_PER_MINUTE = 60
SERVICE_GLYPH = chr(0xf013)  # nf-fa-cog
TIMER_GLYPH = chr(0xf017)  # nf-fa-clock_o


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()

    parser.add_argument('--verbose', '-v', action='count', default=0)
    parser.add_argument('--user', '-u', nargs='*', default=[])
    parser.add_argument('--system', '-s', nargs='*', default=[])

    return parser.parse_args()


class UnitStatus:
    keyvalregex = re.compile(r'\s*(\S+):\s+(.*)')
    activeregex = re.compile(r'(\S+)\s+\((\S+)\)\s+since\s+([^;]+);\s+(.*)\s+ago')
    inactiveregex = re.compile(r'(\S+)\s+(.*)')
    tasksregex = re.compile(r'(\S+)\s+\(\S+\s+(\S+)\)')
    triggerregex = re.compile(r'\S+\s+(\S+)')
    timerregex = re.compile(r'([^;]+);\s+(.*)\s+left')

    def __init__(self, name: str, user: bool = False):
        self.name = name
        self.state = ''
        self.tasks = ''
        self.memory = ''
        self.duration = ''
        self.trigger = ''
        self.timer = ''
        self.service = ''
        self.service_state = ''
        self.service_failed = False
        self.service_exited = 0
        self.started = self.read_started(user)
        lines = self.cmd(user)
        for line in lines:
            mt = self.keyvalregex.match(line)
            if mt:
                if mt[1] == 'Active':
                    self.parse_active(mt[2])
                if mt[1] == 'Tasks':
                    self.parse_tasks(mt[2])
                if mt[1] == 'Memory':
                    self.memory = mt[2]
                if mt[1] == 'TriggeredBy':
                    self.parse_trigger(mt[2])
                if mt[1] == 'Trigger':
                    self.parse_timer(mt[2])
        if name.endswith('.timer'):
            self.read_service(user)

    def cmd(self, user: bool) -> list[str]:
        cmd = ['systemctl', 'status', self.name]
        if user:
            cmd = ['systemctl', '--user', 'status', self.name]

        cp = subprocess.run(cmd, capture_output=True)
        return cp.stdout.decode().split('\n')

    def show(self, name: str, props: list[str], user: bool) -> dict[str, str]:
        cmd = ['systemctl', 'show', '--timestamp=unix', '-p', ','.join(props), name]
        if user:
            cmd.insert(1, '--user')
        out = subprocess.run(cmd, capture_output=True).stdout.decode()
        return dict(line.split('=', 1) for line in out.splitlines() if '=' in line)

    def parse_timestamp(self, text: str) -> int:
        # unix time from '@<secs>', 0 when unknown.
        return int(text[1:]) if re.fullmatch(r'@\d+', text) else 0

    def read_started(self, user: bool) -> int:
        # unix time the unit became active, 0 when unknown.
        props = self.show(self.name, ['ActiveEnterTimestamp'], user)
        return self.parse_timestamp(props.get('ActiveEnterTimestamp', ''))

    def read_service(self, user: bool):
        # state and last result of the service the timer runs.
        self.service = self.show(self.name, ['Unit'], user).get('Unit', '')
        if not self.service:
            return
        props = self.show(self.service, ['LoadState', 'ActiveState', 'Result', 'ExecMainExitTimestamp'], user)
        self.service_exited = self.parse_timestamp(props.get('ExecMainExitTimestamp', ''))
        state = props.get('ActiveState', '')
        result = props.get('Result', '')
        if props.get('LoadState') != 'loaded':
            self.service_state = props.get('LoadState', '')
            self.service_failed = True
        elif state == 'failed' or result not in ('', 'success'):
            self.service_state = f'failed: {result}'
            self.service_failed = True
        elif state in ('active', 'activating', 'reloading', 'deactivating'):
            self.service_state = 'running'
        else:
            self.service_state = 'ok' if self.service_exited else 'not run'

    def elapsed(self, since: int) -> str:
        # same format as the hostinfo widget: days, hours, minutes.
        secs = max(0, int(time.time()) - since)
        sep = chr(0xf104)
        days = secs // SECS_PER_DAY
        hours = secs % SECS_PER_DAY // SECS_PER_HOUR
        minutes = secs % SECS_PER_HOUR // SECS_PER_MINUTE
        return f'{days}{sep}{hours:>02}{sep}{minutes:>02}'

    def parse_active(self, text: str):
        mt = self.activeregex.match(text)
        if mt:
            self.state = mt[2]
            self.duration = mt[4]
            return
        mt = self.inactiveregex.match(text)
        if mt:
            self.state = mt[1]
            self.duration = mt[2]

    def parse_tasks(self, text: str):
        mt = self.tasksregex.match(text)
        if mt:
            self.tasks = mt[1]

    def parse_trigger(self, text: str):
        mt = self.triggerregex.match(text)
        if mt:
            self.trigger = mt[1]

    def parse_timer(self, text: str):
        mt = self.timerregex.match(text)
        if mt:
            self.timer = mt[2]

    def __str__(self):
        result = f'{self.name} {self.state}'
        if self.duration:
            result += f' dur: {self.duration}'
        if self.tasks:
            result += f' tsk: {self.tasks}'
        if self.memory:
            result += f' mem: {self.memory}'
        if self.trigger:
            result += f' trg: {self.trigger}'
        if self.timer:
            result += f' tmr: {self.timer}'
        if self.service:
            result += f' svc: {self.service} {self.service_state}'
        return result

    def tooltip(self) -> str:
        if self.name.endswith('.timer'):
            return self.timer_tooltip()
        title = f'{SERVICE_GLYPH} <span foreground="#f1c40f">{self.name.replace(".service", "")}</span>'
        if self.state in ('running', 'waiting') and self.started:
            return f'{title} <span foreground="#58d68d">{self.elapsed(self.started)}</span>\n'
        return f'{title} <span foreground="#ec7063">{self.state}</span>\n' if self.state else ''

    def timer_tooltip(self) -> str:
        # one line for the service run by the timer, with time since last exit.
        name = self.service.replace('.service', '') or self.name.replace('.timer', '')
        failed = self.service_failed
        text = self.service_state
        if self.service_exited and text != 'running':
            text += f' {self.elapsed(self.service_exited)} ago'
        if self.state not in ('waiting', 'running', 'elapsed'):
            failed = True
            text = f'timer {self.state}'
        color = '#ec7063' if failed else '#58d68d'
        return f'{TIMER_GLYPH} <span foreground="#f1c40f">{name}</span> <span foreground="{color}">{text}</span>\n'


class UnitList:
    def __init__(self):
        self.units = []

    def append(self, unit: UnitStatus):
        self.units.append(unit)

    def __len__(self):
        return len(self.units)

    def dump(self):
        for unit in self.units:
            print(unit)

    def combine(self):
        text = ''
        tooltip = ''
        cls = 'ok'
        if len(self.units):
            text = 'OK'
        for unit in self.units:
            tooltip += unit.tooltip()
            if unit.service_failed:
                text = f'Unit: {unit.service} {unit.service_state}'
                cls = 'error'
            if unit.state == 'starting':
                text = f'Unit: {unit.name} {unit.state}'
                cls = 'warning'
            elif len(unit.trigger) == 0:
                if unit.state == 'dead' or unit.state == 'inactive' or unit.state == 'failed':
                    text = f'Unit: {unit.name} {unit.state}'
                    cls = 'error'
        return {'text': text, 'tooltip': tooltip, 'class': cls}


def get_unit_status(args: argparse.Namespace):
    units = UnitList()
    if args.system:
        for sys in args.system:
            units.append(UnitStatus(sys))
    if args.user:
        for usr in args.user:
            units.append(UnitStatus(usr, True))

    if len(units) == 0:
        print(json.dumps({'text': '', 'tooltip': '', 'class': 'custom-systemd_unit', 'percentage': 0}))
    else:
        if args.verbose:
            units.dump()
        print(json.dumps(units.combine()))


def main():
    args = parse_arguments()
    get_unit_status(args)


if __name__ == '__main__':
    main()
