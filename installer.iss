; ============================================================
;  FaceAttendance 安装包脚本 (Inno Setup 6)
;  用法：用 Inno Setup Compiler 打开本文件 → Build → Compile
;  前置：先运行 build.bat 生成 dist\FaceAttendance\
; ============================================================

#define MyAppName      "FaceAttendance"
#define MyAppNameCn    "人脸识别考勤打卡系统"
#define MyAppVersion   "1.1.0"
#define MyAppPublisher "Yuanbao"
#define MyAppExeName   "FaceAttendance.exe"

; ── 数字签名（可选，默认关闭）──────────────────────────────
; 有代码签名证书时：删除下面 ENABLE_SIGNING 那行开头的分号（即取消注释），
; 再填好 4 个路径/密码，然后重跑 package_all.bat 即可自动签名。
; 打包机需先安装 Windows SDK（提供 signtool.exe）。
; #define ENABLE_SIGNING
; #define SignTool      "C:\Program Files (x86)\Windows Kits\10\bin\10.0.22621.0\x64\signtool.exe"
; #define CertPfx       "cert\mycert.pfx"
; #define CertPwd       "此处填证书密码"
; #define CertTimestamp "http://timestamp.digicert.com"

[Setup]
; 唯一 AppId（升级/卸载识别用，勿随意更改）
AppId={{8F3C1A92-6D4E-4B77-9A21-FACEATTEND01}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppNameCn} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppNameCn}
AllowNoIcons=yes
; 输出
OutputDir=installer_output
OutputBaseFilename=FaceAttendance_Setup_{#MyAppVersion}
; 压缩
Compression=lzma2/ultra64
SolidCompression=yes
; 界面
WizardStyle=modern
WizardSizePercent=100
SetupIconFile=app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
; 仅 64 位
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; 权限：当前用户即可（写入 HKCU 自启，无需管理员）
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
; 卸载
UninstallRestartComputer=no
DisableProgramGroupPage=yes

[Languages]
Name: "chinesesimp"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
chinesesimp.AutoStartDesc=开机自动启动（登录后后台运行）
english.AutoStartDesc=Start automatically when Windows starts

[Tasks]
Name: "desktopicon";  Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checked
Name: "autostart";    Description: "{cm:AutoStartDesc}";      GroupDescription: "{cm:AdditionalIcons}"

[Files]
; PyInstaller 目录模式产物整体打包
Source: "dist\FaceAttendance\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "app.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion isreadme

; VC++ 运行库安装包（可选）：把 VC_redist.x64.exe 放到本项目 redist\ 目录下，
; 存在则随安装包一起打入，安装时按需静默安装；不存在则跳过，不影响出包。
Source: "redist\VC_redist.x64.exe"; DestDir: "{tmp}"; Flags: ignoreversion deleteafterinstall; Check: FileExists(ExpandConstant('{src}\redist\VC_redist.x64.exe'))

#ifdef ENABLE_SIGNING
; 安装包与卸载程序都签名；加 RFC3161 时间戳，证书过期后签名依然有效
SignTool=custom "{#SignTool}" sign /f "{#CertPfx}" /p "{#CertPwd}" /tr "{#CertTimestamp}" /td SHA256 /fd SHA256 $f
SignedUninstaller=yes
#endif

[Icons]
Name: "{group}\{#MyAppNameCn}";            Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\app.ico"
Name: "{group}\{cm:UninstallProgram}";     Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppNameCn}";      Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\app.ico"; Tasks: desktopicon

; 开机自启：快捷方式方式（当前用户，无需管理员）
Name: "{userstartup}\{#MyAppNameCn}";      Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\app.ico"; Tasks: autostart

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppNameCn}}"; Flags: nowait postinstall skipifsilent

; 卸载时清理运行时生成的数据（打卡记录/人脸库/配置）
[UninstallDelete]
Type: filesandordirs; Name: "{app}\data"
Type: files;          Name: "{userstartup}\{#MyAppNameCn}.lnk"

[Code]
// ============================================================
//  VC++ 运行库检测与安装
//  通过读取注册表里 VC++ 14.x (2015-2022) 的版本号判断是否需要安装。
//  未装或版本过低时，先用静默方式安装随包携带的 VC_redist.x64.exe。
// ============================================================

const
  VC_REG_KEY = 'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64';
  // 运行库主程序（msvcp140.dll）自身版本号下限，低于此值视为需升级
  VC_MIN_VERSION = '14.30.30704';

// 比较注册表取到的版本号是否达标
function VCVersionOK(): Boolean;
var
  ver: String;
begin
  Result := False;
  if RegQueryStringValue(HKLM64, VC_REG_KEY, 'Version', ver) then
  begin
    ver := Trim(ver);
    if (ver <> '') and (CompareStr(ver, VC_MIN_VERSION) >= 0) then
      Result := True
    else if CompareStr(Copy(ver, 1, 3), '14.') = 0 then
      // 14.x 系列且非空，绝大多数情况可用；仅明确低于下限才判定需装
      Result := CompareStr(ver, VC_MIN_VERSION) >= 0;
  end
  else if RegQueryStringValue(HKLM, VC_REG_KEY, 'Version', ver) then
    Result := (Trim(ver) <> '');
end;

// 静默安装 VC++ 运行库，返回是否成功
function InstallVCRedist(): Boolean;
var
  exe: String;
  code: Integer;
begin
  Result := True;
  exe := ExpandConstant('{tmp}\VC_redist.x64.exe');
  if not FileExists(exe) then
  begin
    // 没随包携带时，提示用户自行下载，不阻断安装
    MsgBox('检测到未安装 Visual C++ 运行库，但安装包内未附带 VC_redist.x64.exe。' + #13#10 +
           '程序可能无法启动。请到微软官网下载安装「Visual C++ 2015-2022 x64」：' + #13#10 +
           'https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist',
           mbInformation, MB_OK);
    Exit;
  end;
  WizardForm.StatusLabel.Caption := '正在安装 Visual C++ 运行库…';
  WizardForm.ProgressGauge.Style := npBSTMarquee;
  try
    begin
      Exec(exe, '/install /quiet /norestart', '', SW_HIDE, ewWaitUntilTerminated, code);
      // 0=成功, 3010=成功但需重启, 1638=已装更高版本（视为成功）
      Result := (code = 0) or (code = 3010) or (code = 1638);
    end;
  finally
    WizardForm.ProgressGauge.Style := npBSTNormal;
  end;
  if not Result then
    MsgBox('Visual C++ 运行库安装失败（错误码 ' + IntToStr(code) + '）。' + #13#10 +
           '可稍后手动安装，或继续安装本软件后查看 README 排错章节。',
           mbError, MB_OK);
end;

// 安装前检查：缺库则引导安装
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not VCVersionOK() then
  begin
    if not InstallVCRedist() then
      // 非致命：仍允许继续安装主程序
      Log('VC++ 运行库安装未完成，继续安装主程序');
  end
  else
    Log('已检测到 Visual C++ 运行库，跳过安装');
end;

// 卸载前提醒备份人脸库与打卡记录
function InitializeUninstall(): Boolean;
begin
  Result := MsgBox('卸载将删除人脸数据库和打卡记录（%LOCALAPPDATA%\FaceAttendance\data）。' + #13#10 +
                   '如需保留，请先备份该目录。确定继续卸载吗？',
                   mbConfirmation, MB_YESNO) = IDYES;
end;

// 卸载时一并删除落到用户目录的数据（可选清理）
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    if MsgBox('是否同时删除打卡记录与人脸数据库？' + #13#10 +
              '路径：' + ExpandConstant('{localappdata}\{#MyAppName}'),
              mbConfirmation, MB_YESNO) = IDYES then
      DelTree(ExpandConstant('{localappdata}\{#MyAppName}'), True, True, True);
  end;
end;
