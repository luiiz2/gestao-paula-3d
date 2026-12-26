Option Explicit

Dim fso, shell, projectDir, batPath, desktopDir, shortcutPath, shortcut, msg

Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

projectDir = fso.GetParentFolderName(WScript.ScriptFullName)
batPath = fso.BuildPath(projectDir, "Abrir_Gestao_Paula_3D.bat")

If Not fso.FileExists(batPath) Then
    msg = "N" & ChrW(227) & "o foi poss" & ChrW(237) & "vel encontrar o arquivo:" & vbCrLf & batPath
    MsgBox msg, vbCritical, "Gest" & ChrW(227) & "o Paula 3D"
    WScript.Quit 1
End If

desktopDir = shell.SpecialFolders("Desktop")
shortcutPath = fso.BuildPath(desktopDir, "Gest" & ChrW(227) & "o Paula 3D.lnk")

Set shortcut = shell.CreateShortcut(shortcutPath)
shortcut.TargetPath = batPath
shortcut.Arguments = "--run-enxuta"
shortcut.WorkingDirectory = projectDir
shortcut.Description = "Abrir Gest" & ChrW(227) & "o Paula 3D direto na vers" & ChrW(227) & "o simples"
shortcut.IconLocation = "%SystemRoot%\System32\SHELL32.dll, 13"
shortcut.WindowStyle = 1
shortcut.Save

msg = "Atalho 'Gest" & ChrW(227) & "o Paula 3D' criado com sucesso na " & ChrW(193) & "rea de Trabalho!" & vbCrLf & vbCrLf & _
      "Agora basta dar 2 cliques no atalho para abrir o sistema."
MsgBox msg, vbInformation, "Gest" & ChrW(227) & "o Paula 3D"
