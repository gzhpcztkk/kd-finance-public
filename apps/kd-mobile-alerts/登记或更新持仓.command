#!/bin/zsh
cd "$HOME/Library/Application Support/KD-Mobile-Alerts/runtime" || exit 1
exec /opt/homebrew/bin/python3 apps/kd-mobile-alerts/monitor.py positions
