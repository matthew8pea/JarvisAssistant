; Builds JarvisSetup.exe. Installs per user, so data and settings stay writable.
[Setup]
AppName=Jarvis
AppVersion=0.9.0
AppPublisher=Cousin Crew Studios
DefaultDirName={localappdata}\Programs\Jarvis
DefaultGroupName=Jarvis
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=JarvisSetup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"
Name: startup; Description: "Start Jarvis when I sign in"; Flags: unchecked

[Files]
Source: "..\*.py"; DestDir: "{app}"
Source: "..\requirements.txt"; DestDir: "{app}"
Source: "..\.env.example"; DestDir: "{app}"
Source: "..\apps.example.json"; DestDir: "{app}"
Source: "..\README.md"; DestDir: "{app}"
Source: "..\audio\*.py"; DestDir: "{app}\audio"
Source: "..\brain\*.py"; DestDir: "{app}\brain"
Source: "..\core\*.py"; DestDir: "{app}\core"
Source: "..\skills\*.py"; DestDir: "{app}\skills"
Source: "..\ui\*"; DestDir: "{app}\ui"
Source: "setup.ps1"; DestDir: "{app}\installer"

[Icons]
Name: "{group}\Jarvis"; Filename: "{app}\venv\Scripts\pythonw.exe"; Parameters: "app.py"; WorkingDir: "{app}"; IconFilename: "{app}\ui\jarvis.ico"
Name: "{group}\Repair Jarvis"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\installer\setup.ps1"""; WorkingDir: "{app}"
Name: "{userdesktop}\Jarvis"; Filename: "{app}\venv\Scripts\pythonw.exe"; Parameters: "app.py"; WorkingDir: "{app}"; IconFilename: "{app}\ui\jarvis.ico"; Tasks: desktopicon
Name: "{userstartup}\Jarvis"; Filename: "{app}\venv\Scripts\pythonw.exe"; Parameters: "app.py"; WorkingDir: "{app}"; IconFilename: "{app}\ui\jarvis.ico"; Tasks: startup

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\installer\setup.ps1"""; WorkingDir: "{app}"; StatusMsg: "Installing Python packages and the AI model. This can take a while."
Filename: "{app}\venv\Scripts\pythonw.exe"; Parameters: "app.py"; WorkingDir: "{app}"; Description: "Open Jarvis"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; Downloaded files only. Chats, facts and .env are left for the user.
Type: filesandordirs; Name: "{app}\venv"
Type: filesandordirs; Name: "{app}\models"
