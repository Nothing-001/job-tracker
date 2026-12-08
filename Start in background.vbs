' Starts Job Tracker with no window, so Gmail keeps syncing and job checks keep running while you're
' signed in, then opens it in your browser (http://localhost:8000) as soon as it answers. If it's already
' running, this just opens it. Add /quiet to start it without opening the browser.
' Stop it with "Stop Job Tracker.cmd". Log: backend\data\logs\api.log
Option Explicit
Dim fso, sh, here, quiet, arg, i

Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
here = fso.GetParentFolderName(WScript.ScriptFullName)
quiet = False
For Each arg In WScript.Arguments
    If LCase(arg) = "/quiet" Then quiet = True
Next

If Not Healthy() Then
    sh.Run """" & here & "\backend\start-api-background.cmd""", 0, False
End If
If quiet Then WScript.Quit 0

' Right after you log in, Windows and the app can take a minute or two to get going (longer when the
' website is rebuilt after an update), so this waits up to 5 minutes before giving up.
For i = 1 To 150
    If Healthy() Then
        sh.Run "http://localhost:8000"
        WScript.Quit 0
    End If
    WScript.Sleep 2000
Next

' True when the app answers at http://127.0.0.1:8000/api/health.
Function Healthy()
    Dim http, code
    code = 0
    On Error Resume Next
    Set http = CreateObject("MSXML2.ServerXMLHTTP.6.0")
    http.setTimeouts 2000, 2000, 2000, 2000
    http.Open "GET", "http://127.0.0.1:8000/api/health", False
    http.Send
    code = http.Status
    If Err.Number <> 0 Then code = 0
    On Error GoTo 0
    Healthy = (code = 200)
End Function
