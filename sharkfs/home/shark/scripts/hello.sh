#!/bin/bash
# hello.sh - your first SharkOS script
NAME="Shark"
echo "Hello, $NAME! Welcome to SharkOS."
echo "Today is $(date +%A)."
echo "You are logged in as: $(whoami)"
for i in 1 2 3; do
    echo "  counting... $i"
done
echo "Done."
