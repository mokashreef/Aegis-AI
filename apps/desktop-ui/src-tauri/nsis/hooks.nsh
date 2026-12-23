; Aegis AI NSIS hooks: an update must never fail because the previous
; version is still running and locking aegis-core.exe / aegis-ai.exe.
!macro NSIS_HOOK_PREINSTALL
  DetailPrint "Closing running Aegis AI processes..."
  nsExec::ExecToLog 'taskkill /F /T /IM aegis-core.exe'
  nsExec::ExecToLog 'taskkill /F /T /IM aegis-ai.exe'
  Sleep 800
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  DetailPrint "Closing running Aegis AI processes..."
  nsExec::ExecToLog 'taskkill /F /T /IM aegis-core.exe'
  nsExec::ExecToLog 'taskkill /F /T /IM aegis-ai.exe'
  Sleep 800
!macroend
