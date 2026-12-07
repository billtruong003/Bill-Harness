# The open Editor sometimes stops on a modal dialog (most often "Scene(s) Have Been Modified" for a temporary test
# scene), and then answers nothing. This lists the dialogs of the Unity process and presses the button named by -Press
# (default "Don't Save"). Run: powershell -NoProfile -File harness/tools/dismiss_dialog.ps1 [-Press "Don't Save"] [-List]
param([string]$Press = "Don't Save", [switch]$List)
Add-Type @"
using System; using System.Text; using System.Runtime.InteropServices; using System.Collections.Generic;
public static class Dlg {
  public delegate bool Cb(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumWindows(Cb cb, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr p, Cb cb, IntPtr l);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  public static string Text(IntPtr h) { var s = new StringBuilder(512); GetWindowText(h, s, 512); return s.ToString(); }
  public static string Class(IntPtr h) { var s = new StringBuilder(128); GetClassName(h, s, 128); return s.ToString(); }
  public static List<IntPtr> Tops(uint pid) { var r = new List<IntPtr>(); EnumWindows((h, l) => { uint p; GetWindowThreadProcessId(h, out p); if (p == pid && IsWindowVisible(h)) r.Add(h); return true; }, IntPtr.Zero); return r; }
  public static List<IntPtr> Kids(IntPtr p) { var r = new List<IntPtr>(); EnumChildWindows(p, (h, l) => { r.Add(h); return true; }, IntPtr.Zero); return r; }
}
"@
$done = $false
foreach ($proc in Get-Process Unity -ErrorAction SilentlyContinue) {
  foreach ($w in [Dlg]::Tops([uint32]$proc.Id)) {
    if ([Dlg]::Class($w) -ne '#32770') { continue }
    $kids = [Dlg]::Kids($w)
    $texts = ($kids | ForEach-Object { [Dlg]::Text($_) } | Where-Object { $_ }) -join ' | '
    Write-Output ("dialog: " + [Dlg]::Text($w) + " :: " + $texts)
    if ($List) { continue }
    foreach ($k in $kids) {
      if ([Dlg]::Class($k) -eq 'Button' -and ([Dlg]::Text($k) -replace '&','') -eq $Press) {
        [void][Dlg]::SendMessage($k, 0x00F5, [IntPtr]::Zero, [IntPtr]::Zero)
        Write-Output "pressed: $Press"; $done = $true
      }
    }
  }
}
if (-not $done -and -not $List) { Write-Output "no dialog with that button" }
