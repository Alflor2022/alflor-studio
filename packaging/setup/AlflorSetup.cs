// Instalador gráfico do Alflor Studio (Setup.exe): pequeno programa WinForms com o zip da aplicação
// anexado no fim do próprio ficheiro. Instala por utilizador, sem administrador.
//   AlflorStudio-x.y.z-Setup.exe                 → assistente
//   AlflorStudio-x.y.z-Setup.exe /S [/D=pasta] [/NOSHORTCUTS] [/NORUN]   → silencioso
// Compilado pelo packaging\build.ps1 com o csc.exe do .NET Framework 4 (incluído no Windows).
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("Alflor Studio - Instalação")]
[assembly: AssemblyProduct("Alflor Studio")]
[assembly: AssemblyCompany("Alflor2022")]

namespace AlflorSetup
{
    static class Payload
    {
        public const string Magic = "ALFLORZ1";

        /// <summary>Zip anexado: [stub][zip][int64 tamanho][8 bytes «ALFLORZ1»].</summary>
        public static Stream Open(out long length)
        {
            var fs = new FileStream(Application.ExecutablePath, FileMode.Open, FileAccess.Read, FileShare.Read);
            var tail = new byte[16];
            fs.Seek(-16, SeekOrigin.End);
            fs.Read(tail, 0, 16);
            if (Encoding.ASCII.GetString(tail, 8, 8) != Magic)
            {
                fs.Dispose();
                throw new InvalidDataException("Este instalador está incompleto ou danificado (descarregue-o de novo).");
            }
            length = BitConverter.ToInt64(tail, 0);
            long start = fs.Length - 16 - length;
            return new SubStream(fs, start, length);
        }
    }

    /// <summary>Janela de leitura sobre uma parte de outro stream (o zip dentro do .exe).</summary>
    class SubStream : Stream
    {
        readonly Stream inner; readonly long start, len; long pos;
        public SubStream(Stream s, long start, long len) { inner = s; this.start = start; this.len = len; }
        public override bool CanRead { get { return true; } }
        public override bool CanSeek { get { return true; } }
        public override bool CanWrite { get { return false; } }
        public override long Length { get { return len; } }
        public override long Position { get { return pos; } set { pos = value; } }
        public override void Flush() { }
        public override int Read(byte[] buf, int off, int count)
        {
            if (pos >= len) return 0;
            if (count > len - pos) count = (int)(len - pos);
            inner.Seek(start + pos, SeekOrigin.Begin);
            int n = inner.Read(buf, off, count);
            pos += n;
            return n;
        }
        public override long Seek(long o, SeekOrigin origin)
        {
            pos = origin == SeekOrigin.Begin ? o : origin == SeekOrigin.Current ? pos + o : len + o;
            return pos;
        }
        public override void SetLength(long v) { throw new NotSupportedException(); }
        public override void Write(byte[] b, int o, int c) { throw new NotSupportedException(); }
        protected override void Dispose(bool d) { if (d) inner.Dispose(); base.Dispose(d); }
    }

    static class Installer
    {
        public const string AppName = "Alflor Studio";
        public const string ExeName = "Alflor Studio.exe";
        public static string SetupVersion = "";   // versão do próprio Setup.exe (o .exe do PyInstaller não a tem)
        public const string UninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\AlflorStudio";

        public static string DefaultDir
        {
            get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", AppName); }
        }

        public static bool AppRunning()
        {
            return Process.GetProcessesByName(Path.GetFileNameWithoutExtension(ExeName)).Length > 0;
        }

        /// <summary>Extrai «Alflor Studio/*» para dst e os scripts de raiz (desinstalar.ps1, LICENSE).</summary>
        public static void Install(string dst, bool shortcuts, Action<int, string> progress)
        {
            long zlen;
            using (var zs = Payload.Open(out zlen))
            using (var zip = new ZipArchive(zs, ZipArchiveMode.Read))
            {
                var prefix = AppName + "/";
                var entries = zip.Entries.Where(e => e.Name.Length > 0).ToList();
                long total = Math.Max(1, entries.Sum(e => e.Length)), done = 0;
                string version = null;
                Directory.CreateDirectory(dst);
                var buf = new byte[1 << 20];
                foreach (var e in entries)
                {
                    string full = e.FullName.Replace('\\', '/');
                    string rel;
                    if (full.StartsWith(prefix, StringComparison.OrdinalIgnoreCase)) rel = full.Substring(prefix.Length);
                    else if (full.Equals("desinstalar.ps1", StringComparison.OrdinalIgnoreCase) || full.Equals("LICENSE", StringComparison.OrdinalIgnoreCase)) rel = full;
                    else { done += e.Length; continue; }   // Instalar.cmd, instalar.ps1, LEIA-ME: só para o zip
                    string target = Path.GetFullPath(Path.Combine(dst, rel.Replace('/', Path.DirectorySeparatorChar)));
                    if (!target.StartsWith(Path.GetFullPath(dst), StringComparison.OrdinalIgnoreCase))
                        throw new InvalidDataException("Caminho inválido no pacote: " + full);
                    Directory.CreateDirectory(Path.GetDirectoryName(target));
                    using (var src = e.Open())
                    using (var outf = new FileStream(target, FileMode.Create, FileAccess.Write))
                    {
                        int n;
                        while ((n = src.Read(buf, 0, buf.Length)) > 0)
                        {
                            outf.Write(buf, 0, n);
                            done += n;
                        }
                    }
                    progress((int)(done * 100 / total), rel);
                }
                var exe = Path.Combine(dst, ExeName);
                if (!File.Exists(exe)) throw new FileNotFoundException("O pacote não contém " + ExeName);
                try { version = FileVersionInfo.GetVersionInfo(exe).ProductVersion; } catch { }
                if (string.IsNullOrEmpty(version)) version = SetupVersion;
                if (shortcuts)
                {
                    progress(100, "atalhos");
                    MakeShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), AppName + ".lnk"), exe, dst);
                }
                MakeShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), AppName + ".lnk"), exe, dst);
                Register(dst, exe, version, total);
            }
        }

        static void MakeShortcut(string lnk, string exe, string workdir)
        {
            var t = Type.GetTypeFromProgID("WScript.Shell");
            object shell = Activator.CreateInstance(t);
            object sc = t.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { lnk });
            var st = sc.GetType();
            st.InvokeMember("TargetPath", BindingFlags.SetProperty, null, sc, new object[] { exe });
            st.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, sc, new object[] { workdir });
            st.InvokeMember("IconLocation", BindingFlags.SetProperty, null, sc, new object[] { exe + ",0" });
            st.InvokeMember("Description", BindingFlags.SetProperty, null, sc, new object[] { "Alflor Studio - controlo PTZ, chroma, tracking e mesa de realização" });
            st.InvokeMember("Save", BindingFlags.InvokeMethod, null, sc, null);
        }

        static void Register(string dst, string exe, string version, long bytes)
        {
            using (var k = Registry.CurrentUser.CreateSubKey(UninstallKey))
            {
                k.SetValue("DisplayName", AppName);
                k.SetValue("DisplayVersion", version ?? "");
                k.SetValue("Publisher", "Alflor2022");
                k.SetValue("DisplayIcon", exe);
                k.SetValue("InstallLocation", dst);
                k.SetValue("URLInfoAbout", "https://github.com/Alflor2022/alflor-studio");
                k.SetValue("EstimatedSize", (int)(bytes / 1024), RegistryValueKind.DWord);
                k.SetValue("UninstallString", "powershell -NoProfile -ExecutionPolicy Bypass -File \"" + Path.Combine(dst, "desinstalar.ps1") + "\"");
                k.SetValue("NoModify", 1, RegistryValueKind.DWord);
                k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
            }
        }
    }

    class SetupForm : Form
    {
        static readonly Color Bg = Color.FromArgb(11, 14, 19), Panel2 = Color.FromArgb(20, 25, 33),
            Fg = Color.FromArgb(232, 236, 241), Muted = Color.FromArgb(139, 149, 165), Accent = Color.FromArgb(255, 138, 61);
        readonly TextBox dir = new TextBox();
        readonly CheckBox chkDesk = new CheckBox(), chkRun = new CheckBox();
        readonly Button btnInstall = new Button(), btnCancel = new Button(), btnBrowse = new Button();
        readonly ProgressBar bar = new ProgressBar();
        readonly Label status = new Label();
        bool finished;

        public SetupForm(string version)
        {
            Text = "Instalar o Alflor Studio " + version;
            AutoScaleDimensions = new SizeF(96F, 96F);   // layout desenhado a 96 ppp; escala com o ecrã (125 %, 150 %…)
            Font = new Font("Segoe UI", 10f);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            AutoScaleMode = AutoScaleMode.Dpi;
            ClientSize = new Size(620, 400);
            BackColor = Bg;
            ForeColor = Fg;
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }

            var header = new Panel { Dock = DockStyle.Top, Height = 104, BackColor = Panel2 };
            var logo = new PictureBox { Location = new Point(24, 22), Size = new Size(60, 60), SizeMode = PictureBoxSizeMode.Zoom };
            try { logo.Image = Icon.ExtractAssociatedIcon(Application.ExecutablePath).ToBitmap(); } catch { }
            var title = new Label { Text = "Alflor Studio", Font = new Font("Segoe UI Semibold", 20f), AutoSize = true, Location = new Point(98, 18), ForeColor = Fg };
            var sub = new Label { Text = "Versão " + version + " · controlo PTZ, chroma, tracking com IA, foto RAW, vídeo Log e mesa de realização",
                                  AutoSize = false, Size = new Size(500, 40), Location = new Point(100, 58), ForeColor = Muted, Font = new Font("Segoe UI", 9f) };
            header.Controls.AddRange(new Control[] { logo, title, sub });
            var accentLine = new Panel { Dock = DockStyle.Top, Height = 3, BackColor = Accent };

            var lblDir = new Label { Text = "Pasta de instalação", Location = new Point(24, 128), AutoSize = true, ForeColor = Muted };
            dir.Text = Installer.DefaultDir;
            dir.Location = new Point(24, 152); dir.Size = new Size(470, 28);
            dir.BackColor = Panel2; dir.ForeColor = Fg; dir.BorderStyle = BorderStyle.FixedSingle;
            Style(btnBrowse, "Alterar…", false); btnBrowse.Location = new Point(504, 150); btnBrowse.Size = new Size(92, 30);
            btnBrowse.Click += (s, e) =>
            {
                using (var d = new FolderBrowserDialog { Description = "Escolha a pasta onde instalar o Alflor Studio", SelectedPath = dir.Text })
                    if (d.ShowDialog(this) == DialogResult.OK)
                        dir.Text = d.SelectedPath.EndsWith(Installer.AppName) ? d.SelectedPath : Path.Combine(d.SelectedPath, Installer.AppName);
            };
            chkDesk.Text = "Criar atalho no Ambiente de Trabalho"; chkDesk.Checked = true;
            chkDesk.Location = new Point(24, 196); chkDesk.AutoSize = true; chkDesk.ForeColor = Fg;
            chkRun.Text = "Abrir o Alflor Studio no fim"; chkRun.Checked = true;
            chkRun.Location = new Point(24, 224); chkRun.AutoSize = true; chkRun.ForeColor = Fg;
            var note = new Label { Text = "Instala só para este utilizador, sem administrador. Inclui FFmpeg, modelos de IA e a ponte PTZ. " +
                                          "As definições e as gravações ficam guardadas ao desinstalar. Licença MIT.",
                                   Location = new Point(24, 258), Size = new Size(572, 40), ForeColor = Muted, Font = new Font("Segoe UI", 8.5f) };
            bar.Location = new Point(24, 304); bar.Size = new Size(572, 10); bar.Style = ProgressBarStyle.Continuous;
            status.Location = new Point(24, 320); status.Size = new Size(572, 22); status.ForeColor = Muted; status.Font = new Font("Segoe UI", 8.5f);
            Style(btnInstall, "Instalar", true); btnInstall.Location = new Point(372, 352); btnInstall.Size = new Size(110, 34);
            Style(btnCancel, "Cancelar", false); btnCancel.Location = new Point(490, 352); btnCancel.Size = new Size(106, 34);
            btnCancel.Click += (s, e) => Close();
            btnInstall.Click += (s, e) => { if (finished) Close(); else Run(); };
            AcceptButton = btnInstall;
            Shown += (s, e) => { dir.SelectionLength = 0; btnInstall.Focus(); };
            Controls.AddRange(new Control[] { lblDir, dir, btnBrowse, chkDesk, chkRun, note, bar, status, btnInstall, btnCancel, accentLine, header });
        }

        static void Style(Button b, string text, bool primary)
        {
            b.Text = text;
            b.FlatStyle = FlatStyle.Flat;
            b.FlatAppearance.BorderColor = primary ? Accent : Color.FromArgb(48, 56, 68);
            b.BackColor = primary ? Accent : Color.FromArgb(28, 34, 44);
            b.ForeColor = primary ? Color.FromArgb(20, 12, 6) : Fg;
            b.Cursor = Cursors.Hand;
        }

        void Run()
        {
            if (Installer.AppRunning())
            {
                MessageBox.Show(this, "O Alflor Studio está aberto. Feche-o e carregue de novo em Instalar.", Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }
            string target = dir.Text.Trim();
            bool desk = chkDesk.Checked;
            foreach (Control c in new Control[] { btnInstall, btnCancel, btnBrowse, dir, chkDesk }) c.Enabled = false;
            status.Text = "A preparar…";
            var th = new Thread(() =>
            {
                try
                {
                    Installer.Install(target, desk, (pct, file) => BeginInvoke((Action)(() =>
                    {
                        bar.Value = Math.Min(100, pct);
                        status.Text = "A instalar… " + pct + "%   " + (file.Length > 60 ? "…" + file.Substring(file.Length - 60) : file);
                    })));
                    BeginInvoke((Action)(() => Done(target, null)));
                }
                catch (Exception ex) { BeginInvoke((Action)(() => Done(target, ex))); }
            }) { IsBackground = true };
            th.Start();
        }

        void Done(string target, Exception ex)
        {
            btnCancel.Enabled = true;
            if (ex != null)
            {
                status.Text = "A instalação falhou.";
                MessageBox.Show(this, "Não foi possível instalar:\n\n" + ex.Message, Text, MessageBoxButtons.OK, MessageBoxIcon.Error);
                foreach (Control c in new Control[] { btnInstall, btnBrowse, dir, chkDesk }) c.Enabled = true;
                return;
            }
            finished = true;
            bar.Value = 100;
            status.ForeColor = Color.FromArgb(61, 220, 132);
            status.Text = "Instalado em " + target + ". Atalho no Menu Iniciar" + (chkDesk.Checked ? " e no Ambiente de Trabalho." : ".");
            btnInstall.Text = "Concluir"; btnInstall.Enabled = true;
            btnCancel.Visible = false;
            if (chkRun.Checked)
                try { Process.Start(new ProcessStartInfo(Path.Combine(target, Installer.ExeName)) { WorkingDirectory = target }); } catch { }
        }
    }

    static class Program
    {
        [STAThread]
        static int Main(string[] args)
        {
            string version = "";
            try { version = FileVersionInfo.GetVersionInfo(Application.ExecutablePath).ProductVersion; } catch { }
            Installer.SetupVersion = version ?? "";
            bool silent = args.Any(a => a.Equals("/S", StringComparison.OrdinalIgnoreCase));
            if (silent)
            {
                string d = args.Where(a => a.StartsWith("/D=", StringComparison.OrdinalIgnoreCase)).Select(a => a.Substring(3)).FirstOrDefault() ?? Installer.DefaultDir;
                bool shortcuts = !args.Any(a => a.Equals("/NOSHORTCUTS", StringComparison.OrdinalIgnoreCase));
                try
                {
                    if (Installer.AppRunning()) { Console.Error.WriteLine("O Alflor Studio está aberto."); return 2; }
                    Installer.Install(d, shortcuts, (p, f) => { });
                    if (!args.Any(a => a.Equals("/NORUN", StringComparison.OrdinalIgnoreCase)))
                        Process.Start(new ProcessStartInfo(Path.Combine(d, Installer.ExeName)) { WorkingDirectory = d });
                    return 0;
                }
                catch (Exception ex) { File.WriteAllText(Path.Combine(Path.GetTempPath(), "AlflorStudio-setup-erro.txt"), ex.ToString()); return 1; }
            }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new SetupForm(version));
            return 0;
        }
    }
}
