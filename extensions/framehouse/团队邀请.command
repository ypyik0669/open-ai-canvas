#!/bin/zsh
set -eu
service="$HOME/Library/Application Support/FramehouseStudio"
export FRAMEHOUSE_DATA="$service/team"
export FRAMEHOUSE_PROVIDER_DIR="$service/providers"
server="$service/deployment/current/app/team_server.py"
[[ -f "$server" ]] || server="$service/app/team_server.py"
if [[ ! -f "$server" ]]; then
  print "这台 Mac 上还没有已部署的团队工作室。"; exit 1
fi
read 'member?成员名称：'
[[ -n "$member" ]] || exit 1
read 'action?输入 1 生成七天一次性邀请，输入 2 撤销该成员所有邀请与会话：'
case "$action" in
  1) /usr/bin/python3 -B "$server" --invite "$member";;
  2) /usr/bin/python3 -B "$server" --revoke "$member"; print "已撤销。";;
  *) print "未执行操作。";;
esac
