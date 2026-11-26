@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "REPO=SantanaYure/sempausa-rpg"
set "DEST=https://github.com/%REPO%.git"

gh api user --jq .login | findstr /ix "SantanaYure" >nul
if errorlevel 1 (
  echo Verifique sua conexao e entre na conta SantanaYure com gh auth login.
  goto :failed
)

git rev-parse --verify HEAD >nul 2>&1
if errorlevel 1 (
  git add -- .env.example .gitignore .specs AGENTS.md backend docker-compose.yml frontend plan_v1.md pyproject.toml requirements.txt scripts start_dev.bat tests || goto :failed
  git commit -m "Adiciona a versao inicial do sempausa-rpg" || goto :failed
)
git show-ref --verify --quiet refs/heads/main || goto :failed

git remote get-url origin >nul 2>&1
if not errorlevel 1 (
  git remote get-url --push origin | findstr /ilx /c:"%DEST%" >nul
  if errorlevel 1 (
    echo O remoto origin aponta para outro endereco. Confira com git remote -v.
    goto :failed
  )
)

gh repo view "%REPO%" --json visibility >nul 2>&1
if errorlevel 1 (
  gh repo create "%REPO%" --private || goto :failed
)
gh repo view "%REPO%" --json visibility --jq .visibility | findstr /ix "PRIVATE" >nul
if errorlevel 1 (
  echo O envio foi interrompido porque a visibilidade privada nao foi confirmada.
  goto :failed
)
git remote get-url origin >nul 2>&1
if errorlevel 1 (
  git remote add origin "%DEST%" || goto :failed
)
git -c credential.helper= -c "credential.helper=!gh auth git-credential" push -u origin main || goto :failed
echo Projeto publicado em https://github.com/%REPO%
pause
exit /b 0

:failed
echo Publicacao nao concluida. Confira a mensagem acima.
pause
exit /b 1
