# Beendet Open Design samt allem, was der Agent gestartet hat, indem nur diese eine Distro angehalten wird.
& wsl.exe --terminate vibemind-entwurf | Out-Null
exit $LASTEXITCODE
