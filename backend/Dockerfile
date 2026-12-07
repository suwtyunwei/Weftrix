FROM python:3.13-slim

# ---- Node.js 24 + 全局 dsh CLI ----
# SDK 运行时需要系统 Node.js 与全局 @deepseek-ai/dsh（设置页的「dsh 升级」也依赖 npm）；
# dsh 0.2.2-rc.5 要求 Node.js >= 24.9.0，在镜像内预装后一键部署开箱即可切换 SDK 运行时。
ARG NODE_MAJOR=24
ARG DSH_VERSION=0.2.2-rc.5
# 国内构建默认走 npmmirror，可 --build-arg NPM_REGISTRY=https://registry.npmjs.org 覆盖
ARG NPM_REGISTRY=https://registry.npmmirror.com
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates gnupg \
    && curl -fsSL "https://deb.nodesource.com/setup_${NODE_MAJOR}.x" | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
# 国内构建默认走阿里云 PyPI 镜像，可 --build-arg PIP_INDEX_URL=https://pypi.org/simple 覆盖
ARG PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple
COPY requirements.txt .
RUN pip install --no-cache-dir -i "${PIP_INDEX_URL}" -r requirements.txt

# pip 的 deepseek-harness-runtime-bin 自带一个内置 CLI（0.2.2-rc.2）用于兜底；
# 这里用已验证的 npm 版覆盖同名入口，保证「设置 → 平台配置 → dsh 升级」可正常在线升级。
# npm 11 默认跳过依赖的 install 脚本，dsh 的原生依赖（node-pty / koffi 等）必须显式放行，
# 否则 SDK 运行时启动子进程 / 终端时会失败。
RUN rm -f /usr/local/bin/dsh \
    && npm install -g --registry="${NPM_REGISTRY}" \
        --allow-scripts=@deepseek-ai/dsh-subprocess-local,koffi,node-pty,protobufjs \
        "@deepseek-ai/dsh@${DSH_VERSION}" \
    && npm cache clean --force

COPY app ./app
EXPOSE 8000
# 数据目录（SQLite / dsh_home / workspace）以卷持久化
VOLUME ["/data"]
ENV AIOPS_DATA_DIR=/data \
    AIOPS_DATABASE_URL=sqlite:////data/aiops.db \
    AIOPS_DSH_HOME=/data/dsh_home \
    AIOPS_WORKSPACE=/data/workspace
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
