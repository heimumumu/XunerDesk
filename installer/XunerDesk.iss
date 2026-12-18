#ifndef Payload
  #error Supply /DPayload=... with the staged application directory
#endif
[Setup]
AppId={{D0EF0731-E213-4E45-9739-EA1D66D29945}
AppName=醺儿桌面屏
AppVersion=1.2.0
VersionInfoVersion=1.2.0.0
AppVerName=醺儿桌面屏 1.2.0
AppPublisher=醺儿桌面屏项目
DefaultDirName={localappdata}\Programs\XunerDesk
DefaultGroupName=醺儿桌面屏
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableWelcomePage=yes
DisableReadyPage=no
DisableFinishedPage=yes
PrivilegesRequired=lowest
MinVersion=10.0
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputBaseFilename=XunerDesk-Setup-1.2.0-x64
Compression=lzma2/normal
SolidCompression=yes
SetupIconFile={#Payload}\xuner.ico
WizardSmallImageFile={#Payload}\badge.bmp
UninstallDisplayIcon={app}\xuner.ico
WizardStyle=modern
ShowLanguageDialog=no
AppMutex=Local\XunerDeskOffline
CloseApplications=no
SetupLogging=no
[Languages]
Name: "zhcn"; MessagesFile: "compiler:Default.isl"
[LangOptions]
LanguageName=简体中文
LanguageID=$0804
DialogFontName=Microsoft YaHei UI
DialogFontSize=9
[Messages]
SetupAppTitle=安装醺儿桌面屏
SetupWindowTitle=%1 · 安装
ButtonInstall=一键安装
ButtonNext=下一步
ButtonBack=上一步
ButtonCancel=取消
ButtonYes=是
ButtonNo=否
ButtonOK=确定
ButtonFinish=完成
SetupAlreadyRunning=安装程序已在运行。
SetupAppRunningError=请先关闭正在运行的醺儿桌面屏，再点「确定」继续。
UninstallAppRunningError=请先关闭醺儿桌面屏，再继续卸载。
WizardReady=醺儿桌面屏
ReadyLabel1=在 Windows 上查看工作状态，让醺儿跟着音乐一起律动。
ReadyLabel2a=安装完成后自动打开程序。无需另装 Python 或游戏。
ReadyLabel2b=安装完成后自动打开程序。无需另装 Python 或游戏。
ReadyMemoDir=安装到当前用户目录
WizardPreparing=准备安装
PreparingDesc=正在检查安装环境…
WizardInstalling=正在安装醺儿桌面屏
InstallingLabel=正在安装桌面程序和离线组件，请稍候。
StatusCreateDirs=正在创建文件夹…
StatusExtractFiles=正在解压程序文件…
StatusCreateIcons=正在创建快捷方式…
StatusSavingUninstall=正在配置卸载程序…
StatusRunProgram=即将打开醺儿桌面屏…
StatusRollback=正在撤销本次操作…
ExitSetupTitle=退出安装
ExitSetupMessage=安装尚未完成。确定要退出吗？
UninstallAppTitle=卸载醺儿桌面屏
UninstallAppFullTitle=卸载 %1
ConfirmUninstall=确定卸载 %1 吗？%n%n小屏固件、本机设置和设备备份会保留。若已启用 Agent 接入，请先在程序中移除接入。
UninstalledAll=已卸载 %1。
WizardUninstalling=正在卸载
UninstallStatusLabel=正在移除 %1，请稍候。
StatusUninstalling=正在卸载 %1…
[Files]
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "__pycache__\*,*.pyc,badge.bmp"
[Icons]
Name: "{userdesktop}\醺儿桌面屏"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\launch.py"""; WorkingDir: "{app}"; IconFilename: "{app}\xuner.ico"
Name: "{group}\醺儿桌面屏"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\launch.py"""; WorkingDir: "{app}"; IconFilename: "{app}\xuner.ico"
Name: "{group}\使用引导与小屏安装"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\launch.py"" --guide"; WorkingDir: "{app}"; IconFilename: "{app}\xuner.ico"
[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\launch.py"""; WorkingDir: "{app}"; Flags: nowait skipifsilent
[UninstallDelete]
; Only generated COM bindings inside this private interpreter. User settings and backups are elsewhere.
Type: files; Name: "{app}\runtime\Lib\site-packages\comtypes\gen\*.py"
Type: dirifempty; Name: "{app}\runtime\Lib\site-packages\comtypes\gen"
[Code]
function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo,
  MemoComponentsInfo, MemoGroupInfo, MemoTasksInfo: String): String;
begin
  Result := '  已经装好醺儿的小屏' + NewLine +
    '  插上 USB 数据线，桌面程序会自动连接。' + NewLine + NewLine +
    '  首次安装或更换动画' + NewLine +
    '  使用引导 → 安装小屏固件 → 打开动画目录。' + NewLine +
    '  仅适配 Waveshare ESP32-S3-Touch-LCD-3.5（16 MB）。' + NewLine + NewLine +
    '  不含角色素材。本次只安装电脑端，不会写入小屏。' + NewLine +
    '  安装位置  ' + ExpandConstant('{app}');
end;
