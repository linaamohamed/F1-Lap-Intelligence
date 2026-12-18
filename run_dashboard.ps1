# Starts the F1 Lap Intelligence dashboard with the right Java and Python.
#   Run:  powershell -ExecutionPolicy Bypass -File run_dashboard.ps1     (or double-click run_dashboard.bat)
#   Optional: -NoIntro  opens the dashboard without the start-lights intro.
param([switch]$NoIntro, [switch]$NoBrowser)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Python environment missing: create it with  py -3.12 -m venv .venv  then  .venv\Scripts\python -m pip install -r requirements.txt" }

# Java 17 — portable Temurin JDK installed for this project, else whatever JAVA_HOME / PATH has
$jdk = Get-ChildItem "$env:LOCALAPPDATA\Programs\f1java" -Directory -Filter "jdk-17*" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($jdk) { $env:JAVA_HOME = $jdk.FullName; $env:Path = "$($jdk.FullName)\bin;$env:Path" }
if (-not (Get-Command java -ErrorAction SilentlyContinue)) { throw "Java 17 not found. Install Temurin 17 from adoptium.net." }

# Windows shortens long user names in TEMP (C:\Users\SOLUTI~1\...). Java's internal Unix-socket pipe cannot
# connect through such 8.3 paths ("Unable to establish loopback connection"), so give Java a full-path temp dir.
$tmp = Join-Path $HOME ".f1tmp"
New-Item -ItemType Directory -Force $tmp | Out-Null
$env:TEMP = $tmp; $env:TMP = $tmp
$env:JAVA_TOOL_OPTIONS = "-Djdk.net.unixdomain.tmpdir=$tmp"

# Spark's Python workers must use the same Python 3.12 as the driver (the default 'python' on PATH may be 3.15)
$env:PYSPARK_PYTHON = $py
$env:PYSPARK_DRIVER_PYTHON = $py

Set-Location $root
Write-Host "Starting F1 Lap Intelligence ... first start builds the Spark data (~1 min). Press Ctrl+C to stop." -ForegroundColor Red
$args_ = @("-m", "streamlit", "run", "dashboard.py", "--server.headless", "true")
$url = "http://localhost:8501" + ($(if ($NoIntro) { "/?intro=0" } else { "" }))
if (-not $NoBrowser) { Start-Job -ScriptBlock { param($u) Start-Sleep 6; Start-Process $u } -ArgumentList $url | Out-Null }
& $py @args_
