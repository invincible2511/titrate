---
title: Disk filled up with logs on the worker hosts
description: Outage where log rotation stopped and the disk filled
type: root-cause
tags: [incident, disk, logging]
---
Worker hosts stopped processing jobs; writes failed with no space left on device.
/var/log was 95 percent of the disk. logrotate had been broken since a config change renamed the app log file.
Immediate fix: truncated the large file (truncate -s 0, not rm, because the process held it open).
Permanent fix: repaired the rotate config, added a disk usage alert at 80 percent, and moved app logs to stdout for the collector.
