#!/bin/sh
# Offline T10 validation. No Node, network, package install or paid model required.
set -eu
cd "$(dirname "$0")"
python3 test-automation-priority.py
python3 test-automation-calendar-lead.py
python3 src/tests/test_automation_secondary.py
python3 -m unittest discover -s src/tests -p 'test_agent_cli_route.py'
python3 src/tests/test_t10_cli_all.py
