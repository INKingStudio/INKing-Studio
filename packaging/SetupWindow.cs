// The one-page setup window. Compiled with Installer.cs; only the installer (SETUP) contains it.
#if SETUP
using System;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;

internal static partial class App {
    sealed class SetupWindow : Form {
        internal int Result = 1;
        readonly TextBox path = new TextBox();
        readonly Button browse = new Button(), go = new Button(), cancel = new Button();
        readonly CheckBox desktop = new CheckBox(), launch = new CheckBox();
        readonly ProgressBar bar = new ProgressBar();
        readonly Label space = new Label(), status = new Label(), where = new Label();
        readonly long required;
        bool busy, finished;
#if SETUP_TEST
        // Tests draw the window off screen without taking focus.
        protected override bool ShowWithoutActivation { get { return Get("INK_TEST_WINDOW") != ""; } }
#endif

        internal SetupWindow(string chosen) {
            using (var data = Assembly.GetExecutingAssembly().GetManifestResourceStream("Payload"))
            using (var zip = new ZipArchive(data, ZipArchiveMode.Read))
                required = zip.Entries.Sum(e => e.Length) + (16L << 20);
            bool upgrade = Existing != "";

            SuspendLayout();
            // Positions below are for 96 DPI and are scaled once at the end. WinForms' own DPI
            // scaling enlarged fixed-size labels twice, so they covered the controls under them.
            AutoScaleMode = AutoScaleMode.None;
            Font = SystemFonts.MessageBoxFont;
            Text = Title + " 安装";
            Icon = Icon.ExtractAssociatedIcon(Here);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(560, 400);

            var heading = Note(Title + "  " + Build.Version, 20, 16, 30);
            heading.Font = new Font(Font.FontFamily, 13F, FontStyle.Bold);
            Note(upgrade ? "已经安装过，将在原位置升级。" : "安装位置", 20, 58, 22);

            path.SetBounds(20, 82, 426, 26);
            path.Text = chosen ?? Root;
            path.ReadOnly = upgrade;
            path.TextChanged += delegate { ShowSpace(); };
            browse.SetBounds(454, 80, 86, 30);
            browse.Text = "浏览…";
            browse.Enabled = !upgrade;
            browse.Click += delegate { Browse(); };
            space.SetBounds(20, 112, 520, 22);
            space.ForeColor = SystemColors.GrayText;

            desktop.SetBounds(20, 142, 520, 26);
            desktop.Text = "创建桌面快捷方式";
            desktop.Checked = true;
            launch.SetBounds(20, 168, 520, 26);
            launch.Text = "安装完成后打开";
            launch.Checked = true;

            where.SetBounds(20, 202, 520, 62);
            Note("这是未签名的构建，请确认来源可信。安装时会停止正在运行的工作台，并先备份资料库。", 20, 272, 40)
                .ForeColor = SystemColors.GrayText;

            status.SetBounds(20, 316, 520, 20);
            bar.SetBounds(20, 338, 520, 10);
            bar.Visible = false;

            go.SetBounds(348, 360, 92, 30);
            go.Text = upgrade ? "升级" : "安装";
            go.Click += delegate { if (finished) Close(); else Begin(); };
            cancel.SetBounds(448, 360, 92, 30);
            cancel.Text = "取消";
            cancel.Click += delegate { Close(); };

            Controls.AddRange(new Control[]{path, browse, space, desktop, launch, where, status, bar, go, cancel});
            AcceptButton = go;
            CancelButton = cancel;
            FormClosing += delegate(object s, FormClosingEventArgs e) { if (busy) e.Cancel = true; };
            using (var screen = CreateGraphics()) Scale(new SizeF(screen.DpiX / 96F, screen.DpiY / 96F));
            ResumeLayout(false);
            ShowSpace();
#if SETUP_TEST
            TestHooks();
#endif
        }

        Label Note(string text, int x, int y, int height) {
            var label = new Label { Text = text };
            label.SetBounds(x, y, 520, height);
            Controls.Add(label);
            return label;
        }

        void ShowSpace() {
            string need = "需要约 " + ((required >> 20) + 1) + " MB", picked = path.Text.Trim();
            try {
                var drive = new DriveInfo(Path.GetPathRoot(picked));
                space.Text = need + "，" + drive.Name + " 可用 " + (drive.AvailableFreeSpace >> 30) + " GB";
            } catch (Exception) { space.Text = need; }
            // The library follows the program folder. One left in %LOCALAPPDATA% by 1.0.3 moves there too.
            string home = HomeOverride != "" ? HomeOverride : Join(picked, Data);
            try { if (HomeOverride == "") home = Join(Canonical(picked), Data); } catch (Exception) {}
            bool moving = HomeOverride == "" && Legacy != "" && !File.Exists(Join(home, "Profiles", "default", Db));
            where.Text = (moving ? "原来的批注、草稿和备份装好后会搬到下面的文件夹，卸载时可以选择保留或删除：\n"
                                 : "批注、草稿和备份保存在下面的文件夹，卸载时可以选择保留或删除：\n") + home;
        }

        // A folder that already holds other things gets its own subfolder.
        static string Suggest(string picked) {
            try {
                if (picked.Length > 3 && (Owns(picked) || !Directory.EnumerateFileSystemEntries(picked).Any()))
                    return picked;
            } catch (Exception) {}
            return Join(picked, Product);
        }

        void Browse() {
            using (var dialog = new FolderBrowserDialog()) {
                dialog.Description = "选择安装位置。所选文件夹非空时，会在里面新建 " + Product + " 子文件夹。";
                if (dialog.ShowDialog(this) == DialogResult.OK) path.Text = Suggest(dialog.SelectedPath);
            }
        }

        void Busy(bool value) {
            busy = value;
            go.Enabled = cancel.Enabled = desktop.Enabled = launch.Enabled = !value;
            browse.Enabled = !value && Existing == "";
            path.ReadOnly = value || Existing != "";
            bar.Visible = value;
        }

        void Begin() {
            try { if (Existing == "") Use(path.Text.Trim()); }
            catch (Exception ex) { Warn(ex); return; }
            DesktopIcon = desktop.Checked;
            bool open = launch.Checked;
            Busy(true);
            status.Text = "正在检查…";
            bar.Style = ProgressBarStyle.Continuous;
            bar.Value = 0;
            Progress = (text, percent) => BeginInvoke((Action)(() => {
                status.Text = text;
                bar.Style = percent < 0 ? ProgressBarStyle.Marquee : ProgressBarStyle.Continuous;
                if (percent >= 0) bar.Value = Math.Min(percent, 100);
            }));
            var worker = new Thread(() => {
                Exception failure = null;
                bool opened = false;
                try { Guarded(new string[0]); }
                catch (Exception ex) { failure = ex; }
                if (failure == null && open) {
                    try { opened = Run(TextAt(Current), "", Home) == 0; }
                    catch (Exception ex) { Log("open failed " + ex.GetType().Name); }
                }
                BeginInvoke((Action)(() => Finish(failure, opened)));
            });
            // Creating shortcuts goes through a COM object that expects a single-threaded apartment.
            worker.SetApartmentState(ApartmentState.STA);
            worker.Start();
        }

        void Finish(Exception failure, bool opened) {
            Busy(false);
            Progress = null;
            if (failure != null) {
                status.Text = "安装未完成。";
                Warn(failure);
                return;
            }
            Result = 0;
            finished = true;
            if (opened) { Close(); return; }
            status.Text = "安装完成。开始菜单里可以打开、关闭服务、退回上一版或卸载。";
            path.ReadOnly = true;
            browse.Enabled = desktop.Enabled = launch.Enabled = false;
            cancel.Visible = false;
            go.Text = "完成";
        }

        void Warn(Exception ex) {
            string msg = Explain(ex);
            Log("error " + ex.GetType().Name + " " + msg);
#if SETUP_TEST
            if (Get("INK_TEST_WINDOW") != "") { status.Text = msg; return; }
#endif
            MessageBox.Show(this, msg, Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }

#if SETUP_TEST
        // INK_TEST_WINDOW=<folder>: stay off screen, save a picture before and after one install, then exit.
        void TestHooks() {
            string shots = Get("INK_TEST_WINDOW");
            if (shots == "") return;
            StartPosition = FormStartPosition.Manual;
            Location = new Point(-20000, -20000);
            ShowInTaskbar = false;
            Shown += delegate {
                File.WriteAllText(Join(shots, "layout.txt"), LayoutFaults(this));
                Picture(this, Join(shots, "before.png"));
                launch.Checked = false;
                Begin();
                var timer = new System.Windows.Forms.Timer { Interval = 200 };
                timer.Tick += delegate {
                    if (busy) return;
                    timer.Stop();
                    Picture(this, Join(shots, "after.png"));
                    Close();
                };
                timer.Start();
            };
        }
#endif
    }
}
#endif
