# K3s host log retention

Run `ansible-playbook playbooks/cluster/host-log-retention.yml --limit node2 --check` before the pilot. Review archive preservation needs before applying. Apply to one worker first, then the other nodes in sequence. Use `tests/host_log_retention.py` as root on a Linux host with logrotate and the adm group to check size-based rotation in a temporary directory.

The distribution timer still runs daily. A second timer checks only the rsyslog policy every five minutes using the same state file and lock. The policy retains weekly rotation, four archives and delayed compression. The 100 MiB threshold applies per file at check time. A fast burst can exceed it between checks. The first archive remains uncompressed until the next rotation.

The journal drop-in sets a 2 GiB persistent budget, 8 GiB free-space reserve and 256 MiB runtime budget. Journald can expire archives when enforcing limits. Active files may temporarily exceed the budget. No forced rotation or journal vacuum is part of the playbook.

After each host, check `systemctl list-timers vanlab-rsyslog.timer`, `journalctl --disk-usage`, and `logrotate --debug /etc/logrotate.conf`. Verify a unique test message in both the journal and syslog. Verify Kubernetes readiness and etcd health before changing another control-plane host.

For rollback, disable and stop vanlab-rsyslog.timer. Restore /var/backups/vanlab-rsyslog.original to /etc/logrotate.d/rsyslog, move the managed journal drop-in outside journald.conf.d and restart systemd-journald. Check logging again. Configuration rollback cannot recover expired archives.
