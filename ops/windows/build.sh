#!/usr/bin/env bash
set -eu
curl -fLsS https://github.com/railwayapp/cli/releases/download/v5.89.3/railway-v5.89.3-x86_64-pc-windows-msvc.zip -o railway.zip
echo 'f675f985964049cfa85eddf99683188dde27de6e0274f4e8760b9ea2de58af68  railway.zip' | sha256sum -c
unzip -o railway.zip railway.exe
go install github.com/akavel/rsrc@v0.10.2
"$(go env GOPATH)/bin/rsrc" -arch amd64 -manifest app.manifest -o resource_windows_amd64.syso
go mod verify
go test -buildvcs=false .
GOOS=windows GOARCH=amd64 go vet -buildvcs=false .
GOOS=windows GOARCH=amd64 go build -buildvcs=false -trimpath -ldflags="-H windowsgui -s -w" -o PPA-Backup.exe .
