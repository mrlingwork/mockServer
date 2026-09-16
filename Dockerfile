# 通用容器部署文件（Render / 本地 Docker 等）
# 注意：本服务的应用代码（src/ 下所有 .py）无需任何改动即可部署。
# config/server.json 默认 host=0.0.0.0 / port=8087 / https=false；
# 云平台（如 Render）会注入 $PORT 环境变量，下方 CMD 优先使用它，
# 通过既有的 QCCMOCK_PORT 环境变量映射（confloader.py）生效，应用代码零改动。

FROM python:3.11-slim

# 以非 root 用户运行，避免权限问题
RUN useradd -m -u 1000 user

ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH

USER user
WORKDIR /home/user/app

# 复制整个项目（.dockerignore 已排除缓存/备份/无关文件）
COPY --chown=user . /home/user/app

# 本服务零第三方依赖（仅 Python 3 标准库），无需 pip install

# 本地默认 8087；云平台注入 $PORT 时自动跟随（如 Render 的 10000）
EXPOSE 8087

# 明文 HTTP 已由 config/server.json 的 https:false 控制，平台外层负责 HTTPS 终止
CMD ["sh", "-c", "QCCMOCK_PORT=${PORT:-8087} exec python run.py"]
