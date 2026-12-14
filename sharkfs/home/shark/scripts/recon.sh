#!/bin/bash
# recon.sh - quick lab reconnaissance (authorized targets only!)
TARGET=${1:-192.168.1.1}
echo "[*] Starting recon on $TARGET"
whois example.com | head -n 5
nmap -F $TARGET
echo "[+] Recon finished"
