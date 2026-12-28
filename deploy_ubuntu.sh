#!/usr/bin/env bash
# 一键部署「可转债每日雷达 · 安全服务端版」到 Ubuntu / Debian 云服务器
# 用法：sudo bash deploy_ubuntu.sh
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
SERVICE_NAME="cb-radar"
PORT="${CB_PORT:-8765}"
HOST="${CB_HOST:-0.0.0.0}"

echo "============================================================"
echo "  部署 可转债每日雷达 (CB Radar Server)"
echo "  目录: ${APP_DIR} | 监听: ${HOST}:${PORT}"
echo "============================================================"

if ! command -v python3 >/dev/null 2>&1; then
  echo "正在安装 Python 3..."
  apt-get update -y && apt-get install -y python3
fi

# 首次预抓取一次全市场数据，同时生成随机管理员密码
python3 -X utf8 "${APP_DIR}/server.py" --fetch-now

cat >/etc/systemd/system/${SERVICE_NAME}.service <<EOF
[Unit]
Description=CB Radar Secure Cloud Server
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=${APP_DIR}
Environment=PYTHONUTF8=1
Environment=CB_HOST=${HOST}
Environment=CB_PORT=${PORT}
ExecStart=/usr/bin/python3 -X utf8 ${APP_DIR}/server.py --host ${HOST} --port ${PORT}
Restart=always
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable "${SERVICE_NAME}"
systemctl restart "${SERVICE_NAME}"
sleep 1.5

echo ""
echo "部署完成！服务状态如下："
systemctl --no-pager status "${SERVICE_NAME}" | head -n 15
echo ""
echo "查看首次生成的管理员密码请执行："
echo "  journalctl -u ${SERVICE_NAME} -n 30 --no-pager"
echo "或在任意时候重置管理员密码："
echo "  python3 ${APP_DIR}/server.py --reset-password '你的强密码(至少8位)'"
