' Arranca Cacharro en segundo plano, sin ventana. Lo usa el inicio automatico de Windows.
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = dir
sh.Run """" & dir & "\.venv\Scripts\pythonw.exe"" """ & dir & "\server.py"" --no-browser", 0, False
