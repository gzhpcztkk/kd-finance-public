#!/bin/zsh
cd "$HOME/Library/Application Support/KD-Mobile-Alerts/runtime" || exit 1
/opt/homebrew/bin/python3 apps/kd-mobile-alerts/monitor.py status
read -r '?按回车关闭。'
