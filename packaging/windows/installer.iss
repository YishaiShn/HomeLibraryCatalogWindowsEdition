; installer.iss – מתקין "ספריה ביתית" ל-Windows 10 ומעלה (Inno Setup 6).
;
; build.ps1 מריץ אותו אחרי PyInstaller:
;   ISCC.exe /DAppVersion=0.1.0 /DSourceDir=<dist\HomeLibrary> /DOutputDir=<dist> /DWebView2Setup=<...> installer.iss
;
; מה המתקין עושה:
;   - מתקין למשתמש הנוכחי, בלי הרשאות מנהל: %LOCALAPPDATA%\Programs\HomeLibrary
;     (אפשר לבחור "לכל המשתמשים" – אז נדרשות הרשאות מנהל ו-Program Files);
;   - קיצורי דרך בתפריט התחל (ואופציונלית בשולחן העבודה), כולל שורת הפקודה
;     של האפליקציה ותיקיית הנתונים;
;   - אם רכיב Microsoft Edge WebView2 חסר – מתקין אותו (Windows 11 וכל Windows 10
;     מעודכן כבר כוללים אותו);
;   - הסרה לא מוחקת את הקטלוג: תיקיית הנתונים %LOCALAPPDATA%\HomeLibrary נשארת.
;
; הקובץ שמור ב-UTF-8 עם BOM (חובה לטקסט בעברית ב-Inno Setup 6).

#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\dist\HomeLibrary"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist"
#endif

#define AppName "ספריה ביתית"
#define AppExe "HomeLibrary.exe"

[Setup]
AppId={{6F0B8E2A-3C4D-4B7E-9A51-2D8C7E4F1B90}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=HomeLibrary
VersionInfoVersion={#AppVersion}
VersionInfoProductName=HomeLibrary
DefaultDirName={autopf}\HomeLibrary
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename=HomeLibrary-Setup-{#AppVersion}
SetupIconFile=HomeLibrary.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
ShowLanguageDialog=auto

[Languages]
Name: "hebrew"; MessagesFile: "compiler:Languages\Hebrew.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
hebrew.CliShortcut=שורת הפקודה של ספריה ביתית
hebrew.DataShortcut=תיקיית הנתונים של ספריה ביתית
hebrew.InstallingWebView2=מתקין את Microsoft Edge WebView2…
english.CliShortcut=HomeLibrary command line
english.DataShortcut=HomeLibrary data folder
english.InstallingWebView2=Installing Microsoft Edge WebView2…

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Dirs]
; תיקיית הנתונים נוצרת כאן כדי שקיצור הדרך אליה יעבוד גם לפני ההפעלה הראשונה; לא נמחקת בהסרה
Name: "{localappdata}\HomeLibrary"; Flags: uninsneveruninstall

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
#ifdef WebView2Setup
Source: "{#WebView2Setup}"; DestDir: "{tmp}"; DestName: "MicrosoftEdgeWebview2Setup.exe"; Flags: deleteafterinstall; Check: NeedsWebView2
#endif

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\{cm:CliShortcut}"; Filename: "{cmd}"; Parameters: "/k ""cd /d ""{app}"" && homelib --help"""; WorkingDir: "{app}"; IconFilename: "{app}\{#AppExe}"
Name: "{group}\{cm:DataShortcut}"; Filename: "{localappdata}\HomeLibrary"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
#ifdef WebView2Setup
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "{cm:InstallingWebView2}"; Check: NeedsWebView2; Flags: waituntilterminated
#endif
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; קובצי עזר שהאפליקציה יוצרת בתיקיית ההתקנה (אם בכלל). הקטלוג עצמו לא כאן.
Type: filesandordirs; Name: "{app}\__pycache__"

[Code]
const
  WebView2Guid = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

{ האם WebView2 Runtime מותקן – לפי המפתחות שמיקרוסופט מתעדת (לכל המחשב או למשתמש). }
function WebView2Installed(): Boolean;
var
  Version: String;
begin
  Result :=
    (RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\' + WebView2Guid, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0')) or
    (RegQueryStringValue(HKLM, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\' + WebView2Guid, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0')) or
    (RegQueryStringValue(HKCU, 'Software\Microsoft\EdgeUpdate\Clients\' + WebView2Guid, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0'));
end;

function NeedsWebView2(): Boolean;
begin
  Result := not WebView2Installed();
end;
