set -eu
cd /opt/homework-bot
umask 022
cat >/etc/systemd/system/homework-agent.service <<'UNIT'
[Unit]
Description=Homework isolated document and chat worker
After=docker.service network-online.target
Requires=docker.service
ConditionFileNotEmpty=/etc/homework-bot/cpr.key
StartLimitIntervalSec=600
StartLimitBurst=3
[Service]
ExecStartPre=/bin/bash /opt/homework-bot/service.sh probe
ExecStart=/bin/bash /opt/homework-bot/service.sh run
ExecStartPost=/usr/bin/systemctl --no-block start homework-relay.service
ExecStop=/usr/bin/docker stop -t 15 homework-agent
ExecStopPost=/usr/bin/rm -f /run/homework-cpr.key
Restart=on-failure
RestartSec=60
TimeoutStartSec=280
[Install]
WantedBy=multi-user.target
UNIT
cat >/etc/systemd/system/homework-agent.path <<'UNIT'
[Unit]
Description=Activate only after provisioning the dedicated key
[Path]
PathChanged=/etc/homework-bot/cpr.key
Unit=homework-agent.service
[Install]
WantedBy=multi-user.target
UNIT
cat >/etc/systemd/system/homework-relay.service <<'UNIT'
[Unit]
Description=Bound homework WeChat relay
After=docker.service
Requires=docker.service
[Service]
ExecStart=/usr/bin/python3 -IBu /opt/homework-bot/bridge.py
Restart=on-failure
RestartSec=15
ProtectSystem=strict
ReadWritePaths=/etc/homework-bot /var/lib/homework-bot
PrivateTmp=true
ProtectHome=true
NoNewPrivileges=true
UMask=0077
[Install]
WantedBy=multi-user.target
UNIT
cat >/etc/systemd/system/homework-expiry.service <<'UNIT'
[Unit]
Description=Expire only homework files and private history
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -IB /opt/homework-bot/expiry.py
ProtectSystem=strict
ReadWritePaths=/etc/homework-bot/archive /var/lib/homework-bot
ProtectHome=true
NoNewPrivileges=true
UNIT
cat >/etc/systemd/system/homework-expiry.timer <<'UNIT'
[Timer]
OnCalendar=hourly
Persistent=true
[Install]
WantedBy=timers.target
UNIT
systemd-analyze verify /etc/systemd/system/homework-{agent.service,agent.path,relay.service,expiry.service,expiry.timer}
systemctl daemon-reload
systemctl enable --now homework-expiry.timer homework-agent.path
systemctl enable homework-agent.service
systemctl start homework-expiry.service
if test -s /etc/homework-bot/cpr.key;then systemctl start --no-block homework-agent;fi
