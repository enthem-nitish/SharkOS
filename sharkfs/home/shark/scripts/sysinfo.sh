#!/bin/bash
echo "==== System info ===="
echo "Host:   $(hostname)"
echo "Kernel: $(uname -r)"
echo "Uptime: $(uptime -p)"
if [ -d /home/shark ]; then
    echo "Home directory exists"
fi
