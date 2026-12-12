param([Parameter(Mandatory=$true)][string]$LanIP)
$ErrorActionPreference = 'Stop'
$parsed = [System.Net.IPAddress]::Parse($LanIP)
if ($parsed.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) { throw 'Masukkan IPv4 Wi-Fi laptop.' }
if (-not (Get-Command mkcert -ErrorAction SilentlyContinue)) { throw 'Instal mkcert dari github.com/FiloSottile/mkcert terlebih dahulu.' }
$certDir = Join-Path $PSScriptRoot '.ppa-certs'
New-Item -ItemType Directory -Force -Path $certDir | Out-Null
mkcert -install
if ($LASTEXITCODE -ne 0) { throw 'mkcert -install gagal' }
mkcert -cert-file (Join-Path $certDir 'ppa-cert.pem') -key-file (Join-Path $certDir 'ppa-key.pem') localhost 127.0.0.1 $LanIP
if ($LASTEXITCODE -ne 0) { throw 'Pembuatan sertifikat gagal' }
$ca = (mkcert -CAROOT).Trim()
Copy-Item (Join-Path $ca 'rootCA.pem') (Join-Path $certDir 'PPA-Local-CA.crt') -Force
Write-Host "Restart Vite. Laptop: https://localhost:5173/ HP: https://${LanIP}:5173/"
Write-Host "Untuk HP milik sendiri: impor hanya PPA-Local-CA.crt dari $certDir. JANGAN bagikan file key atau rootCA-key.pem."
