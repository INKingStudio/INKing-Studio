// The uninstall window. Compiled with Installer.cs; only the launcher (not SETUP) contains it.
#if !SETUP
using System;
using System.Drawing;
using System.IO;
using System.Windows.Forms;

internal static partial class App {
    sealed class UninstallWindow : Form {
        internal bool Keep { get { return keep.Checked; } }
        readonly CheckBox keep = new CheckBox();
        readonly Label detail = new Label();
        readonly Button go = new Button(), cancel = new Button();
        readonly string facts;
#if SETUP_TEST
        protected override bool ShowWithoutActivation { get { return Get("INK_TEST_WINDOW") != ""; } }
#endif

        internal UninstallWindow(bool kept) {
            facts = Home;
            try { facts += "\n共 " + ((Size(Home) >> 20) + 1) + " MB"; } catch (Exception) {}
            try {
                int made = Directory.GetDirectories(Join(Profile, "Projects")).Length;
                if (made > 0) facts += "，里面有 " + made + " 个新建的工程";
            } catch (Exception) {}

            SuspendLayout();
            AutoScaleMode = AutoScaleMode.None; // Scaled once at the end, like SetupWindow.
            Font = SystemFonts.MessageBoxFont;
            Text = "卸载 " + Title;
            Icon = Icon.ExtractAssociatedIcon(Here);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = MinimizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(500, 268);

            var note = new Label { Text = "将删除 " + Title + " 的程序和快捷方式。请先保存工作并结束导出。" };
            note.SetBounds(20, 18, 460, 40);
            keep.SetBounds(20, 62, 460, 26);
            keep.Text = "保留我的资料（批注、草稿、工程、导出和备份）";
            // Without our marker the folder is not known to be ours, so it can only be kept.
            keep.Enabled = OwnsLibrary();
            keep.Checked = kept || !keep.Enabled;
            keep.CheckedChanged += delegate { Describe(); };
            detail.SetBounds(38, 92, 442, 118);
            go.SetBounds(240, 224, 140, 30);
            go.DialogResult = DialogResult.OK;
            cancel.SetBounds(388, 224, 92, 30);
            cancel.Text = "取消";
            cancel.DialogResult = DialogResult.Cancel;
            Controls.AddRange(new Control[]{note, keep, detail, go, cancel});
            AcceptButton = go;
            CancelButton = cancel;
            Describe();
            using (var screen = CreateGraphics()) Scale(new SizeF(screen.DpiX / 96F, screen.DpiY / 96F));
            ResumeLayout(false);
#if SETUP_TEST
            TestHooks();
#endif
        }

        void Describe() {
            detail.ForeColor = Keep ? SystemColors.GrayText : Color.Firebrick;
            detail.Text = (Keep ? "资料留在下面的文件夹，重新装到原位置就能接着用：\n"
                                : "下面的文件夹会彻底删除，不进回收站，找不回来。放在里面的工程和导出的文件也会删掉，" +
                                  "放在别处的原片和工程不受影响：\n") + facts;
            go.Text = Keep ? "卸载" : "卸载并删除资料";
        }

#if SETUP_TEST
        // INK_TEST_WINDOW=<folder>: stay off screen, save both states, then uninstall with the box cleared.
        void TestHooks() {
            string shots = Get("INK_TEST_WINDOW");
            if (shots == "") return;
            StartPosition = FormStartPosition.Manual;
            Location = new Point(-20000, -20000);
            ShowInTaskbar = false;
            Shown += delegate {
                File.WriteAllText(Join(shots, "default.txt"), Keep ? "keep" : "delete");
                string found = LayoutFaults(this);
                Picture(this, Join(shots, "keep.png"));
                keep.Checked = false;
                File.WriteAllText(Join(shots, "layout.txt"), found + LayoutFaults(this));
                Picture(this, Join(shots, "delete.png"));
                go.PerformClick();
            };
        }
#endif
    }
}
#endif
