' Starts Job Tracker with no window, so Gmail keeps syncing and job checks keep running while you're
' signed in. Open it at http://localhost:8000. Does nothing if it's already running. Stop it with
' "Stop Job Tracker.cmd".
Set fso = CreateObject("Scripting.FileSystemObject")
here = fso.GetParentFolderName(WScript.ScriptFullName)
CreateObject("WScript.Shell").Run """" & here & "\backend\start-api-background.cmd""", 0, False
