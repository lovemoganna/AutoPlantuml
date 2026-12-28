@echo off
setlocal
set "ROOT_DIR=%~dp0"
where java >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Java 11+ runtime ^('java'^) not found in PATH.
  exit /b 1
)
pushd "%ROOT_DIR%"
java -Dfile.encoding=UTF-8 -cp "utils\src\plantuml.jar" "scripts\AutoPlantStandalone.java" %*
set "EXIT_CODE=%ERRORLEVEL%"
popd
exit /b %EXIT_CODE%
