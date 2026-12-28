; What the installer does beyond Tauri's own (tauri.conf.json, bundle.windows.nsis.installerHooks).

!macro StopHelpers
  ; Relays and terminals of windows that are still open are this program too, and Windows does not replace the
  ; files of a running program. A tool whose relay has ended has no connection, never a direct one.
  nsis_tauri_utils::KillProcessCurrentUser "thingprism-server.exe"
  Pop $R0
  Sleep 500
!macroend

!macro NSIS_HOOK_PREINSTALL
  !insertmacro StopHelpers
!macroend

!macro NSIS_HOOK_POSTINSTALL
  ; Up to 0.0.9 the server was one file here.
  Delete "$INSTDIR\thingprism-server.exe"
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  !insertmacro StopHelpers
!macroend
