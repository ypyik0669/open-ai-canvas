#!/bin/zsh
cd "${0:A:h}" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
echo "本机导演模型 · Qwen2.5 1.5B"
echo "首次安装约下载 1.12 GB；已安装时会校验现有文件。"
python3 -B local_model.py install || exit 1
echo "安装就绪。在 Framehouse 的模型设置中点击「启用本机模型」即可。"
