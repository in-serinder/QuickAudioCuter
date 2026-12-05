@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ==================================================
echo   QuickAudioCuter 发布构建
echo   1) 目录版    release\QuickAudioCuter\        (直接运行)
echo   2) 便携 exe  release\QuickAudioCuter-Portable-1.0.0.exe
echo   3) 便携 zip  release\QuickAudioCuter-1.0.0-portable.zip
echo   4) 安装包    release\QuickAudioCuter_Setup_1.0.0.zip
echo                  解压后运行 QuickAudioCuter_Setup_1.0.0.exe
echo ==================================================
echo.

python -m pip install --disable-pip-version-check -q pyinstaller || goto :err
python tools\build_release.py %* || goto :err

echo.
echo 构建完成，产物在 release\ 目录。
pause
exit /b 0

:err
echo.
echo 构建失败，请查看上面的错误信息。
pause
exit /b 1
