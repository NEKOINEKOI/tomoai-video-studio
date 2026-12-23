$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
public static class DesktopControls {
  public delegate bool EnumProc(IntPtr h, IntPtr p);
  [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr h, EnumProc callback, IntPtr p);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassName(IntPtr h, StringBuilder b, int n);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder b, int n);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern IntPtr SendMessage(IntPtr h, int msg, IntPtr w, string l);
  [DllImport("user32.dll", EntryPoint="SendMessageW")] public static extern IntPtr SendNumber(IntPtr h, int msg, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool IsWindowEnabled(IntPtr h);
  public static List<IntPtr> Children(IntPtr h) { var list=new List<IntPtr>(); EnumChildWindows(h,(c,p)=>{list.Add(c);return true;},IntPtr.Zero);return list; }
  public static string Class(IntPtr h) { var b=new StringBuilder(256);GetClassName(h,b,b.Capacity);return b.ToString(); }
  public static string Text(IntPtr h) { var b=new StringBuilder(32768);GetWindowText(h,b,b.Capacity);return b.ToString(); }
}
'@
try {
    $request = [Console]::In.ReadToEnd() | ConvertFrom-Json
    $process = Start-Process -FilePath $request.gui -WorkingDirectory (Split-Path -Parent $request.gui) -PassThru
    for ($i = 0; $i -lt 100; $i++) {
        Start-Sleep -Milliseconds 200
        $process.Refresh()
        if ($process.HasExited) { throw '下载器启动后立即退出' }
        if ($process.MainWindowHandle -ne 0) { break }
    }
    if ($process.MainWindowHandle -eq 0) { throw '没有找到下载器窗口' }
    $children = [DesktopControls]::Children($process.MainWindowHandle)
    $edits = @($children | Where-Object { [DesktopControls]::Class($_) -like '*EDIT*' })
    $buttons = @($children | Where-Object { [DesktopControls]::Class($_) -like '*BUTTON*' })
    $date = @($buttons | Where-Object { [DesktopControls]::Text($_) -like '每次下载自动建日期子文件夹*' })
    $button = @($buttons | Where-Object { [DesktopControls]::Text($_) -eq '开始下载' })
    if ($edits.Count -lt 3 -or $date.Count -ne 1 -or $button.Count -ne 1) { throw '下载器控件不符合预期，请检查下载器版本' }
    [void][DesktopControls]::SendMessage($edits[0], 12, [IntPtr]::Zero, ($request.urls -join "`r`n"))
    [void][DesktopControls]::SendMessage($edits[1], 12, [IntPtr]::Zero, $request.output)
    if ([DesktopControls]::SendNumber($date[0], 240, [IntPtr]::Zero, [IntPtr]::Zero) -ne [IntPtr]::Zero) {
        [void][DesktopControls]::SendNumber($date[0], 245, [IntPtr]::Zero, [IntPtr]::Zero)
    }
    [void][DesktopControls]::SendNumber($button[0], 245, [IntPtr]::Zero, [IntPtr]::Zero)
    Start-Sleep -Milliseconds 500
    if ([DesktopControls]::IsWindowEnabled($button[0])) { throw '下载器没有开始下载，请检查窗口提示' }
    while (-not [DesktopControls]::IsWindowEnabled($button[0])) {
        Start-Sleep -Seconds 1
        $process.Refresh()
        if ($process.HasExited) { throw '下载器窗口已关闭，下载可能未完成' }
    }
    @{ ok = $true; log = [DesktopControls]::Text($edits[2]) } | ConvertTo-Json -Compress
} catch {
    @{ ok = $false; error = $_.Exception.Message } | ConvertTo-Json -Compress
    exit 1
}
