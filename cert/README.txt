代码签名证书（可选）放置目录。

1. 把你的代码签名证书 mycert.pfx 放到本目录
2. 编辑 installer.iss 顶部，取消这几行的注释并改成实际路径：
     #define SignTool      "C:\Program Files (x86)\Windows Kits\10\bin\10.0.22621.0\x64\signtool.exe"
     #define CertPfx       "cert\mycert.pfx"
     #define CertPwd       "你的证书密码"
     #define CertTimestamp "http://timestamp.digicert.com"
3. 重新运行 package_all.bat，安装包与卸载程序都会自动签名

没有证书也可以正常打包，只是首次运行时 Windows SmartScreen
会提示「未知发布者」，用户点「仍要运行」即可。
