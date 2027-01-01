// Single-user offline installer and launcher. Compile with build_setup.py.
// The internal hash detects damaged resources. It cannot verify the publisher.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Collections.Generic;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("INKing Studio")]
[assembly: AssemblyProduct("INKing Studio")]

internal static partial class App {
    const string Product = "INKing Studio", Title = "INKing Studio";
    const string Manager = Product + ".exe", Marker = ".inking-studio", Signature = "INK Windows x64 1";
    const string Inventory = ".ink-inventory";
    // The library sits in the program folder under this name and stays there on uninstall.
    const string Data = "资料", DataMarker = ".inking-data";
    // The name up to 1.0.2. See Library and FormerInstall.
    const string Former = "INK Studio";
    const string VersionPattern = @"\d{1,4}\.\d{1,4}\.\d{1,4}(?:-(?:alpha|beta|rc)\.\d{1,6})?";
    const string Db = "studio.sqlite3";
    static readonly string[] DbFiles = {Db, Db + "-wal", Db + "-shm", Db + "-journal"};
    static readonly UTF8Encoding Utf = new UTF8Encoding(false);
    static string Root, Home, Versions, Backups, Profile, Current, Previous, Pending;
    // Fallback is the default program folder. Legacy is a library that 1.0.3 or earlier left in
    // %LOCALAPPDATA%; it is used there until Adopt moves it. HomeOverride is INK_HOME (isolated runs).
    static string Fallback, Legacy = "", HomeOverride = "";
#if SETUP
    static string Existing = "";
    static Action<string, int> Progress;
#endif
    static bool Silent, Isolated, CanLog, DesktopIcon = true;
    static string Here { get { return Assembly.GetExecutingAssembly().Location; } }
    static string Join(params string[] names) { return Path.Combine(names); }
    static string Get(string name) { return Environment.GetEnvironmentVariable(name) ?? ""; }
    static bool Equal(string a, string b) { return String.Equals(a, b, StringComparison.OrdinalIgnoreCase); }
    static string RandomId() { return Guid.NewGuid().ToString("N").Substring(0, 12); }
    static void Require(bool condition, string msg) { if (!condition) throw new InvalidOperationException(msg); }
    static bool Ask(string msg) {
        return Silent || MessageBox.Show(msg, Title, MessageBoxButtons.YesNo, MessageBoxIcon.Information,
            MessageBoxDefaultButton.Button2) == DialogResult.Yes;
    }
    static void Tell(string msg) {
#if SETUP_TEST
        if (Get("INK_TEST_WINDOW") != "") return;
#endif
        if (!Silent) MessageBox.Show(msg, Title, MessageBoxButtons.OK, MessageBoxIcon.Information);
    }
#if SETUP_TEST
    // A control that covers another one clips it on screen; a saved picture does not show that.
    static string LayoutFaults(Form form) {
        var all = form.Controls.Cast<Control>().ToList();
        var covered = from i in Enumerable.Range(0, all.Count)
                      from j in Enumerable.Range(i + 1, all.Count - i - 1)
                      where all[i].Bounds.IntersectsWith(all[j].Bounds)
                      select "overlap: " + all[i].Text + " / " + all[j].Text;
        var clipped = from label in all.OfType<Label>()
                      where label.GetPreferredSize(new Size(label.Width, 0)).Height > label.Height
                            || !form.ClientRectangle.Contains(label.Bounds)
                      select "clipped: " + label.Text;
        return String.Join("\r\n", covered.Concat(clipped));
    }
    static void Picture(Form form, string file) {
        using (var picture = new Bitmap(form.Width, form.Height)) {
            form.DrawToBitmap(picture, new Rectangle(Point.Empty, form.Size));
            picture.Save(file);
        }
    }
#endif
    static void Log(string msg) {
        if (!CanLog) return;
        try {
            string logs = Join(Home, "Logs");
            NoLinks(logs);
            Directory.CreateDirectory(logs);
            string file = Join(logs, "setup.log");
            NoLinks(file);
            File.AppendAllText(file, DateTime.UtcNow.ToString("u") + " " + msg + "\r\n", Utf);
        } catch {}
    }
    static void NoLinks(string p) {
        for (string q = p; q != null; q = Path.GetDirectoryName(q)) {
            try { Require((File.GetAttributes(q) & FileAttributes.ReparsePoint) == 0,
                          "安装和资料路径中不能使用链接或重解析点。"); }
            catch (FileNotFoundException) {}
            catch (DirectoryNotFoundException) {}
        }
    }
    static string Canonical(string path) {
        Require(Regex.IsMatch(path, @"^[A-Za-z]:[\\/]"), "需要使用本机绝对路径。");
        string p = Path.GetFullPath(path).TrimEnd('\\');
        Require(p.Length > 3 && new DriveInfo(Path.GetPathRoot(p)).DriveType == DriveType.Fixed,
                "请使用本机磁盘中的独立文件夹。");
        NoLinks(p);
        return p;
    }
    static string Hash(Stream s) {
        using (SHA256 h = SHA256.Create()) return BitConverter.ToString(h.ComputeHash(s)).Replace("-", "").ToLowerInvariant();
    }
    static string Digest(string p) { using (FileStream f = File.OpenRead(p)) return Hash(f); }
    static string TextAt(string p) { NoLinks(p); return File.Exists(p) ? File.ReadAllText(p, Utf).TrimEnd('\r','\n') : ""; }
    static void Commit(string tmp, string p) {
        NoLinks(p);
        if (File.Exists(p)) File.Replace(tmp, p, null);
        else File.Move(tmp, p);
    }
    static void Atomic(string path, string text) {
        NoLinks(path);
        if (text.Length == 0) { File.Delete(path); return; }
        string tmp = path + "." + RandomId();
        try {
            using (var file = new FileStream(tmp, FileMode.CreateNew, FileAccess.Write, FileShare.None)) {
                var bytes = Utf.GetBytes(text);
                file.Write(bytes, 0, bytes.Length);
                file.Flush(true);
            }
            Commit(tmp, path);
        } finally { if (File.Exists(tmp)) File.Delete(tmp); }
    }
    static void Init(string chosen) {
        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
#if SETUP_TEST
        if (Get("INK_TEST_LOCAL") != "") local = Get("INK_TEST_LOCAL");
#endif
        string root = Get("INK_INSTALL");
        HomeOverride = Get("INK_HOME");
        Isolated = root.Length != 0 || HomeOverride.Length != 0;
        Require(!Isolated || root.Length != 0, "隔离运行需要指定 INK_INSTALL，INK_HOME 可以不填。");
        Fallback = Canonical(Isolated ? root : Join(local, "Programs", Product));
        if (HomeOverride.Length != 0) HomeOverride = Canonical(HomeOverride);
        if (!Isolated) Legacy = OldLibrary(local);
#if SETUP
        string former = Isolated ? "" : FormerInstall(local);
        Require(former == "", "这台电脑上还装着旧名字的 " + Former + "：\n" + former +
            "\n\n请先在 Windows「设置 → 应用」里卸载它，再运行这个安装包。批注和资料会保留，新版会接着使用。");
        Existing = FindInstalled(local);
        Require(chosen == null || Existing == "" || Equal(Canonical(chosen), Existing),
            "已经安装在 " + Existing + "。升级只能装在原位置。要换位置，请先卸载，再把原位置里的「" + Data +
            "」文件夹挪到新位置，然后装到新位置。");
        Use(chosen ?? (Existing != "" ? Existing : Fallback));
#else
        // The launcher always serves the folder it was installed into.
        Use(Path.GetDirectoryName(Here));
        Require(Equal(Here, Join(Root, Manager)), "请从安装位置启动，或重新运行安装包。");
#endif
    }
    static void Use(string path) {
        Root = Canonical(path);
        Require(Root.IndexOf('%') < 0, "安装路径中不能带 % 号。");
        Home = HomeFor(Root);
        bool nested = (Root + "\\").StartsWith(Home + "\\", StringComparison.OrdinalIgnoreCase) ||
                      (Home + "\\").StartsWith(Root + "\\", StringComparison.OrdinalIgnoreCase);
        Require(!nested || Equal(Home, Join(Root, Data)),
                "资料要放在安装位置的「" + Data + "」文件夹，或者另一个独立文件夹。");
        Backups = Join(Home, "Backups");
        Profile = Join(Home, "Profiles", "default");
        NoLinks(Backups); NoLinks(Profile);
        foreach (string name in DbFiles) NoLinks(Join(Profile, name));
        Versions = Join(Root, "versions");
        Current = Join(Root, "current.txt");
        Previous = Join(Root, "previous.txt");
        Pending = Join(Root, "pending.txt");
        NoLinks(Versions);
    }
    static bool OwnsLibrary() { return TextAt(Join(Home, DataMarker)) == Signature; }
    static bool IsLink(string p) { return (File.GetAttributes(p) & FileAttributes.ReparsePoint) != 0; }
    static long Size(string dir) {
        Require(!IsLink(dir), "资料文件夹里不能有链接或重解析点。");
        return Directory.GetFiles(dir).Sum(f => new FileInfo(f).Length) + Directory.GetDirectories(dir).Sum(d => Size(d));
    }
    // Deletes a library: the old copy after Adopt, or on request at uninstall. A link inside is
    // removed itself and never followed. Returns how many entries could not be deleted.
    static int RemoveTree(string dir) {
        int left = 0;
        try {
            foreach (var d in Directory.GetDirectories(dir)) {
                if (!IsLink(d)) left += RemoveTree(d);
                else try { Directory.Delete(d); } catch (Exception) { ++left; }
            }
            foreach (var f in Directory.GetFiles(dir)) {
                try { File.SetAttributes(f, FileAttributes.Normal); File.Delete(f); } catch (Exception) { ++left; }
            }
            if (left == 0) { new DirectoryInfo(dir).Attributes = FileAttributes.Normal; Directory.Delete(dir); }
        } catch (Exception) { ++left; }
        return left;
    }
    static string HomeFor(string root) {
        if (HomeOverride != "") return HomeOverride;
        string mine = Join(root, Data);
        return Legacy == "" || File.Exists(Join(mine, "Profiles", "default", Db)) ? mine : Legacy;
    }
    static bool Owns(string dir) { return TextAt(Join(dir, Marker)) == Signature; }
    // A library made by 1.0.3 or earlier, under either name. Its projects are registered by full
    // path; after Adopt moves it, the service rewrites them from moved-from.txt (see studio.py).
    static string OldLibrary(string local) {
        foreach (string name in new[]{Product, Former}) {
            try {
                string dir = Canonical(Join(local, name));
                if (File.Exists(Join(dir, "Profiles", "default", Db))) return dir;
            } catch (Exception) {} // A damaged leftover is left alone and must not block setup.
        }
        return "";
    }
#if SETUP
    // A copy installed under the former name has its own shortcuts and app list entry,
    // which only its own uninstaller removes.
    static string FormerInstall(string local) {
        foreach (string item in new[]{Join(local, Former, "install-path.txt"), ""}) {
            try {
                string dir = item == "" ? Join(local, "Programs", Former) : TextAt(item);
                if (dir != "" && TextAt(Join(dir, ".ink-studio")) == Signature &&
                    TextAt(Join(dir, "current.txt")) != "") return dir;
            } catch (Exception) {} // A stale record must not block setup.
        }
        return "";
    }
    static string FindInstalled(string local) {
        // The app list entry knows a custom folder. 1.0.3 and earlier kept it in the old library.
        var places = new List<string> { Registered() };
        if (!Isolated) try { places.Add(TextAt(Join(local, Product, "install-path.txt"))); } catch (Exception) {}
        places.Add(Fallback);
        foreach (string item in places) {
            try {
                if (item == "") continue;
                string dir = Canonical(item);
                if (Owns(dir) && TextAt(Join(dir, "current.txt")) != "") return dir;
            } catch (Exception) {} // A stale record (removed drive, damaged text) must not block setup.
        }
        return "";
    }
#endif
    static string VersionDir(string id) {
        Require(Regex.IsMatch(id, "^" + VersionPattern + "-[a-f0-9]{12}$"), "程序版本记录损坏，请保留资料并重新安装。");
        var path = Join(Versions, id);
        NoLinks(path);
        return path;
    }
    static string BackupDir(string id) {
        Require(Regex.IsMatch(id, @"^\d{8}-\d{6}-[a-f0-9]{12}$"), "备份记录损坏，请保留资料。");
        var path = Join(Backups, id);
        NoLinks(path);
        return path;
    }
    static string Relative(string parent, string name) {
        Require(name.Length != 0 && !name.Contains('\\') && name.Split('/').All(s =>
             s.Length != 0 && s.IndexOfAny(Path.GetInvalidFileNameChars()) == -1 &&
             !s.EndsWith(".") && !s.EndsWith(" ") &&
             !Regex.IsMatch(s, @"^(con|prn|nul|aux|lpt\d|com\d)(\.|$)", RegexOptions.IgnoreCase)),
             "清单中出现非法路径。");
        var p = Path.GetFullPath(Join(parent, name.Replace('/', '\\')));
        Require(p.StartsWith(parent + "\\", StringComparison.OrdinalIgnoreCase), "清单路径越界。");
        NoLinks(p);
        return p;
    }
    static int Run(string id, string mode, string home) {
        string dir = VersionDir(id), python = Relative(dir, "runtime/pythonw.exe"), script = Relative(dir, "app/server.py");
        Require(File.Exists(python) && File.Exists(script), "缺少运行组件，请重新安装。");
        var info = new ProcessStartInfo(python, "-I -B -X utf8 \"" + script + "\" " + mode) {
            WorkingDirectory = Join(dir, "app"), CreateNoWindow = true, UseShellExecute = false,
            WindowStyle = ProcessWindowStyle.Hidden
        };
        info.EnvironmentVariables["INK_HOME"] = home;
        info.EnvironmentVariables["INK_INSTALL"] = Root;
        using (var proc = Process.Start(info)) {
            if (!proc.WaitForExit(90000)) {
                if (mode == "--check") { proc.Kill(); proc.WaitForExit(); }
                throw new InvalidOperationException("服务响应超时，请先退出 INKing Studio 再重试。");
            }
            return proc.ExitCode;
        }
    }
    static void Stop(string id) {
        if (id.Length != 0) Require(Run(id, "--stop", Home) == 0,
            "后台服务未能停止，请先完成导出、保存草稿并退出，再重试。");
    }
    static void FreeSpace(string dir, long needed) {
        long free = new DriveInfo(Path.GetPathRoot(dir)).AvailableFreeSpace;
#if SETUP_TEST
        if (Get("INK_TEST_LOW_SPACE") == "1") free = 0;
#endif
        Require(free >= needed, "可用空间不足，请至少预留 " + ((needed >> 20) + 1) + " MB 后重试。");
    }
    static long DbSize() {
        return DbFiles.Select(s => Join(Profile, s)).Where(File.Exists).Sum(s => new FileInfo(s).Length);
    }
    static void CopyDb(string src, string dest) {
        NoLinks(dest);
        Directory.CreateDirectory(dest);
        foreach (var name in DbFiles) {
            var a = Join(src, name); var b = Join(dest, name);
            NoLinks(a); NoLinks(b);
            if (!File.Exists(a)) { File.Delete(b); continue; }
            var tmp = b + "." + RandomId();
            try {
                using (var from = new FileStream(a, FileMode.Open, FileAccess.Read, FileShare.None))
                using (var to = new FileStream(tmp, FileMode.CreateNew, FileAccess.Write, FileShare.None)) {
                    from.CopyTo(to); to.Flush(true);
                }
                Require(Digest(a) == Digest(tmp), "数据库快照校验失败。");
                Commit(tmp, b);
            } finally { if (File.Exists(tmp)) File.Delete(tmp); }
        }
    }
    static string Snapshot(string old, string purpose) {
        string id = DateTime.UtcNow.ToString("yyyyMMdd-HHmmss") + "-" + RandomId();
        string path = BackupDir(id);
        CopyDb(Profile, path);
        var hashes = DbFiles.Where(n => File.Exists(Join(path, n))).Select(n => Digest(Join(path, n)) + " " + n);
        Atomic(Join(path, "snapshot.txt"), Signature + "\n" + old + "\n" + purpose + "\n" + String.Join("\n", hashes));
        Log(purpose + " snapshot=" + id + " version=" + old);
        return id;
    }
    static string VerifiedSnapshot(string id, string old) {
        var path = BackupDir(id);
        var info = TextAt(Join(path, "snapshot.txt")).Split('\n');
        Require(info.Length >= 3 && info[0] == Signature && info[1] == old, "配套备份缺失或版本不符。");
        foreach (string n in DbFiles) NoLinks(Join(path, n));
        var hashes = DbFiles.Where(n => File.Exists(Join(path, n))).Select(n => Digest(Join(path, n)) + " " + n);
        Require(info.Skip(3).SequenceEqual(hashes), "配套备份校验失败，请保留原文件。");
        return path;
    }
    // A pending record survives an interrupted database migration and pointer swap.
    static void Recover() {
        if (!File.Exists(Pending)) return;
        string[] lines = TextAt(Pending).Split(new[]{'\n'}, 3);
        Require(lines.Length >= 2, "恢复记录不完整，已保留当前资料。");
        string old = lines[0], snap = lines[1];
        if (old.Length != 0) VersionDir(old);
        var backup = VerifiedSnapshot(snap, old);
        Snapshot(TextAt(Current), "interrupted");
        CopyDb(backup, Profile);
        Atomic(Current, old);
        Atomic(Previous, lines.Length == 3 ? lines[2] : "");
        Atomic(Pending, "");
        Log("recovered " + old + " from " + snap);
        Tell("上次切换未完成，已恢复切换前的程序与资料。中断时的数据也保存在 Backups 中。");
    }
    static void ClearProbe(string path) {
        // Only the fresh, random probe created for this invocation is disposable.
        NoLinks(path);
        foreach (var p in Directory.GetFileSystemEntries(path)) {
            NoLinks(p);
            if (Directory.Exists(p)) ClearProbe(p);
            else File.Delete(p);
        }
        Directory.Delete(path);
    }
    static void Switch(string target, string restore, Stream freshManager = null, string managerHash = null) {
        string old = TextAt(Current);
        long restoreSize = restore == "" ? 0 : DbFiles.Select(n => Join(VerifiedSnapshot(restore, target), n))
            .Where(File.Exists).Sum(s => new FileInfo(s).Length);
        FreeSpace(Home, 4 * (DbSize() + restoreSize) + (32L << 20));
        Stop(old);
        Directory.CreateDirectory(Profile);
        string snap = Snapshot(old, restore == "" ? "before-install" : "before-rollback");
        string source = restore == "" ? VerifiedSnapshot(snap, old) : VerifiedSnapshot(restore, target);
        string probe = Join(Home, ".check-" + RandomId());
        Require(!Directory.Exists(probe), "验证目录被占用。");
        try {
            CopyDb(source, Join(probe, "Profiles", "default"));
            Require(Run(target, "--check", probe) == 0,
                    "候选版本未通过副本检查，原程序和资料未切换。请保留原版本。");
        } finally {
            try { if (Directory.Exists(probe)) ClearProbe(probe); }
            catch { Log("probe cleanup pending"); }
        }
        Atomic(Pending, old + "\n" + snap + "\n" + TextAt(Previous));
        try {
            if (restore != "") CopyDb(source, Profile);
            Require(Run(target, "--check", Home) == 0, "新版本检查失败，已启动恢复。");
#if SETUP_TEST
            if (Get("INK_TEST_INTERRUPT") == "1") Environment.Exit(73);
#endif
            if (old != "" && old != target) Atomic(Previous, old + "\n" + snap);
            Atomic(Current, target);
            if (freshManager != null) {
                string tmp = Join(Root, ".manager-" + RandomId());
                try {
                    using (var stream = new FileStream(tmp, FileMode.CreateNew, FileAccess.Write, FileShare.None)) freshManager.CopyTo(stream);
                    Require(Digest(tmp) == managerHash, "启动组件校验失败。");
                    Commit(tmp, Join(Root, Manager));
                } finally { if (File.Exists(tmp)) File.Delete(tmp); }
            }
            Atomic(Pending, "");
            Log("activated " + target);
        } catch {
            Recover();
            throw;
        }
    }

    // Treat the inventory as data. Never recursively delete an installation directory.
    static void InventoryAction(string id, bool remove) {
        string dir = VersionDir(id), list = Join(dir, Inventory);
        string[] lines = TextAt(list).Split('\n');
        Require(lines[0] == Signature + " " + id, "找不到对应的安装清单。");
        var dirs = new HashSet<string>();
        foreach (var item in lines.Skip(1)) {
            Require(item.Length >= 66 && item[64] == ' ', "安装清单损坏。");
            string p = Relative(dir, item.Substring(65));
            bool matches = File.Exists(p) && Digest(p) == item.Substring(0, 64);
            if (!remove) Require(matches, "已安装的组件缺失或有改动。请保留现场，再安装新版本。");
            else {
                if (matches) File.Delete(p);
                for (var parent = Path.GetDirectoryName(p); parent.Length > dir.Length; parent = Path.GetDirectoryName(parent))
                    dirs.Add(parent);
            }
        }
        if (remove) {
            File.Delete(list);
            foreach (var d in dirs.OrderByDescending(d => d.Length)) RemoveEmpty(d);
            RemoveEmpty(dir);
        }
    }
    static void RemoveVersion(string name) {
        if (Regex.IsMatch(name, "^" + VersionPattern + "-[a-f0-9]{12}$") &&
            File.Exists(Join(Versions, name, Inventory))) InventoryAction(name, true);
    }
    static void RemoveEmpty(string dir) {
        if (Directory.Exists(dir) && !Directory.EnumerateFileSystemEntries(dir).Any()) Directory.Delete(dir);
    }
    // WScript.Shell can only save names and paths that fit the system code page, so the
    // Chinese entries were missing on an English Windows. The shell interface is Unicode.
    [ComImport, Guid("00021401-0000-0000-C000-000000000046")] class ShellLink {}
    [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("000214F9-0000-0000-C000-000000000046")]
    interface IShellLink {
        void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder text, int size, IntPtr data, uint flags);
        void GetIDList(out IntPtr list);
        void SetIDList(IntPtr list);
        void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder text, int size);
        void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string text);
        void GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder text, int size);
        void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string text);
        void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder text, int size);
        void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string text);
        void GetHotkey(out short key);
        void SetHotkey(short key);
        void GetShowCmd(out int show);
        void SetShowCmd(int show);
        void GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder text, int size, out int index);
        void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string text, int index);
        void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string text, uint reserved);
        void Resolve(IntPtr window, uint flags);
        void SetPath([MarshalAs(UnmanagedType.LPWStr)] string text);
    }
    static bool Ours(string path, string args) {
        var link = (IShellLink)new ShellLink();
        ((IPersistFile)link).Load(path, 0);
        StringBuilder target = new StringBuilder(1024), given = new StringBuilder(1024);
        link.GetPath(target, target.Capacity, IntPtr.Zero, 0);
        link.GetArguments(given, given.Capacity);
        return Equal(target.ToString(), Join(Root, Manager)) && given.ToString() == args;
    }
    static void Shortcut(string dir, string label, string args, bool remove) {
        if (String.IsNullOrEmpty(dir)) return;
        try {
            if (!remove) Directory.CreateDirectory(dir);
            if (!Directory.Exists(dir)) return;
            for (int i = 1; i <= 20; ++i) {
                string path = Join(dir, label + (i == 1 ? "" : " (" + i + ")") + ".lnk");
                if (!File.Exists(path) && remove) continue;
                if (File.Exists(path)) {
                    if (!Ours(path, args)) continue;
                    if (remove) File.Delete(path);
                    return;
                }
                var link = (IShellLink)new ShellLink();
                link.SetPath(Join(Root, Manager));
                link.SetArguments(args);
                link.SetWorkingDirectory(Root);
                link.SetIconLocation(Join(Root, Manager), 0);
                link.SetDescription(label);
                ((IPersistFile)link).Save(path, true);
                return;
            }
            // Nothing to remove: the entry was never created or the user already deleted it.
            if (!remove) throw new IOException();
        } catch (Exception ex) {
            Log("shortcut failed " + ex.GetType().Name);
            Tell("部分入口未能更新。可直接从程序目录运行 " + Manager + "。");
        }
    }
    // Isolated runs leave the desktop, start menu and the Windows app list alone.
    static bool Integrate {
        get {
#if SETUP_TEST
            // Unless a test sends those entries to a folder and a registry key of its own.
            if (Get("INK_TEST_SHELL") != "") return true;
#endif
            return !Isolated;
        }
    }
    static string Place(Environment.SpecialFolder folder) {
#if SETUP_TEST
        if (Get("INK_TEST_SHELL") != "") return Join(Get("INK_TEST_SHELL"), folder.ToString());
#endif
        return Environment.GetFolderPath(folder);
    }
    // The entry under Windows Settings > Apps, for the current user.
    static string AppKey {
        get {
            string parent = @"Software\Microsoft\Windows\CurrentVersion\Uninstall";
#if SETUP_TEST
            if (Get("INK_TEST_SHELL") != "") parent = @"Software\INKTest\" + Path.GetFileName(Get("INK_TEST_SHELL"));
#endif
            return parent + "\\" + Product;
        }
    }
    static string Registered() {
        if (!Integrate) return "";
        try {
            using (var key = Registry.CurrentUser.OpenSubKey(AppKey))
                return key == null ? "" : key.GetValue("InstallLocation") as string ?? "";
        } catch (Exception) { return ""; }
    }
    static void Register(bool remove) {
        if (!Integrate) return;
        string name = AppKey;
        try {
            if (remove) {
                using (var key = Registry.CurrentUser.OpenSubKey(name)) {
                    // Leave an entry that belongs to another copy alone.
                    if (key == null || !Equal(key.GetValue("InstallLocation") as string, Root)) return;
                }
                Registry.CurrentUser.DeleteSubKeyTree(name, false);
                return;
            }
            string id = TextAt(Current), exe = Join(Root, Manager), command = "\"" + exe + "\" --uninstall";
            long size = Directory.GetFiles(Versions, "*", SearchOption.AllDirectories).Sum(f => new FileInfo(f).Length);
            using (var key = Registry.CurrentUser.CreateSubKey(name)) {
                key.SetValue("DisplayName", Title);
                key.SetValue("DisplayVersion", id.Substring(0, id.Length - 13));
                key.SetValue("DisplayIcon", exe + ",0");
                key.SetValue("InstallLocation", Root);
                key.SetValue("UninstallString", command);
                key.SetValue("QuietUninstallString", command + " --silent");
                key.SetValue("EstimatedSize", (int)(size >> 10), RegistryValueKind.DWord);
                key.SetValue("NoModify", 1, RegistryValueKind.DWord);
                key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
            }
        } catch (Exception ex) {
            Log("app list entry failed " + ex.GetType().Name);
            if (!remove) Tell("未能登记到系统的应用列表。卸载请使用开始菜单或安装文件夹里的入口。");
        }
    }
    // One command that always starts the active version, so what a user pasted into an agent keeps
    // working after an upgrade. ASCII only: cmd.exe reads the file in the system code page.
    const string AgentName = "agent.cmd";
    const string AgentText = "@echo off\r\nset /p INK_CURRENT=<\"%~dp0current.txt\"\r\n" +
        "\"%~dp0versions\\%INK_CURRENT%\\runtime\\python.exe\" -I -B -X utf8 " +
        "\"%~dp0versions\\%INK_CURRENT%\\app\\agent.py\" %*\r\n";
    static void AgentCommand(bool remove) {
        string path = Join(Root, AgentName);
        if (!remove) Atomic(path, AgentText);
        else if (File.Exists(path) && File.ReadAllText(path) == AgentText) File.Delete(path);
    }
    static void Links(bool remove) {
        AgentCommand(remove);
        // This one stays inside the program folder.
        Shortcut(Root, "卸载 " + Title, "--uninstall", remove);
        Register(remove);
        if (!Integrate) return;
        string menu = Join(Place(Environment.SpecialFolder.Programs), Title);
        if (remove || DesktopIcon)
            Shortcut(Place(Environment.SpecialFolder.DesktopDirectory), Title, "", remove);
        Shortcut(menu, Title, "", remove);
        Shortcut(menu, "关闭后台服务", "--stop", remove);
        Shortcut(menu, "退回上一版本", "--rollback", remove);
        // The name up to 1.1.0-beta.1, from before the uninstaller asked about the library.
        Shortcut(menu, "卸载 INKing Studio（保留资料）", "--uninstall", true);
        Shortcut(menu, "卸载 " + Title, "--uninstall", remove);
        if (remove) try { RemoveEmpty(menu); } catch {}
    }
#if SETUP
    static string Browser() {
        var folders = new[]{Environment.SpecialFolder.ProgramFiles, Environment.SpecialFolder.ProgramFilesX86,
                            Environment.SpecialFolder.LocalApplicationData};
        foreach (string name in new[]{"Google\\Chrome\\Application\\chrome.exe", "Microsoft\\Edge\\Application\\msedge.exe"})
            foreach (var k in folders) {
                string d = Environment.GetFolderPath(k);
                if (d != "" && File.Exists(Join(d, name))) return name.StartsWith("Google") ? "Chrome" : "Edge";
            }
        throw new InvalidOperationException("没有在默认位置找到 Chrome 或 Edge。请先确认浏览器可用，再运行安装包。不会自动下载。");
    }
    static Stream Resource(string name, string expected) {
        Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream(name);
        Require(s != null && Hash(s) == expected, "内置组件校验失败。安装包可能已损坏，请重新下载。");
        s.Position = 0;
        return s;
    }
    static Version Order(string version) {
        var tokens = version.Split('-');
        var suffix = tokens.Length == 1 ? new[]{"release", "0"} : tokens[1].Split('.');
        var stage = Array.IndexOf(new[]{"alpha", "beta", "rc", "release"}, suffix[0]);
        return new Version(tokens[0] + "." + (stage * 1000000 + int.Parse(suffix[1])));
    }
    static void Extract(ZipArchive z, string id) {
        string dir = VersionDir(id);
        var entries = new List<string> { Signature + " " + id };
        if (Directory.Exists(dir)) {
            InventoryAction(id, false);
            foreach (var e in z.Entries)
                using (var src = e.Open()) Require(Digest(Relative(dir,e.FullName)) == Hash(src), "同版程序校验失败。");
            return;
        }
        string stage = Join(Root, ".staging-" + RandomId());
        Require(!Directory.Exists(stage), "准备目录被占用。");
        Directory.CreateDirectory(stage);
        try {
            int done = 0;
            foreach (var entry in z.Entries) {
                Report("正在解压文件…", 5 + 75 * done++ / z.Entries.Count);
                string file = Relative(stage, entry.FullName);
                Require(Path.GetFullPath(Join(dir,entry.FullName)).Length < 257, "文件路径过长，请缩短安装路径。");
                Directory.CreateDirectory(Path.GetDirectoryName(file));
                using (var src = entry.Open())
                using (var dst = new FileStream(file, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                    src.CopyTo(dst);
                Require(new FileInfo(file).Length == entry.Length, "解包时文件不完整。");
                entries.Add(Digest(file) + " " + entry.FullName);
            }
            Atomic(Join(stage, Inventory), String.Join("\n", entries));
            Directory.Move(stage, dir);
        } finally { if (Directory.Exists(stage)) ClearProbe(stage); }
    }
    static void Report(string text, int percent) {
        if (Progress != null) Progress(text, percent);
    }
    // Each version takes about 285 MB. Keep the active one and the one "退回上一版本" returns to.
    static void Prune() {
        string current = TextAt(Current), previous = TextAt(Previous).Split('\n')[0];
        foreach (var path in Directory.GetDirectories(Versions)) {
            string name = Path.GetFileName(path);
            if (name == current || name == previous) continue;
            try { RemoveVersion(name); Log("pruned " + name); }
            catch (Exception ex) { Log("prune failed " + name + " " + ex.GetType().Name); }
        }
    }
    [DllImport("shell32.dll")]
    static extern void SHChangeNotify(int change, uint flags, IntPtr item1, IntPtr item2);
    static void Install() {
        Browser();
        string id = Build.Version + "-" + Build.ZipHash.Substring(0,12);
        using (var payload = Resource("Payload", Build.ZipHash))
        using (var launcher = Resource("Launcher", Build.LauncherHash))
        using (var zip = new ZipArchive(payload, ZipArchiveMode.Read)) {
            long bytes = zip.Entries.Sum(e => e.Length);
            Require(bytes <= 400L << 20 && zip.Entries.Count < 18001, "安装内容超出允许范围。");
            long space = bytes + (16L << 20);
            string old = TextAt(Current);
            if (old.Length != 0) {
                VersionDir(old);
                string v = old.Substring(0, old.Length - 13);
                int order = Order(Build.Version).CompareTo(Order(v));
                Require(order > 0 || old == id || (Build.Local && order == 0),
                    "版本较旧或同一版本的内容有变化。请使用新版安装包，或从开始菜单选择退回上一版本。");
            }
            // Reject a folder that is too deep before anything is written into it.
            int depth = VersionDir(id).Length + 1;
            Require(zip.Entries.All(e => depth + e.FullName.Length < 257), "文件路径过长，请换一个更短的安装位置。");
            FreeSpace(Root, space + (Equal(Path.GetPathRoot(Home), Path.GetPathRoot(Root)) ? 4*DbSize() + (32L<<20) : 0));
            FreeSpace(Home, 4 * DbSize() + (32L << 20));
            Directory.CreateDirectory(Versions);
            Atomic(Join(Root, Marker), Signature);
            Directory.CreateDirectory(Home);
            Atomic(Join(Home, DataMarker), Signature);
            CanLog = true;
            Log("install " + id);
            // An uninstall that ran from the program folder leaves its launcher here (see Uninstall).
            string cache = Join(Home, "Cache");
            if (Directory.Exists(cache))
                foreach (var f in Directory.GetFiles(cache, "retired-*.exe")) try { File.Delete(f); } catch {}
            Extract(zip, id);
            NoLinks(Join(Root, Manager));
            Report("正在备份资料并做启动检查…", -1);
            Switch(id, "", launcher, Build.LauncherHash);
            Report("正在清理更早的版本…", 92);
            Prune();
            Report("正在创建快捷方式…", 95);
            Links(false);
            // Windows caches icons by path and would keep showing the launcher's previous one.
            // SHCNE_ASSOCCHANGED makes it read them again.
            if (Integrate) SHChangeNotify(0x08000000, 0, IntPtr.Zero, IntPtr.Zero);
            Adopt();
        }
    }
    // Up to 1.0.3 the library lived in %LOCALAPPDATA%. Once the new version is active, the whole
    // folder moves into the program folder. If that fails (a file in use, too little space), the
    // library stays where it is and keeps working, and the next install tries again.
    static void Adopt() {
        string source = Home, target = Join(Root, Data), note = Join(source, "moved-from.txt");
        if (Legacy == "" || !Equal(source, Legacy)) return;
        Report("正在把资料搬到安装位置…", 97);
        bool sameDrive = Equal(Path.GetPathRoot(source), Path.GetPathRoot(target));
        string stage = Join(Root, ".data-" + RandomId());
        try {
            foreach (var old in Directory.GetDirectories(Root, ".data-*")) ClearProbe(old);
            Stop(TextAt(Current));
            NoLinks(target);
            if (Directory.Exists(target)) {
                Require(!Directory.EnumerateFileSystemEntries(target).Any(), "安装位置的「" + Data + "」文件夹里已经有东西。");
                Directory.Delete(target);
            }
            // The service reads this once it runs from the new place and rewrites the old paths.
            Atomic(note, source);
            if (sameDrive) {
                // Antivirus and indexing hold files for a moment after the service stops.
                for (int i = 0; ; ++i) {
                    try { Directory.Move(source, target); break; }
                    catch (Exception) { if (i == 4) throw; Thread.Sleep(500); }
                }
            } else {
                FreeSpace(Root, Size(source) + (32L << 20));
                CopyTree(source, stage);
                Directory.Move(stage, target);
            }
        } catch (Exception ex) {
            try { if (Directory.Exists(stage)) ClearProbe(stage); } catch {}
            try { if (File.Exists(note)) File.Delete(note); } catch {}
            Log("library kept in place " + ex.GetType().Name);
            Tell("资料还在原来的文件夹，软件照常使用：\n" + source + "\n\n没能搬到安装位置：" + Explain(ex) +
                 "\n关掉 INKing Studio 的窗口后重新运行安装包，会再搬一次。");
            return;
        }
        Use(Root);
        try { File.Delete(Join(Home, "install-path.txt")); } catch {}
        Log("library moved into the program folder");
        if (sameDrive) return;
        int left = RemoveTree(source);
        if (left > 0) {
            Log("old library not removed, entries left " + left);
            Tell("资料已经搬到：\n" + Home + "\n\n原来的文件夹里还有些文件没删掉，可以手动删除：\n" + source);
        }
    }
    static void CopyTree(string from, string to) {
        Require(!IsLink(from), "资料文件夹里不能有链接或重解析点。");
        Directory.CreateDirectory(to);
        foreach (var f in Directory.GetFiles(from)) {
            Require(!IsLink(f), "资料文件夹里不能有链接或重解析点。");
            string t = Join(to, Path.GetFileName(f));
            File.Copy(f, t);
            Require(new FileInfo(t).Length == new FileInfo(f).Length, "复制资料时文件不完整。");
        }
        foreach (var d in Directory.GetDirectories(from)) CopyTree(d, Join(to, Path.GetFileName(d)));
    }
#else
    static void Rollback() {
        var pair = TextAt(Previous).Split('\n');
        Require(pair.Length == 2, "没有可以退回的配套版本和数据库。");
        InventoryAction(pair[0], false);
        VerifiedSnapshot(pair[1], pair[0]);
        if (!Ask("退回 " + pair[0] + " 和当时的数据库？\n\n请先完成导出并保存草稿。当前库会另存到 Backups，本次新增内容不会自动合并。再次退回可切回当前版本。")) return;
        Switch(pair[0], pair[1]);
        Register(false);
        Tell("已退回。新增工作保存在切换前的数据库副本中，需自行核对。\n" + Backups);
    }
    static void Uninstall(bool keep) {
        if (!Silent) {
            Application.EnableVisualStyles();
            using (var window = new UninstallWindow(keep)) {
                if (window.ShowDialog() != DialogResult.OK) return;
                keep = window.Keep;
            }
        }
        Require(keep || OwnsLibrary(), "认不出这个资料文件夹，没有删除任何东西：\n" + Home);
        Stop(TextAt(Current));
        // Shortcuts start the launcher inside the program folder, and Windows cannot remove
        // a folder that is some process's working directory.
        Directory.SetCurrentDirectory(Environment.SystemDirectory);
        string doomed = keep ? "" : SetAside();
        // Windows keeps the running executable mapped. On the same drive it can be retired into the
        // library's cache. When the library goes too, or is on another drive, it is deleted after exit.
        bool retire = keep && Equal(Path.GetPathRoot(Here), Path.GetPathRoot(Home));
        try {
            Links(true);
            if (Directory.Exists(Versions)) {
                foreach (var path in Directory.GetDirectories(Versions)) RemoveVersion(Path.GetFileName(path));
                RemoveEmpty(Versions);
            }
            Atomic(Current, ""); Atomic(Previous, "");
            if (retire) {
                string cache = Join(Home, "Cache");
                NoLinks(cache);
                Directory.CreateDirectory(cache);
                string retired = Join(cache, "retired-" + Digest(Here).Substring(0, 16) + ".exe");
                NoLinks(retired);
                if (File.Exists(retired) && Digest(retired) == Digest(Here)) File.Delete(retired);
                if (File.Exists(retired)) retired = Join(cache, "retired-" + RandomId() + ".exe");
                File.Move(Here, retired);
                try { File.Delete(retired); } catch { Log("retired launcher in cache"); }
            }
            Atomic(Join(Root, Marker), "");
        } catch {
            if (doomed != "") { Directory.Move(doomed, Home); CanLog = true; }
            throw;
        }
        if (keep) {
            // A library not yet moved out of %LOCALAPPDATA% still records this folder for 1.0.3's setup.
            string pointer = Join(Home, "install-path.txt");
            if (Equal(Home, Legacy) && Equal(TextAt(pointer), Root)) Atomic(pointer, "");
        }
        int left = keep ? 0 : RemoveTree(doomed);
        RemoveEmpty(Root);
        Log("uninstalled");
        bool extra = Directory.Exists(Root) && Directory.EnumerateFileSystemEntries(Root).Any(p =>
            !Equal(p, Here) && !Equal(p, Home) && !Equal(p, doomed));
        Tell("已卸载 INKing Studio。" +
             (keep ? "批注、草稿、备份和日志都保留在：\n" + Home + "\n\n重新装到原位置就能接着用。"
              : left == 0 ? "资料也已经删除。"
              : "资料里还有 " + left + " 项没删掉，可以手动删除这个文件夹：\n" + doomed) +
             (extra ? "\n检测到额外文件或有改动的组件，已原样保留在安装目录。" : ""));
        if (!retire) DeleteSelfAfterExit();
    }
    // Renaming fails while any file inside is open, so a library in use is noticed before the
    // program or any data is touched. The new name is short to keep long paths inside valid.
    static string SetAside() {
        string parent = Path.GetDirectoryName(Home), aside = "";
        for (int i = 0; aside == "" || Directory.Exists(aside) || File.Exists(aside); ++i) aside = Join(parent, "~" + i);
        for (int i = 0; ; ++i) {
            try { Directory.Move(Home, aside); break; }
            catch (Exception) {
                Require(i < 4, "资料里有文件正在使用，程序和资料都还没有删除。请关掉 INKing Studio 的窗口，再卸载一次。");
                Thread.Sleep(500);
            }
        }
        CanLog = false; // The log lives in the library; writing to it would create the folder again.
        return aside;
    }
    // A hidden shell removes the launcher once this process has ended, then removes the
    // program folder only if that leaves it empty (rmdir without /s).
    static void DeleteSelfAfterExit() {
        var info = new ProcessStartInfo(Join(Environment.SystemDirectory, "cmd.exe"),
            "/d /v:off /c ping -n 3 127.0.0.1 >nul & del /f /q \"" + Here + "\" & rmdir \"" + Root + "\"") {
            WorkingDirectory = Environment.SystemDirectory, CreateNoWindow = true, UseShellExecute = false
        };
        using (Process.Start(info)) {}
    }
#endif
    static int Execute(string[] args) {
        // --delete-data goes with --uninstall and clears the "keep my data" box beforehand.
        bool keep = !args.Contains("--delete-data");
        string[] words = args.Where(x => x != "--silent" && x != "--delete-data").ToArray();
        Require(words.Length <= 1, "命令参数不正确。");
        string mode = words.Length == 0 ? "" : words[0];
        Require(keep || mode == "--uninstall", "命令参数不正确。");
        bool ours = TextAt(Join(Root, Marker)) == Signature;
#if SETUP
        Require(mode == "", "安装包仅支持 --silent 选项。");
        // After an uninstall the program folder still holds the library, so reinstalling there finds it.
        Require(ours || !Directory.Exists(Root) || Directory.EnumerateFileSystemEntries(Root).All(p =>
                    Equal(p, Join(Root, Data)) && TextAt(Join(p, DataMarker)) == Signature),
                "目标文件夹已有其他内容，为避免覆盖已停止安装。");
#else
        Require(ours, "未找到有效的安装记录。");
#endif
        CanLog = ours;
        if (ours) Recover();
#if SETUP
        Install();
#else
        if (mode == "--rollback") Rollback();
        else if (mode == "--uninstall") Uninstall(keep);
        else {
            Require(new[]{"", "--stop", "--check", "--quiet"}.Contains(mode), "不支持的操作。");
            int result = Run(TextAt(Current), mode, Home);
            if (result != 0) Log("server exit " + result);
            return result;
        }
#endif
        return 0;
    }
    static int Guarded(string[] args) {
        string key;
        using (var data = new MemoryStream(Utf.GetBytes(Root.ToUpperInvariant()))) key = Hash(data);
        using (var guard = new Mutex(false, @"Local\INK.Setup." + key)) {
            try { Require(guard.WaitOne(1500), "正在启动或更新 INKing Studio，请稍后再试。"); }
            catch (AbandonedMutexException) {}
            try { return Execute(args); }
            finally { guard.ReleaseMutex(); }
        }
    }
    static string Explain(Exception ex) {
        if (ex is InvalidOperationException) return ex.Message;
        if (ex is UnauthorizedAccessException)
            return "没有写入权限。请换一个当前账户可以写入的文件夹（Program Files 这类位置需要管理员权限）。";
        return "操作未完成，请检查文件占用、权限与磁盘空间。";
    }
    static int Fail(Exception ex) {
        string msg = Explain(ex);
        Log("error " + ex.GetType().Name + " " + msg);
        if (!Silent) MessageBox.Show(msg, Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
        return 1;
    }
    [STAThread]
    static int Main(string[] args) {
        Silent = args.Any(x => new[]{"--silent", "--quiet", "--check", "--stop"}.Contains(x));
        string chosen = null;
#if SETUP
        // --dir=<folder> picks the program folder for unattended installs.
        foreach (string a in args) if (a.StartsWith("--dir=")) chosen = a.Substring(6);
        args = args.Where(a => !a.StartsWith("--dir=")).ToArray();
#endif
        try {
            Init(chosen);
#if SETUP
            if (!Silent && args.Length == 0) {
                Application.EnableVisualStyles();
                using (var window = new SetupWindow(chosen)) { Application.Run(window); return window.Result; }
            }
#endif
            return Guarded(args);
        } catch (Exception ex) { return Fail(ex); }
    }
}
