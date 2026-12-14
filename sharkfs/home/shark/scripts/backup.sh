#!/bin/bash
# backup.sh - archive the Documents folder
STAMP=$(date +%Y%m%d)
tar -czf ~/backup-$STAMP.tar.gz ~/Documents
echo "Backup written to ~/backup-$STAMP.tar.gz"
