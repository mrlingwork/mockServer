@echo off
chcp 65001 >nul
REM ==========================================================================
REM  企查查开放平台 Mock 服务 —— Windows 启动脚本
REM  依赖：Python 3.6+（https://www.python.org/downloads/ 安装时勾选 Add to PATH）
REM
REM  用法：
REM     start.bat                  前台启动（HTTPS）
REM     start.bat --http -p 8080   明文 HTTP 调试模式
REM     start.bat --check          仅校验配置
REM     start.bat --gen-cert       重新生成自签名证书
REM ==========================================================================
setlocal
set "BASE_DIR=%~dp0"
cd /d "%BASE_DIR%"

set "PY="
if defined QCCMOCK_PYTHON (
    set "PY=%QCCMOCK_PYTHON%"
    goto :found
)
where python >nul 2>nul && (set "PY=python" & goto :found)
where python3 >nul 2>nul && (set "PY=python3" & goto :found)
where py >nul 2>nul && (set "PY=py -3" & goto :found)

echo [错误] 未检测到 Python，请安装 Python 3.6 及以上版本并加入 PATH。
echo        下载地址: https://www.python.org/downloads/
exit /b 1

:found
if not exist "%BASE_DIR%logs" mkdir "%BASE_DIR%logs"
if not exist "%BASE_DIR%certs" mkdir "%BASE_DIR%certs"

echo [信息] 使用解释器: %PY%
%PY% "%BASE_DIR%run.py" %*
endlocal
