# Hard time limit for one wrapper stage (LAN-186). Used by run_basic_all.ps1.
# A .NET threadpool timer fires independently of the PowerShell pipeline that is
# blocked reading python's output. It kills this process's python*.exe children
# and their whole subtrees (the venv launcher starts the real interpreter as a
# child), which closes every inherited pipeline lock handle. conhost.exe and
# this powershell.exe are left alone, so the wrapper still writes its timeout
# and exit= lines and releases the lock in its finally block.
# Collection writes raw/ and data/ through a temp file + os.replace, so a kill
# leaves at most a stray *.tmp, never a half-written JSON.

$script:AionTimeoutSource = @"
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Threading;
public static class AionStageWatchdog {
    [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
    public struct PROCESSENTRY32W {
        public uint dwSize;
        public uint cntUsage;
        public uint th32ProcessID;
        public IntPtr th32DefaultHeapID;
        public uint th32ModuleID;
        public uint cntThreads;
        public uint th32ParentProcessID;
        public int pcPriClassBase;
        public uint dwFlags;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst=260)]
        public string szExeFile;
    }
    [DllImport("kernel32.dll", SetLastError=true)]
    static extern IntPtr CreateToolhelp32Snapshot(uint flags, uint pid);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode)]
    static extern bool Process32FirstW(IntPtr snap, ref PROCESSENTRY32W entry);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode)]
    static extern bool Process32NextW(IntPtr snap, ref PROCESSENTRY32W entry);
    [DllImport("kernel32.dll")]
    static extern bool CloseHandle(IntPtr handle);

    static Timer timer;
    static volatile bool fired;
    static volatile int killed;
    public static bool Fired { get { return fired; } }
    public static int Killed { get { return killed; } }

    public static void Arm(int seconds) {
        Disarm();
        fired = false;
        killed = 0;
        timer = new Timer(Fire, null, seconds * 1000L, Timeout.Infinite);
    }
    public static void Disarm() {
        Timer current = timer;
        timer = null;
        if (current != null) {
            current.Dispose();
        }
    }
    static void Fire(object state) {
        fired = true;
        int self = Process.GetCurrentProcess().Id;
        List<KeyValuePair<int, int>> table = Snapshot();
        foreach (KeyValuePair<int, int> row in table) {
            if (row.Value != self) {
                continue;
            }
            string name = NameOf(row.Key);
            if (name.StartsWith("python", StringComparison.OrdinalIgnoreCase)) {
                KillTree(row.Key, table, 0);
            }
        }
    }
    static void KillTree(int pid, List<KeyValuePair<int, int>> table, int depth) {
        if (depth > 16) {
            return;
        }
        foreach (KeyValuePair<int, int> row in table) {
            if (row.Value == pid && row.Key != pid) {
                KillTree(row.Key, table, depth + 1);
            }
        }
        try {
            Process.GetProcessById(pid).Kill();
            killed++;
        } catch (Exception) {
        }
    }
    static string NameOf(int pid) {
        try {
            return Process.GetProcessById(pid).ProcessName;
        } catch (Exception) {
            return "";
        }
    }
    static List<KeyValuePair<int, int>> Snapshot() {
        List<KeyValuePair<int, int>> rows = new List<KeyValuePair<int, int>>();
        IntPtr snap = CreateToolhelp32Snapshot(0x2, 0);
        if (snap == new IntPtr(-1) || snap == IntPtr.Zero) {
            return rows;
        }
        try {
            PROCESSENTRY32W entry = new PROCESSENTRY32W();
            entry.dwSize = (uint)Marshal.SizeOf(typeof(PROCESSENTRY32W));
            if (Process32FirstW(snap, ref entry)) {
                do {
                    rows.Add(new KeyValuePair<int, int>((int)entry.th32ProcessID, (int)entry.th32ParentProcessID));
                } while (Process32NextW(snap, ref entry));
            }
        } finally {
            CloseHandle(snap);
        }
        return rows;
    }
}
"@

function Start-AionStageTimeout {
    param([Parameter(Mandatory = $true)][int]$Seconds)
    if (-not ("AionStageWatchdog" -as [type])) {
        Add-Type -TypeDefinition $script:AionTimeoutSource -Language CSharp
    }
    [AionStageWatchdog]::Arm($Seconds)
}

function Stop-AionStageTimeout {
    if ("AionStageWatchdog" -as [type]) {
        [AionStageWatchdog]::Disarm()
    }
}

function Test-AionStageTimedOut {
    if ("AionStageWatchdog" -as [type]) {
        return [bool][AionStageWatchdog]::Fired
    }
    return $false
}
