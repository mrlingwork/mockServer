@echo off
chcp 65001 >nul
REM ==========================================================================
REM  生成自签名 HTTPS 证书（Windows）
REM  用法: tools\gen_cert.bat [CN] [有效天数]
REM  说明: 需要系统中存在 openssl（Git for Windows 自带，路径通常为
REM        C:\Program Files\Git\usr\bin\openssl.exe）
REM        若无 openssl，可直接运行 `python run.py --gen-cert`
REM ==========================================================================
setlocal
set "BASE_DIR=%~dp0.."
set "CERT_DIR=%BASE_DIR%\certs"
set "CN=%~1"
if "%CN%"=="" set "CN=localhost"
set "DAYS=%~2"
if "%DAYS%"=="" set "DAYS=3650"

where openssl >nul 2>nul
if errorlevel 1 (
    if exist "C:\Program Files\Git\usr\bin\openssl.exe" (
        set "OPENSSL=C:\Program Files\Git\usr\bin\openssl.exe"
    ) else (
        echo [错误] 未找到 openssl。请安装 Git for Windows，或改用: python run.py --gen-cert
        exit /b 1
    )
) else (
    set "OPENSSL=openssl"
)

if not exist "%CERT_DIR%" mkdir "%CERT_DIR%"

"%OPENSSL%" req -x509 -newkey rsa:2048 -nodes ^
  -keyout "%CERT_DIR%\server.key" -out "%CERT_DIR%\server.crt" ^
  -days %DAYS% ^
  -subj "/C=CN/ST=Jiangsu/L=Suzhou/O=QCC Mock Server/OU=Dev/CN=%CN%" ^
  -addext "subjectAltName=DNS:localhost,DNS:%CN%,DNS:api.qichacha.com,IP:127.0.0.1"

if errorlevel 1 (
    echo [提示] 兼容模式重试...
    "%OPENSSL%" req -x509 -newkey rsa:2048 -nodes ^
      -keyout "%CERT_DIR%\server.key" -out "%CERT_DIR%\server.crt" ^
      -days %DAYS% ^
      -subj "/C=CN/ST=Jiangsu/L=Suzhou/O=QCC Mock Server/OU=Dev/CN=%CN%"
)

echo [完成] %CERT_DIR%\server.crt
echo [完成] %CERT_DIR%\server.key
endlocal
