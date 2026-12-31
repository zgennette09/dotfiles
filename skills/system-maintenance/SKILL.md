---
name: system-maintenance
description: Inspect package updates, dependencies, disk space, Btrfs snapshots and system health on CachyOS.
---
Use installed package and system tools (`pacman -Q`, `df -h`, `findmnt`, `snapper list`) and targeted logs. Inspect recent package transactions before suggesting changes. Check snapshot coverage and preserve repository-tracked configurations. Do not assume root snapshots include home. Follow the user's authorization for package or service changes; verify state afterward and report recovery steps when relevant.
