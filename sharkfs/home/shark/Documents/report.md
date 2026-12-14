# Penetration Test Report - ACME Lab

**Tester:** shark
**Scope:** 192.168.56.0/24 (lab network, written authorization on file)

## Executive Summary
Three high severity issues were identified on the lab web server.

## Findings
| ID | Title                          | Severity |
|----|--------------------------------|----------|
| 1  | SQL injection in /login.php    | High     |
| 2  | Directory listing on /backup   | Medium   |
| 3  | Outdated Apache 2.4.49         | High     |

## Recommendations
- Use prepared statements.
- Disable `Options Indexes`.
- Patch Apache to the latest release.
