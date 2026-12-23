' Double-click once: Job Tracker then starts by itself, in the background, whenever you log in to Windows.
' Double-click again to turn that off. Nothing else on the computer is changed: it only adds or removes the
' "Job Tracker" shortcut in your Startup folder.
Option Explicit
Dim sh, fso, here, startup, lnk, link

Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
here = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName)) ' the project folder, one up from scripts
startup = sh.SpecialFolders("Startup")
lnk = startup & "\Job Tracker.lnk"

If fso.FileExists(lnk) Then
    If MsgBox("Job Tracker already starts by itself when you log in." & vbCrLf & vbCrLf & _
              "Turn that off?", vbYesNo + vbQuestion, "Job Tracker") = vbYes Then
        fso.DeleteFile lnk
        MsgBox "Turned off. Start it yourself with ""Start in background.vbs"" when you need it.", _
               vbInformation, "Job Tracker"
    End If
Else
    Set link = sh.CreateShortcut(lnk)
    link.TargetPath = sh.ExpandEnvironmentStrings("%WINDIR%") & "\System32\wscript.exe"
    link.Arguments = """" & here & "\Start in background.vbs"""
    link.WorkingDirectory = here
    link.Description = "Starts Job Tracker in the background"
    link.Save
    ' Start it now as well (it does nothing if Job Tracker is already running).
    sh.Run """" & here & "\Start in background.vbs""", 0, False
    MsgBox "Done. Job Tracker now starts by itself, in the background, whenever you log in to Windows." & _
           vbCrLf & vbCrLf & "Open it at http://localhost:8000 (worth a bookmark)." & vbCrLf & _
           "Double-click this file again to turn it off.", vbInformation, "Job Tracker"
End If
